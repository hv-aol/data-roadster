from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

import httpx
from pydantic import BaseModel, Field

from .db import current_user_var, dataframe_to_response, get_backend_mode, get_live_schema_context, run_query
from .schemas import ChartSuggestion, NLPQueryResponse
from .semantic_cache import (
    SQLiteSemanticCache,
    SemanticMatch,
    compute_schema_hash,
    validate_sql_ast_allowlist,
)

logger = logging.getLogger("roadster.nlp")

MAX_RETRY_COUNT = int(os.environ.get("NLP_MAX_RETRY_COUNT", "4"))
SEMANTIC_CACHE_THRESHOLD = float(os.environ.get("NLP_CACHE_THRESHOLD", "0.90"))
NLP_TOP_N_EXAMPLES = int(os.environ.get("NLP_TOP_N_EXAMPLES", "2"))

ALLOWED_NLP_TABLES: set[str] = {
    "v_llm_secure_event_summary",
    "v_llm_secure_teacher_performance",
    "v_llm_secure_mv_teacher_eligibility",
    "v_llm_secure_mv_teacher_course_last_taught",
    "v_llm_participant_registrations",
    "view_teacher",
    "llm_course_id_mapping",
    "temp_course_id_mapping",
}

_PROMPT_INJECTION_PATTERN = re.compile(
    r"(ignore\s+(all\s+)?previous\s+instructions|system\s+prompt|drop\s+table|pg_catalog|information_schema)",
    re.IGNORECASE,
)

_FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|COPY|ATTACH|DETACH|PRAGMA|EXPORT|IMPORT|CALL|MERGE|SET|GRANT|REVOKE)\b",
    re.IGNORECASE,
)


class NoopSemanticCache:
    def mark_stale_if_schema_changed(self, current_schema_hash: str) -> int:
        return 0

    def is_in_domain(self, question: str) -> tuple[bool, float]:
        return True, 1.0

    def lookup(self, question: str, **kwargs: Any) -> SemanticMatch | None:
        return None

    def lookup_top_n(self, question: str, **kwargs: Any) -> list[SemanticMatch]:
        return []

    def store(self, question: str, sql: str, intent: str, **kwargs: Any) -> int | None:
        return None

    def set_status(self, cache_id: int, status: str) -> bool:
        return False


_SEMANTIC_CACHE: Any = None


def get_semantic_cache() -> Any:
    global _SEMANTIC_CACHE
    if _SEMANTIC_CACHE is None:
        _SEMANTIC_CACHE = SQLiteSemanticCache()
    return _SEMANTIC_CACHE


def set_semantic_cache(provider: Any) -> None:
    global _SEMANTIC_CACHE
    _SEMANTIC_CACHE = provider


class OutOfContextError(ValueError):
    """Raised when a question is outside the analytics domain/schema."""


class LLMGeneratedResponse(BaseModel):
    in_scope: bool = True
    reason: str | None = None
    sql: str = ""
    intent: str = "external_llm_query"
    intent_template: str | None = None
    sql_template: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    answer: str | None = None
    explanation: str | None = None
    suggested_chart: dict[str, Any] | None = None


def validate_read_only_sql(sql: str) -> str:
    cleaned = sql.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    cleaned = cleaned.strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("Empty SQL query.")
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed.")
    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise ValueError("Only read-only SELECT or WITH queries are permitted.")
    if _FORBIDDEN_SQL_PATTERN.search(cleaned):
        raise ValueError("Query contains forbidden write/DDL keywords.")
    dialect = "postgres" if get_backend_mode() == "postgres" else "duckdb"
    return validate_sql_ast_allowlist(cleaned, ALLOWED_NLP_TABLES, dialect=dialect)


def _extract_json_block(text: str) -> dict[str, Any] | None:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                return None
    return None


def _infer_chart_from_df(columns: list[str], column_types: dict[str, str], title: str) -> ChartSuggestion | None:
    num_cols = [c for c in columns if column_types.get(c) == "number"]
    cat_cols = [c for c in columns if column_types.get(c) != "number"]
    if not num_cols or not columns:
        return None
    x_key = cat_cols[0] if cat_cols else columns[0]
    return ChartSuggestion(
        chart_type="bar",
        x_key=x_key,
        y_keys=num_cols[:2],
        title=title,
    )


def _format_llm_prompt_with_examples(question: str, examples: list[SemanticMatch]) -> str:
    """Attach top-N cached (utterance, SQL, explanation) examples before the user question."""
    if not examples:
        return question
    lines = ["Examples:"]
    for idx, ex in enumerate(examples, start=1):
        utterance = ex.sample_question or ex.normalized_intent or ""
        lines.append(f"Example {idx}:")
        lines.append(f"Utterance: {utterance}")
        lines.append(f"SQL: {ex.sql}")
        if ex.explanation:
            lines.append(f"Explanation: {ex.explanation}")
    lines.append("")
    lines.append(f"User Question: {question}")
    return "\n".join(lines)


