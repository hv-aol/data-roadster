from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import httpx
from pydantic import BaseModel, Field

from .db import dataframe_to_response, get_backend_mode, get_live_schema_context, run_query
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

ALLOWED_NLP_TABLES: set[str] = {
    "v_llm_secure_event_summary",
    "v_llm_secure_teacher_performance",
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

_LOCATION_FILTERS: list[tuple[list[str], str, str]] = [
    (["karnataka"], "apex_name = 'Karnataka Apex'", "Karnataka Apex"),
    (["maharashtra"], "apex_name = 'Maharashtra Apex'", "Maharashtra Apex"),
    (["delhi ncr", "delhi"], "apex_name = 'Delhi NCR Apex'", "Delhi NCR Apex"),
    (["tamil nadu"], "apex_name = 'Tamil Nadu Apex'", "Tamil Nadu Apex"),
    (["gujarat"], "apex_name = 'Gujarat Apex'", "Gujarat Apex"),
    (["bengaluru", "bangalore"], "event_district = 'Bengaluru Urban'", "Bengaluru Urban"),
    (["mysuru", "mysore"], "event_district = 'Mysuru'", "Mysuru"),
    (["pune"], "event_district = 'Pune'", "Pune"),
    (["mumbai"], "event_district = 'Mumbai Suburban'", "Mumbai Suburban"),
    (["south delhi"], "event_district = 'South Delhi'", "South Delhi"),
    (["gurugram", "gurgaon"], "event_district = 'Gurugram'", "Gurugram"),
    (["chennai"], "event_district = 'Chennai'", "Chennai"),
    (["coimbatore"], "event_district = 'Coimbatore'", "Coimbatore"),
    (["ahmedabad"], "event_district = 'Ahmedabad'", "Ahmedabad"),
    (["surat"], "event_district = 'Surat'", "Surat"),
]

_DESK_FILTERS: list[tuple[list[str], str, str]] = [
    (["c&t", "child & teen", "child and teen", "kids", "teen"], "desk_id = 1", "Child & Teen Desk"),
    (["national", "youth", "adult", "corporate"], "desk_id = 22", "National Desk"),
]


class NoopSemanticCache:
    def mark_stale_if_schema_changed(self, current_schema_hash: str) -> int:
        return 0

    def is_in_domain(self, question: str) -> tuple[bool, float]:
        return True, 1.0

    def lookup(self, question: str, **kwargs: Any) -> SemanticMatch | None:
        return None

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
    elif tenant_id is not None:
        payload = {"tenantId": tenant_id, "query": prompt, "schema": schema_context, "dialect": dialect}
    else:
        payload = {
            "question": prompt,
            "schema": schema_context,
            "system_prompt": system_prompt,
            "dialect": dialect,
            "model": model,
        }

    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(endpoint, headers=headers, json=payload)
        resp.raise_for_status()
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
    return data


def _extract_entity_filters(q: str) -> tuple[list[str], list[str]]:
    clauses: list[str] = []
    labels: list[str] = []

    for keywords, sql_cond, label in _LOCATION_FILTERS:
        if any(kw in q for kw in keywords):
            clauses.append(sql_cond)
            labels.append(label)
            break

    for keywords, sql_cond, label in _DESK_FILTERS:
        if any(kw in q for kw in keywords):
            clauses.append(sql_cond)
            labels.append(label)
            break

    for status_kw, status_val in (("not cancelled", "Not Cancelled"), ("cancelled", "Cancelled")):
        if status_kw in q:
            clauses.append(f"event_status = '{status_val}'")
            labels.append(status_val)
            break
    if "upcoming" in q:
        clauses.append("event_start_date > CURRENT_DATE")
        labels.append("upcoming")
    elif "ongoing" in q:
        clauses.append("event_start_date <= CURRENT_DATE AND COALESCE(event_end_date, event_start_date) >= CURRENT_DATE")
        labels.append("ongoing")

    for yr in ("2025", "2026"):
        if yr in q:
            clauses.append(f"EXTRACT(YEAR FROM event_start_date) = {yr}")
            labels.append(yr)
            break

    return clauses, labels


def _find_matching_teacher(q: str, desk_ids: list[int]) -> tuple[str, str] | None:
    df = run_query(
        "SELECT teacher_code, teacher_name FROM view_teacher WHERE teacher_code IS NOT NULL",
        desk_ids=desk_ids,
    )
    for row in df.to_dict(orient="records"):
        full_name = str(row["teacher_name"]).lower()
        first_name = full_name.split()[0]
        if full_name in q or re.search(rf"\b{re.escape(first_name)}\b", q):
            return str(row["teacher_code"]), str(row["teacher_name"])
    return None


def _builtin_nl_to_sql(question: str, desk_ids: list[int]) -> tuple[str, str, str, ChartSuggestion]:
    q = question.lower().strip()
    entity_clauses, entity_labels = _extract_entity_filters(q)
    filter_desc = f" (filtered by {', '.join(entity_labels)})" if entity_labels else ""

    teacher_codes = re.findall(r"\bTCH-\d+\b", question, flags=re.IGNORECASE)
    if teacher_codes:
        codes_upper = [c.upper() for c in teacher_codes]
        in_clause = ", ".join(f"'{c}'" for c in codes_upper)
        sql = f"""
SELECT
    teacher_code,
    MAX(teacher_name) AS teacher_name,
    MAX(employment_type) AS employment_type,
    MAX(desk_name) AS desk_name,
    COUNT(DISTINCT global_event_id) AS courses_taught,
    COALESCE(SUM(participants_attended), 0) AS total_participants_attended,
    ROUND(AVG(participants_attended)::numeric, 1) AS avg_participants_per_course
FROM v_llm_secure_teacher_performance
WHERE UPPER(teacher_code) IN ({in_clause})
GROUP BY teacher_code
ORDER BY total_participants_attended DESC
        """.strip()
        return (
            sql,
            "teacher_performance",
            f"Showing performance metrics for requested teacher codes ({', '.join(codes_upper)}).",
            ChartSuggestion(
                chart_type="bar",
                x_key="teacher_name",
                y_keys=["total_participants_attended", "courses_taught"],
                title="Requested Teacher Performance",
            ),
        )

    email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", q)
    if email_match:
        email = email_match.group(0).replace("'", "''")
        sql = f"""
SELECT
    participant_name,
    participant_email,
    program_id,
    course_event_name,
    course_type,
    event_district,
    course_event_start_date,
    participant_status,
    transaction_status
FROM v_llm_participant_registrations
WHERE LOWER(participant_email) = '{email}'
ORDER BY course_event_start_date ASC
        """.strip()
        return (
            sql,
            "participant_journey",
            f"Course registration journey for {email}.",
            ChartSuggestion(
                chart_type="bar",
                x_key="course_event_name",
                y_keys=["course_event_start_date"],
                title=f"Course Journey ({email})",
            ),
        )

    if "volunteer" in q or "full time" in q or "full-time" in q or "part" in q or "employment" in q:
        sql = """
SELECT
    COALESCE(employment_type, 'Unknown') AS employment_type,
    COUNT(DISTINCT teacher_code) AS teacher_count,
    COUNT(DISTINCT global_event_id) AS courses_taught,
    COALESCE(SUM(participants_attended), 0) AS total_participants_attended,
    ROUND(AVG(participants_attended)::numeric, 1) AS avg_participants_per_course
FROM v_llm_secure_teacher_performance
GROUP BY 1
ORDER BY total_participants_attended DESC
        """.strip()
        return (
            sql,
            "teacher_employment_split",
            "Comparing teachers by employment type across courses taught and participants attended.",
            ChartSuggestion(
                chart_type="bar",
                x_key="employment_type",
                y_keys=["total_participants_attended", "courses_taught"],
                title="Teacher Performance by Employment Type",
            ),
        )

    if any(word in q for word in ("month", "trend", "growth", "over time", "timeline")):
        where_sql = f"WHERE event_start_month IS NOT NULL AND {' AND '.join(entity_clauses)}" if entity_clauses else "WHERE event_start_month IS NOT NULL"
        if "desk" in q or "c&t" in q or "child" in q or "teen" in q:
            sql = f"""
SELECT
    SUBSTR(event_start_month::text, 1, 7) AS month,
    COALESCE(desk_name, 'Desk ' || desk_id::text) AS desk_name,
    COUNT(DISTINCT global_event_id) AS events_count,
    COALESCE(SUM(total_registered_participants), 0) AS total_registrations
FROM v_llm_secure_event_summary
{where_sql}
GROUP BY 1, 2
ORDER BY 1 ASC, 4 DESC
            """.strip()
            return (
                sql,
                "desk_monthly_trend",
                f"Monthly trend of events and registrations grouped by Desk{filter_desc}.",
                ChartSuggestion(
                    chart_type="line",
                    x_key="month",
                    y_keys=["total_registrations"],
                    group_by="desk_name",
                    title="Monthly Registrations by Desk",
                ),
            )
        sql = f"""
SELECT
    SUBSTR(event_start_month::text, 1, 7) AS month,
    COUNT(DISTINCT global_event_id) AS events_count,
    COALESCE(SUM(total_registered_participants), 0) AS total_registrations,
    COALESCE(SUM(new_participants_count), 0) AS new_participants,
    COALESCE(SUM(repeat_participants_count), 0) AS repeat_participants
FROM v_llm_secure_event_summary
{where_sql}
GROUP BY 1
ORDER BY 1 ASC
        """.strip()
        return (
            sql,
            "monthly_trend",
            f"Monthly trend of events, registrations, and new vs repeat participants{filter_desc}.",
            ChartSuggestion(
                chart_type="area",
                x_key="month",
                y_keys=["new_participants", "repeat_participants"],
                title="Monthly New vs Repeat Participants",
            ),
        )

    if any(word in q for word in ("teacher", "instructor", "faculty", "taught by")):
        matched = _find_matching_teacher(q, desk_ids)
        extra_clauses = list(entity_clauses)
        if matched:
            tcode, tname = matched
            extra_clauses.append(f"teacher_code = '{tcode}'")
            where_sql = f"WHERE {' AND '.join(extra_clauses)}"
            sql = f"""
SELECT
    teacher_code,
    teacher_name,
    program_id,
    course_name,
    course_type,
    desk_name,
    event_district,
    event_start_date,
    event_status,
    participants_attended
FROM v_llm_secure_teacher_performance
{where_sql}
ORDER BY event_start_date DESC
            """.strip()
            return (
                sql,
                "teacher_courses",
                f"Courses taught by {tname} ({tcode}){filter_desc}.",
                ChartSuggestion(
                    chart_type="bar",
                    x_key="course_name",
                    y_keys=["participants_attended"],
                    title=f"Participants Attended per Course — {tname}",
                ),
            )

        where_sql = f"WHERE {' AND '.join(extra_clauses)}" if extra_clauses else ""
        sql = f"""
SELECT
    teacher_code,
    MAX(teacher_name) AS teacher_name,
    MAX(employment_type) AS employment_type,
    MAX(desk_name) AS desk_name,
    COUNT(DISTINCT global_event_id) AS courses_taught,
    COALESCE(SUM(participants_attended), 0) AS total_participants_attended,
    ROUND(AVG(participants_attended)::numeric, 1) AS avg_participants_per_course
FROM v_llm_secure_teacher_performance
{where_sql}
GROUP BY teacher_code
ORDER BY total_participants_attended DESC
LIMIT 15
        """.strip()
        return (
            sql,
            "top_teachers",
            f"Top teachers ranked by participants attended and courses taught{filter_desc}.",
            ChartSuggestion(
                chart_type="bar",
                x_key="teacher_name",
                y_keys=["total_participants_attended", "courses_taught"],
                title="Top Teachers by Participants Attended",
            ),
        )

    if entity_clauses or any(w in q for w in ("list", "show courses", "programs", "upcoming", "ongoing", "event")):
        where_sql = f"WHERE {' AND '.join(entity_clauses)}" if entity_clauses else ""
        sql = f"""
SELECT
    program_id,
    course_event_name,
    COALESCE(course_label, course_name, course_type_code) AS course_type,
    desk_name,
    apex_name,
    event_district,
    event_start_date,
    event_status,
    total_registered_participants,
    new_participants_count,
    repeat_participants_count
FROM v_llm_secure_event_summary
{where_sql}
ORDER BY event_start_date DESC
LIMIT 100
        """.strip()
        return (
            sql,
            "filtered_events",
            f"Showing matching events and participant counts{filter_desc}.",
            ChartSuggestion(
                chart_type="bar",
                x_key="event_district" if not entity_clauses else "course_event_name",
                y_keys=["new_participants_count", "repeat_participants_count"],
                title=f"Events & Participants{filter_desc}",
            ),
        )

    if any(word in q for word in ("district", "state", "apex", "location", "city", "where")):
        col = "event_district" if "district" in q else ("event_state" if "state" in q else "apex_name")
        sql = f"""
SELECT
    COALESCE({col}, 'Unknown') AS {col},
    COUNT(DISTINCT global_event_id) AS total_events,
    COALESCE(SUM(total_registered_participants), 0) AS total_registrations,
    COALESCE(SUM(new_participants_count), 0) AS new_participants,
    COALESCE(SUM(repeat_participants_count), 0) AS repeat_participants
FROM v_llm_secure_event_summary
GROUP BY 1
ORDER BY total_registrations DESC
        """.strip()
        return (
            sql,
            "location_analytics",
            f"Events and registrations grouped by {col.replace('_', ' ')}.",
            ChartSuggestion(
                chart_type="bar",
                x_key=col,
                y_keys=["total_registrations", "total_events"],
                title=f"Programs by {col.replace('_', ' ').title()}",
            ),
        )

    if "desk" in q or "department" in q:
        sql = """
SELECT
    desk_id,
    COALESCE(desk_name, 'Desk ' || desk_id::text) AS desk_name,
    COUNT(DISTINCT global_event_id) AS total_events,
    COALESCE(SUM(total_registered_participants), 0) AS total_registrations,
    COALESCE(SUM(new_participants_count), 0) AS new_participants,
    COALESCE(SUM(repeat_participants_count), 0) AS repeat_participants
FROM v_llm_secure_event_summary
GROUP BY 1, 2
ORDER BY total_registrations DESC
        """.strip()
        return (
            sql,
            "desk_breakdown",
            "Events and participant registrations grouped by Desk.",
            ChartSuggestion(
                chart_type="bar",
                x_key="desk_name",
                y_keys=["total_registrations", "total_events"],
                title="Events & Registrations by Desk",
            ),
        )

    if any(word in q for word in ("participant", "student", "age", "payment", "transaction", "repeat")):
        sql = """
SELECT
    COALESCE(transaction_status, 'NA') AS transaction_status,
    COALESCE(participant_status, 'Unknown') AS participant_status,
    COUNT(DISTINCT global_participant_id) AS registrations_count,
    COUNT(DISTINCT global_contact_id) AS unique_participants
FROM v_llm_participant_registrations
GROUP BY 1, 2
ORDER BY registrations_count DESC
        """.strip()
        return (
            sql,
            "participant_registration_summary",
            "Participant registrations grouped by transaction status and participant status.",
            ChartSuggestion(
                chart_type="bar",
                x_key="transaction_status",
                y_keys=["registrations_count", "unique_participants"],
                title="Registrations by Payment & Attendance Status",
            ),
        )

    sql = """
SELECT
    COALESCE(course_label, course_name, course_type_code) AS course_type,
    COALESCE(desk_name, 'Unassigned') AS desk_name,
    COUNT(DISTINCT global_event_id) AS events_count,
    COALESCE(SUM(total_registered_participants), 0) AS total_registrations,
    COALESCE(SUM(new_participants_count), 0) AS new_participants,
    COALESCE(SUM(repeat_participants_count), 0) AS repeat_participants
FROM v_llm_secure_event_summary
GROUP BY 1, 2
ORDER BY total_registrations DESC
    """.strip()
    return (
        sql,
        "course_type_summary",
        "No external LangChain4j endpoint is connected yet and the query didn't match a specific built-in filter, so showing the summary by course type and desk.",
        ChartSuggestion(
            chart_type="bar",
            x_key="course_type",
            y_keys=["total_registrations", "events_count"],
            title="Registrations by Course Type",
        ),
    )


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
    if _PROMPT_INJECTION_PATTERN.search(question):
        raise OutOfContextError("Out of context: disallowed instruction or system-table reference.")

    cache = get_semantic_cache()
    schema_hash = compute_schema_hash(get_live_schema_context())
    if hasattr(cache, "mark_stale_if_schema_changed"):
        cache.mark_stale_if_schema_changed(schema_hash)

    if not force_refresh:
        try:
            cached = cache.lookup(question, schema_hash=schema_hash, threshold=SEMANTIC_CACHE_THRESHOLD)
        except TypeError:
            cached = cache.lookup(question)
        if cached and cached.confidence_score >= SEMANTIC_CACHE_THRESHOLD:
            try:
                safe_sql = validate_read_only_sql(cached.sql)
                df = run_query(safe_sql, desk_ids=desk_ids)
                base = dataframe_to_response(df, sql_query=safe_sql)
                base.suggested_chart = _infer_chart_from_df(base.columns, base.column_types, question)
                return NLPQueryResponse(
                    **base.model_dump(),
                    answer=cached.answer or f"Matched cached query (confidence {cached.confidence_score * 100:.1f}%).",
                    mode="semantic_cache",
                    intent=cached.intent,
                    confidence_score=cached.confidence_score,
                    cache_hit=True,
                    cache_id=getattr(cached, "cache_id", None),
                    retries_used=0,
                )
            except Exception as exc:
                logger.warning("Cached query id=%s failed execution (%s); marking invalid.", getattr(cached, "cache_id", None), exc)
                if getattr(cached, "cache_id", None) is not None and hasattr(cache, "set_status"):
                    cache.set_status(cached.cache_id, "invalid")

    effective_endpoint = (llm_endpoint or os.environ.get("LLM_API_URL") or "").strip()
    effective_key = llm_api_key or os.environ.get("LLM_API_KEY")
    effective_model = llm_model or os.environ.get("LLM_MODEL")

    if effective_endpoint:
        if hasattr(cache, "is_in_domain"):
            in_domain, domain_sim = cache.is_in_domain(question)
            if not in_domain:
                raise OutOfContextError(
                    f"Out of context (domain similarity {domain_sim:.2f}): ask about events, courses, "
                    "teachers, participants, desks, or apexes."
                )

        prompt = question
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
                    intent_template=parsed.intent_template,
                    sql_template=parsed.sql_template,
                    params=parsed.params,
                    created_by=user_name,
                )
                return NLPQueryResponse(
                    **base.model_dump(),
                    answer=answer_text,
                    mode="external_llm",
                    intent=parsed.intent,
                    confidence_score=None,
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
                "Constraint: Only use views/columns explicitly listed in the Database Schema above. "
                "Return valid JSON with 'in_scope': true and a valid read-only SELECT query in 'sql'."
            )

        raise RuntimeError(f"External LLM SQL failed after {MAX_RETRY_COUNT} attempts: {last_error}")

    raw_sql, intent, answer, chart = _builtin_nl_to_sql(question, desk_ids)
    safe_sql = validate_read_only_sql(raw_sql)
    df = run_query(safe_sql, desk_ids=desk_ids)
    base = dataframe_to_response(df, sql_query=safe_sql, suggested_chart=chart)
    return NLPQueryResponse(
        **base.model_dump(),
        answer=answer,
        mode="builtin_nlp",
        intent=intent,
        confidence_score=1.0,
        cache_hit=False,
        cache_id=None,
        retries_used=0,
    )