async def _query_external_llm(
    prompt: str,
    endpoint: str,
    api_key: str | None,
    model: str | None,
    tenant_id: int | None = None,
) -> dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    schema_context = get_live_schema_context()
    dialect = "postgresql" if get_backend_mode() == "postgres" else "duckdb"

    is_chat_completions = endpoint.rstrip("/").endswith("/chat/completions")
    system_prompt = (
        f"You are an analytics SQL assistant for {dialect}. Return ONLY a JSON object with keys:\n"
        '- "in_scope": boolean (false if the question cannot be answered from the schema below or is unrelated to events, courses, teachers, participants, desks, or apexes)\n'
        '- "reason": short explanation when in_scope is false\n'
        '- "sql": valid read-only SELECT/WITH query using ONLY the allowed views/tables in the schema\n'
        '- "intent": short snake_case label\n'
        '- "intent_template": normalized question template with {{limit}}, {{date_from}}, {{date_to}}, {{year}}, {{city}} placeholders if applicable\n'
        '- "sql_template": parameterized SQL template matching intent_template\n'
        '- "params": object of extracted parameter values\n'
        '- "answer": 1-2 sentence summary\n'
        '- "explanation": plain-English explanation of what the SQL query does for non-technical users\n'
        '- "suggested_chart": {"chart_type": "bar|line|area|pie|scatter", "x_key": str, "y_keys": [str], "title": str}\n\n'
        + schema_context
    )
    if is_chat_completions:
        payload: dict[str, Any] = {
            "model": model or "gpt-4o-mini",
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
        }
    else:
        effective_tenant_id = tenant_id if tenant_id is not None else int(os.environ.get("LLM_TENANT_ID", "202"))
        payload = {
            "query": prompt,
            "tenantId": effective_tenant_id,
        }

    safe_headers = {
        k: ("Bearer ***" if k.lower() == "authorization" else v)
        for k, v in headers.items()
    }
    logger.info(
        "LLM request | endpoint=%s | headers=%s | payload=%s",
        endpoint,
        json.dumps(safe_headers),
        json.dumps(payload, default=str),
    )

    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "LLM response | endpoint=%s | status=%d | duration_ms=%.1f | body=%s",
            endpoint,
            resp.status_code,
            elapsed_ms,
            resp.text,
        )
        resp.raise_for_status()
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.exception(
            "LLM request failed | endpoint=%s | duration_ms=%.1f | error=%s",
            endpoint,
            elapsed_ms,
            exc,
        )
        raise

    if resp.headers.get("content-type", "").startswith("application/json"):
        data = resp.json()
    else:
        return {"sql": resp.text}

    if is_chat_completions and "choices" in data:
        content = data["choices"][0]["message"]["content"]
        parsed = _extract_json_block(content)
        if not parsed or "sql" not in parsed:
            raise ValueError("LLM response did not contain a valid JSON SQL payload.")
        return parsed

    if "sql" not in data:
        raise ValueError("External LLM/LangChain4j endpoint response must include a 'sql' field.")

    # Unwrap if custom endpoint returned JSON text inside the 'sql' field
    if isinstance(data.get("sql"), str) and data["sql"].lstrip().startswith("{"):
        nested = _extract_json_block(data["sql"])
        if nested and ("sql" in nested or "in_scope" in nested):
            return nested
    return data


async def execute_nlp_query(
    question: str,
    *,
    desk_ids: list[int],
    llm_endpoint: str | None = None,
    llm_api_key: str | None = None,
    llm_model: str | None = None,
    tenant_id: int | None = None,
    force_refresh: bool = False,
    user_name: str = "system",
) -> NLPQueryResponse:
    current_user_var.set(user_name)
    if _PROMPT_INJECTION_PATTERN.search(question):
        raise OutOfContextError("Out of context: disallowed instruction or system-table reference.")

    cache = get_semantic_cache()
    schema_context = get_live_schema_context()
    schema_hash = compute_schema_hash(schema_context)
    if (
        "(Live schema introspection unavailable" not in schema_context
        and hasattr(cache, "mark_stale_if_schema_changed")
    ):
        cache.mark_stale_if_schema_changed(schema_hash)

    effective_endpoint = (llm_endpoint or os.environ.get("LLM_API_URL") or "").strip()
    effective_key = llm_api_key or os.environ.get("LLM_API_KEY")
    effective_model = llm_model or os.environ.get("LLM_MODEL")

    if not effective_endpoint and not force_refresh:
        try:
            cached = cache.lookup(question, schema_hash=schema_hash, threshold=SEMANTIC_CACHE_THRESHOLD)
        except TypeError:
            cached = cache.lookup(question)
        if cached and cached.confidence_score >= SEMANTIC_CACHE_THRESHOLD:
            if "{{" in cached.sql or "}}" in cached.sql:
                logger.info(
                    "Cached query id=%s had unbound placeholders for question; falling back to LLM without invalidating.",
                    getattr(cached, "cache_id", None),
                )
            else:
                try:
                    safe_sql = validate_read_only_sql(cached.sql)
                    df = run_query(safe_sql, desk_ids=desk_ids)
                    base = dataframe_to_response(df, sql_query=safe_sql)
                    base.suggested_chart = _infer_chart_from_df(base.columns, base.column_types, question)
                    return NLPQueryResponse(
                        **base.model_dump(),
                        answer=cached.answer or f"Matched cached query (confidence {cached.confidence_score * 100:.1f}%).",
                        explanation=getattr(cached, "explanation", None),
                        mode="semantic_cache",
                        intent=cached.intent,
                        confidence_score=cached.confidence_score,
                        cache_hit=True,
                        cache_id=getattr(cached, "cache_id", None),
                        retries_used=0,
                    )
                except Exception as exc:
                    err_lower = str(exc).lower()
                    is_transient = any(
                        tok in err_lower for tok in ("timeout", "connection", "temporarily unavailable", "refused")
                    )
                    if is_transient:
                        logger.warning(
                            "Cached query id=%s hit transient DB error (%s); keeping active.",
                            getattr(cached, "cache_id", None),
                            exc,
                        )
                    else:
                        logger.warning(
                            "Cached query id=%s failed execution (%s); marking invalid.",
                            getattr(cached, "cache_id", None),
                            exc,
                        )
                        if getattr(cached, "cache_id", None) is not None and hasattr(cache, "set_status"):
                            cache.set_status(cached.cache_id, "invalid")

    if effective_endpoint:
        if hasattr(cache, "is_in_domain"):
            in_domain, domain_sim = cache.is_in_domain(question)
            if not in_domain:
                raise OutOfContextError(
                    f"Out of context (domain similarity {domain_sim:.2f}): ask about events, courses, "
                    "teachers, participants, desks, or apexes."
                )

        examples: list[SemanticMatch] = []
        if hasattr(cache, "lookup_top_n") and NLP_TOP_N_EXAMPLES > 0:
            try:
                examples = cache.lookup_top_n(
                    question,
                    schema_hash=schema_hash,
                    top_n=NLP_TOP_N_EXAMPLES,
                )
            except TypeError:
                examples = cache.lookup_top_n(question)

        prompt = _format_llm_prompt_with_examples(question, examples)
        last_error: Exception | None = None
        for attempt in range(MAX_RETRY_COUNT):
            raw_sql = ""
            try:
                llm_result = await _query_external_llm(
                    prompt,
                    effective_endpoint,
                    effective_key,
                    effective_model,
                    tenant_id=tenant_id,
                )
                parsed = LLMGeneratedResponse(**llm_result)
                if not parsed.in_scope:
                    raise OutOfContextError(
                        parsed.reason or "Out of context: question cannot be answered from the available schema."
                    )

                raw_sql = parsed.sql
                if raw_sql and not re.match(r"^\s*(```|SELECT|WITH)\b", raw_sql, re.IGNORECASE):
                    if any(
                        phrase in raw_sql.lower()
                        for phrase in ("does not align", "not related", "cannot answer", "out of context", "clarify your request")
                    ):
                        raise OutOfContextError(f"Out of context: {raw_sql}")
                safe_sql = validate_read_only_sql(raw_sql)
                df = run_query(safe_sql, desk_ids=desk_ids)
                chart_raw = parsed.suggested_chart
                suggested_chart = (
                    ChartSuggestion(**chart_raw)
                    if isinstance(chart_raw, dict) and {"x_key", "y_keys", "title"} <= chart_raw.keys()
                    else None
                )
                base = dataframe_to_response(df, sql_query=safe_sql, suggested_chart=suggested_chart)
                if base.suggested_chart is None:
                    base.suggested_chart = _infer_chart_from_df(base.columns, base.column_types, question)

                answer_text = str(
                    parsed.answer or f"Returned {base.total_row_count} rows from external LLM SQL query."
                )
                cache_id = cache.store(
                    question,
                    safe_sql,
                    parsed.intent,
                    schema_hash=schema_hash,
                    answer=answer_text,
                    explanation=parsed.explanation,
                    intent_template=parsed.intent_template,
                    sql_template=parsed.sql_template,
                    params=parsed.params,
                    created_by=user_name,
                    status="active" if user_name == "admin" else "pending_review",
                )
                top_confidence = examples[0].confidence_score if examples else None
                return NLPQueryResponse(
                    **base.model_dump(),
                    answer=answer_text,
                    explanation=parsed.explanation,
                    mode="external_llm",
                    intent=parsed.intent,
                    confidence_score=top_confidence,
                    cache_hit=False,
                    cache_id=cache_id,
                    retries_used=attempt,
                )
            except OutOfContextError:
                raise
            except Exception as exc:
                last_error = exc

            prompt = (
                f"Original Question: {question}\n"
                f"Failed Query Attempt: {raw_sql}\n"
                f"Error: {last_error}\n"
                "Constraint: Only use views/columns explicitly listed in the Database Schema. "
                "Return a valid read-only SELECT query."
            )

        raise RuntimeError(f"External LLM SQL failed after {MAX_RETRY_COUNT} attempts: {last_error}")

    raise ValueError(
        "No semantic cache match found (>= 0.90) and no external LLM endpoint is configured. "
        "Please configure LLM_API_URL or provide an endpoint in the UI."
    )
