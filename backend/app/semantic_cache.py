from __future__ import annotations

import calendar
import hashlib
import json
import logging
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import sqlglot
from sqlglot import exp

logger = logging.getLogger("roadster.semantic_cache")

DEFAULT_CACHE_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "semantic_cache.db"
EMBEDDING_MODEL_NAME = os.environ.get("ROADSTER_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
DOMAIN_GATE_THRESHOLD = float(os.environ.get("ROADSTER_DOMAIN_GATE_THRESHOLD", "0.58"))

DOMAIN_ANCHORS: tuple[str, ...] = (
    "total events courses registrations participants by desk and apex",
    "list of courses that happened in city month year with number of participants attended",
    "teacher performance courses taught participants attended full time part time",
    "when will teacher teach upcoming course schedule",
    "eligible teachers who have not taught course in last months inactive teachers",
    "upcoming ongoing completed cancelled events by state district city",
    "new participants vs repeat participants monthly registration trend",
    "participant journey history email contact id payment transaction status",
    "top teachers ranked by attendance course count and completion rate",
    "course type summary child and teen desk national desk",
    "teacher with base city Bengaluru",
    "teacher with base district Pune",
    "teacher with base state Uttar pradesh",
    "average participant age gender occupation by course",
    "events in karnataka maharashtra delhi uttar pradesh bihar tamil nadu gujarat pune bengaluru",
)

NEGATIVE_ANCHORS: tuple[str, ...] = (
    "cook a meal recipe butter food kitchen dinner",
    "weather forecast temperature rain tomorrow",
    "write python javascript code poem story essay joke",
    "employee salary payroll bank account password",
    "when will the teacher get marry",
    "marry the actor",
    "how many childern does this teacher have",
    "stock market crypto bitcoin sports cricket movie",
)


@dataclass(frozen=True)
class SemanticMatch:
    sql: str
    confidence_score: float
    intent: str = "semantic_cache_hit"
    answer: str | None = None
    explanation: str | None = None
    cache_id: int | None = None
    normalized_intent: str | None = None
    sample_question: str | None = None


def compute_schema_hash(schema_context: str) -> str:
    return hashlib.sha256(schema_context.encode("utf-8")).hexdigest()[:16]


_MONTH_MAP: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_MONTH_YEAR_RE = re.compile(
    r"\b(" + "|".join(_MONTH_MAP.keys()) + r")(?:\s+|,\s*|-)(?:(20\d{2})|'?([23]\d))\b",
    re.IGNORECASE,
)
_DAY_MONTH_YEAR_RE = re.compile(
    r"\b(\d{1,2})(?:\s+|-)(" + "|".join(_MONTH_MAP.keys()) + r")(?:\s+|,\s*|-)(?:(20\d{2})|'?([23]\d))\b",
    re.IGNORECASE,
)
_MONTH_DAY_YEAR_RE = re.compile(
    r"\b(" + "|".join(_MONTH_MAP.keys()) + r")\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,\s*|\s+)(?:(20\d{2})|'?([23]\d))\b",
    re.IGNORECASE,
)


def _parse_year_token(full_yr: str | None, short_yr: str | None) -> int:
    return int(full_yr) if full_yr else 2000 + int(short_yr or 0)


def _coerce_date_slot(val: str, *, is_end: bool = False) -> str | None:
    """Parse common date / month-year strings into YYYY-MM-DD, or return None if invalid."""
    cleaned = val.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return cleaned
    m_dmy = _DAY_MONTH_YEAR_RE.fullmatch(cleaned)
    if m_dmy:
        day, month, yr = int(m_dmy.group(1)), _MONTH_MAP[m_dmy.group(2).lower()], _parse_year_token(m_dmy.group(3), m_dmy.group(4))
        last_day = calendar.monthrange(yr, month)[1]
        if 1 <= day <= last_day:
            return f"{yr:04d}-{month:02d}-{day:02d}"
    m_mdy = _MONTH_DAY_YEAR_RE.fullmatch(cleaned)
    if m_mdy:
        month, day, yr = _MONTH_MAP[m_mdy.group(1).lower()], int(m_mdy.group(2)), _parse_year_token(m_mdy.group(3), m_mdy.group(4))
        last_day = calendar.monthrange(yr, month)[1]
        if 1 <= day <= last_day:
            return f"{yr:04d}-{month:02d}-{day:02d}"
    m_my = _MONTH_YEAR_RE.fullmatch(cleaned)
    if m_my:
        month, yr = _MONTH_MAP[m_my.group(1).lower()], _parse_year_token(m_my.group(2), m_my.group(3))
        day = calendar.monthrange(yr, month)[1] if is_end else 1
        return f"{yr:04d}-{month:02d}-{day:02d}"
    return None


_NON_CITY_WORDS = {
    "a", "an", "the", "all", "any", "each", "every", "this", "that", "last", "next",
    "past", "current", "upcoming", "ongoing", "cancelled", "completed", "active",
    "desk", "desks", "course", "courses", "event", "events", "teacher", "teachers",
    "participant", "participants", "total", "summary", "details", "detail", "report",
    "month", "year", "week", "day", "today", "yesterday", "tomorrow", "state", "district",
    "full", "part", "time", "fulltime", "parttime",
}
_KNOWN_STATES: tuple[str, ...] = (
    "andaman and nicobar islands", "andhra pradesh", "arunachal pradesh", "dadra and nagar haveli",
    "himachal pradesh", "jammu and kashmir", "madhya pradesh", "uttar pradesh", "west bengal",
    "tamil nadu", "assam", "bihar", "chandigarh", "chhattisgarh", "delhi", "goa", "gujarat",
    "haryana", "jharkhand", "karnataka", "kerala", "ladakh", "lakshadweep", "maharashtra",
    "manipur", "meghalaya", "mizoram", "nagaland", "odisha", "puducherry", "punjab",
    "rajasthan", "sikkim", "telangana", "tripura", "uttarakhand",
)
_APEX_RE = re.compile(
    r"\b((?!in\b|on\b|for\b|from\b|during\b|between\b|with\b|by\b|and\b|or\b|of\b|the\b|at\b)[A-Za-z]+(?:\s+(?!in\b|on\b|for\b|from\b|during\b|between\b|with\b|by\b|and\b|or\b|of\b|the\b|at\b)[A-Za-z]+)?)\s+apex\b",
    re.IGNORECASE,
)
_KNOWN_STATE_RE = re.compile(
    r"\b(" + "|".join(re.escape(s) for s in sorted(_KNOWN_STATES, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
_STATE_RE = re.compile(
    r"\bstate\s+(?:of\s+)?([A-Za-z]+(?:\s+(?!in\b|on\b|for\b|from\b|during\b|between\b|with\b|by\b|and\b|or\b)[A-Za-z]+){0,2})(?=\s+(?:in|on|for|from|during|between|with|by|and|or|\{\{)|[?!.]*$)",
    re.IGNORECASE,
)
_EMP_TYPE_RE = re.compile(r"\b(full[\s-]?time|part[\s-]?time)\b", re.IGNORECASE)
_CITY_IN_RE = re.compile(
    r"\bin\s+([A-Za-z]+(?:\s+(?!in\b|on\b|for\b|from\b|during\b|between\b|with\b|by\b|and\b|or\b)[A-Za-z]+)?)(?=\s+(?:in|on|for|from|during|between|with|by|and|or|\{\{)|[?!.]*$)",
    re.IGNORECASE,
)


def normalize_question(question: str) -> tuple[str, dict[str, Any]]:
    """Normalize an utterance into a canonical intent string + extracted slot values."""
    text = re.sub(r"\s+", " ", question.strip())
    text = re.sub(r"\bprogram\s+id\b", "program_id", text, flags=re.IGNORECASE)
    text = re.sub(r"\bcourse\s+id\b", "course_id", text, flags=re.IGNORECASE)
    text = re.sub(r"\bteacher\s+code\b", "teacher_code", text, flags=re.IGNORECASE)
    params: dict[str, Any] = {}

    def _replace_top(match: re.Match[str]) -> str:
        params["limit"] = int(match.group(2))
        return f"{match.group(1)} {{{{limit}}}}"

    normalized = re.sub(r"\b(top|first|limit)\s+(\d{1,4})\b", _replace_top, text, count=1, flags=re.IGNORECASE)

    # Extract teacher codes like KR0098, TCH-101, KA1234 (skip when preceded by program_id/course_id/etc.)
    def _replace_teacher_code(match: re.Match[str]) -> str:
        prefix = normalized[: match.start()].lower().rstrip(" =:")
        if prefix.endswith(("program_id", "course_id", "event_id", "contact_id")):
            return match.group(0)
        code = match.group(1).upper()
        params["teacher_code"] = code
        return "{{teacher_code}}"

    normalized = re.sub(r"\b([A-Za-z]{2,5}-?\d{2,6})\b", _replace_teacher_code, normalized, count=1)

    # Extract explicit program_id / course_id values (e.g. program_id K88041, program_id = c02875)
    def _replace_explicit_id(match: re.Match[str]) -> str:
        col = match.group(1).lower()
        val = match.group(2)
        params[col] = val
        return f"{col} {{{{{col}}}}}"

    normalized = re.sub(
        r"\b(program_id|course_id)\s*(?:=|is|:)?\s*([A-Za-z0-9_-]*\d[A-Za-z0-9_-]*)\b",
        _replace_explicit_id,
        normalized,
        count=1,
        flags=re.IGNORECASE,
    )

    # Normalize explicit DD Month YYYY / Month DD, YYYY into YYYY-MM-DD before slot extraction
    def _replace_dmy(match: re.Match[str]) -> str:
        day = int(match.group(1))
        month = _MONTH_MAP[match.group(2).lower()]
        yr = _parse_year_token(match.group(3), match.group(4))
        last_day = calendar.monthrange(yr, month)[1]
        return f"{yr:04d}-{month:02d}-{day:02d}" if 1 <= day <= last_day else match.group(0)

    def _replace_mdy(match: re.Match[str]) -> str:
        month = _MONTH_MAP[match.group(1).lower()]
        day = int(match.group(2))
        yr = _parse_year_token(match.group(3), match.group(4))
        last_day = calendar.monthrange(yr, month)[1]
        return f"{yr:04d}-{month:02d}-{day:02d}" if 1 <= day <= last_day else match.group(0)

    normalized = _DAY_MONTH_YEAR_RE.sub(_replace_dmy, normalized)
    normalized = _MONTH_DAY_YEAR_RE.sub(_replace_mdy, normalized)

    date_matches = re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", normalized)
    if len(date_matches) >= 2:
        params["date_from"] = date_matches[0]
        params["date_to"] = date_matches[1]
        normalized = normalized.replace(date_matches[0], "{{date_from}}", 1)
        normalized = normalized.replace(date_matches[1], "{{date_to}}", 1)
    elif len(date_matches) == 1:
        params["date_from"] = date_matches[0]
        normalized = normalized.replace(date_matches[0], "{{date_from}}", 1)
    else:
        my_matches = list(_MONTH_YEAR_RE.finditer(normalized))
        if len(my_matches) >= 2:
            m1 = _MONTH_MAP[my_matches[0].group(1).lower()]
            y1 = _parse_year_token(my_matches[0].group(2), my_matches[0].group(3))
            m2 = _MONTH_MAP[my_matches[1].group(1).lower()]
            y2 = _parse_year_token(my_matches[1].group(2), my_matches[1].group(3))
            last_day2 = calendar.monthrange(y2, m2)[1]
            params["year"] = y1
            params["month"] = m1
            params["date_from"] = f"{y1:04d}-{m1:02d}-01"
            params["date_to"] = f"{y2:04d}-{m2:02d}-{last_day2:02d}"
            normalized = _MONTH_YEAR_RE.sub("{{month_year}}", normalized, count=1)
            normalized = _MONTH_YEAR_RE.sub("{{month_year_end}}", normalized, count=1)
        elif len(my_matches) == 1:
            my_match = my_matches[0]
            month_num = _MONTH_MAP[my_match.group(1).lower()]
            year_num = _parse_year_token(my_match.group(2), my_match.group(3))
            last_day = calendar.monthrange(year_num, month_num)[1]
            params["year"] = year_num
            params["month"] = month_num
            params["date_from"] = f"{year_num:04d}-{month_num:02d}-01"
            params["date_to"] = f"{year_num:04d}-{month_num:02d}-{last_day:02d}"
            normalized = _MONTH_YEAR_RE.sub("{{month_year}}", normalized, count=1)
        else:
            year_match = re.search(r"\b(20\d{2})\b", normalized)
            if year_match:
                year = int(year_match.group(1))
                params["year"] = year
                params["date_from"] = f"{year:04d}-01-01"
                params["date_to"] = f"{year:04d}-12-31"
                normalized = normalized.replace(year_match.group(1), "{{year}}", 1)

    def _replace_apex(match: re.Match[str]) -> str:
        prefix = match.group(1).strip()
        if prefix.lower() in _NON_CITY_WORDS:
            return match.group(0)
        if prefix.lower() == "ashram":
            params["apex_name"] = "Ashram Apex"
        else:
            params["apex_name"] = prefix.title()
            if prefix.lower() in _KNOWN_STATES:
                params["state"] = prefix.title()
        return "{{apex_name}}"

    normalized = _APEX_RE.sub(_replace_apex, normalized, count=1)

    def _replace_known_state(match: re.Match[str]) -> str:
        params["state"] = match.group(1).strip().title()
        return "{{state}}"

    if _KNOWN_STATE_RE.search(normalized):
        normalized = _KNOWN_STATE_RE.sub(_replace_known_state, normalized, count=1)
    else:
        def _replace_state(match: re.Match[str]) -> str:
            candidate = match.group(1).strip()
            params["state"] = candidate.title()
            return "state {{state}}"

        normalized = _STATE_RE.sub(_replace_state, normalized, count=1)

    def _replace_emp(match: re.Match[str]) -> str:
        raw_emp = re.sub(r"[\s-]+", "", match.group(1).lower())
        params["employment_type"] = "FullTime" if raw_emp == "fulltime" else "PartTime"
        return "{{employment_type}}"

    normalized = _EMP_TYPE_RE.sub(_replace_emp, normalized, count=1)

    def _replace_city(match: re.Match[str]) -> str:
        candidate = match.group(1).strip()
        words = candidate.lower().split()
        if not words or any(w in _NON_CITY_WORDS for w in words):
            return match.group(0)
        params["city"] = candidate.title()
        return "in {{city}}"

    normalized = _CITY_IN_RE.sub(_replace_city, normalized, count=1)

    normalized = re.sub(r"[?!.]+$", "", normalized).strip().lower()
    return normalized, params


def parameterize_sql(sql: str, params: dict[str, Any]) -> str:
    """Replace extracted literal slot values in SQL with {{placeholder}} tokens."""
    templated = sql
    for id_slot in ("teacher_code", "program_id", "course_id"):
        if id_slot in params:
            val_re = re.escape(str(params[id_slot]))
            templated = re.sub(rf"'{val_re}'", f"{{{{{id_slot}}}}}", templated, flags=re.IGNORECASE)
    if "apex_name" in params:
        apex_val = re.escape(str(params["apex_name"]))
        templated = re.sub(rf"'{apex_val}\s+Apex'", "{{apex_name}}", templated, flags=re.IGNORECASE)
        templated = re.sub(rf"'{apex_val}'", "{{apex_name}}", templated, flags=re.IGNORECASE)
    if "state" in params:
        st = re.escape(str(params["state"]))
        templated = re.sub(rf"'{st}\s+Apex'", "{{state}} || ' Apex'", templated, flags=re.IGNORECASE)
        templated = re.sub(rf"'%{st}%'", "'%' || {{state}} || '%'", templated, flags=re.IGNORECASE)
        templated = re.sub(rf"'{st}'", "{{state}}", templated, flags=re.IGNORECASE)
    if "employment_type" in params:
        emp = re.escape(str(params["employment_type"]))
        templated = re.sub(rf"'{emp}'", "{{employment_type}}", templated, flags=re.IGNORECASE)
    if "city" in params:
        city = re.escape(str(params["city"]))
        if re.search(rf"'{city}'", templated, flags=re.IGNORECASE):
            templated = re.sub(rf"'{city}'", "{{city}}", templated, flags=re.IGNORECASE)
            # Drop redundant event_state filter when event_city/event_district is parameterized
            if re.search(r"\b(event_city|event_district)\s*=\s*\{\{city\}\}", templated, flags=re.IGNORECASE):
                templated = re.sub(
                    r"\bevent_state\s*=\s*'[^']*'\s+AND\s+",
                    "",
                    templated,
                    flags=re.IGNORECASE,
                )
                templated = re.sub(
                    r"\s+AND\s+event_state\s*=\s*'[^']*'",
                    "",
                    templated,
                    flags=re.IGNORECASE,
                )
    if "date_from" in params:
        df = re.escape(str(params["date_from"]))
        templated = re.sub(rf"'{df}'", "{{date_from}}", templated)
    if "date_to" in params:
        dt = re.escape(str(params["date_to"]))
        templated = re.sub(rf"'{dt}'", "{{date_to}}", templated)
    if "year" in params:
        yr = int(params["year"])
        templated = re.sub(rf"\b{yr}\b(?=\s*(?:[,)\s]|$))", "{{year}}", templated)
    if "limit" in params:
        lim = int(params["limit"])
        templated = re.sub(rf"\bLIMIT\s+{lim}\b", "LIMIT {{limit}}", templated, flags=re.IGNORECASE)
    return templated


_SKIP_AST_LITERALS = {
    "cancelled", "not cancelled", "active", "inactive", "completed", "ongoing",
    "upcoming", "registered", "attended", "confirmed", "paid", "pending", "failed",
    "fulltime", "parttime", "full time", "part time",
}


def _extract_col_name(node: exp.Expression) -> str | None:
    """Recursively unwrap SQL expressions (LOWER, UPPER, TRIM, CAST) to get the column name.

    Args:
        node: A sqlglot AST expression on one side of a comparison predicate.

    Returns:
        Lowercase column name if found, otherwise None.
    """
    if isinstance(node, exp.Column):
        return node.name.lower()
    if isinstance(node, (exp.Lower, exp.Upper, exp.Trim, exp.Cast)):
        return _extract_col_name(node.this)
    if hasattr(node, "this") and isinstance(node.this, exp.Expression):
        return _extract_col_name(node.this)
    return None


def ast_parameterize_sql_and_intent(
    question: str,
    sql: str,
    intent: str,
    params: dict[str, Any],
    dialect: str = "postgres",
) -> tuple[str, str, dict[str, Any]]:
    """Parameterize user-supplied WHERE equality literals using a sqlglot AST.

    Walks `EQ` predicates in the parsed SQL (e.g. `LOWER(program_id) = LOWER('c02875')`)
    and replaces literals that also appear as standalone tokens in `question` with
    `{{column_name}}` placeholders in both the SQL template and normalized intent.
    Fixed status/system literals (e.g. `'Cancelled'`, `'Active'`) and values already
    extracted by `normalize_question()` are left untouched.

    Args:
        question: Original user question.
        sql: SQL query (already regex-parameterized if applicable).
        intent: Normalized intent string from `normalize_question()`.
        params: Previously extracted slot values.
        dialect: SQL dialect passed to sqlglot (`"postgres"` or `"duckdb"`).

    Returns:
        Tuple of `(updated_sql_template, updated_intent, updated_params)`.
    """
    try:
        parsed = sqlglot.parse_one(sql, read=dialect)
    except Exception:
        return sql, intent, params

    updated_sql = sql
    updated_intent = intent
    updated_params = dict(params)
    existing_vals = {str(v).strip().lower() for v in updated_params.values()}
    q_lower = question.lower()

    for eq_node in parsed.find_all(exp.EQ):
        left, right = eq_node.left, eq_node.right
        col_name = _extract_col_name(left)
        lit_node = right
        if col_name is None:
            col_name = _extract_col_name(right)
            lit_node = left
        if not col_name or not isinstance(lit_node, exp.Literal):
            continue

        raw_val = str(lit_node.this)
        if not raw_val or "{{" in raw_val:
            continue
        if raw_val.lower() in _SKIP_AST_LITERALS:
            continue

        # Only parameterize literals that actually appear as a token in the user's question
        if not re.search(rf"(?<!\w){re.escape(raw_val)}(?!\w)", q_lower, flags=re.IGNORECASE):
            continue

        # Skip only if this exact literal is already absent from the SQL (i.e. already parameterized)
        if lit_node.is_string:
            if not re.search(rf"'{re.escape(raw_val)}'", updated_sql, flags=re.IGNORECASE):
                continue
        elif not re.search(rf"\b{re.escape(raw_val)}\b", updated_sql):
            continue

        slot = col_name
        if slot in updated_params and str(updated_params[slot]).lower() != raw_val.lower():
            idx = 2
            while f"{col_name}_{idx}" in updated_params:
                idx += 1
            slot = f"{col_name}_{idx}"

        typed_val: Any = int(raw_val) if (not lit_node.is_string and raw_val.lstrip("-").isdigit()) else raw_val
        updated_params[slot] = typed_val
        existing_vals.add(raw_val.lower())

        if lit_node.is_string:
            updated_sql = re.sub(rf"'{re.escape(raw_val)}'", f"{{{{{slot}}}}}", updated_sql, flags=re.IGNORECASE)
        else:
            updated_sql = re.sub(rf"\b{re.escape(raw_val)}\b", f"{{{{{slot}}}}}", updated_sql)

        updated_intent = re.sub(
            rf"(?<!\w){re.escape(raw_val)}(?!\w)",
            f"{{{{{slot}}}}}",
            updated_intent,
            count=1,
            flags=re.IGNORECASE,
        )

    return updated_sql, updated_intent, updated_params


def _extract_slots_from_template(question: str, cached_intent: str) -> dict[str, Any] | None:
    """Align a raw question against a cached `normalized_intent` to extract `{{slot}}` values.

    Builds an anchored regex from `cached_intent` by escaping fixed words and turning
    each `{{slot_name}}` into a named capture group. Used at lookup time so arbitrary
    IDs (e.g. `program_id c09999`) are extracted even without a dedicated regex in
    `normalize_question()`.

    Args:
        question: Incoming raw user question.
        cached_intent: Stored `normalized_intent` containing `{{slot}}` placeholders.

    Returns:
        Dict of `{slot_name: value}` if the question matches the template structure
        (or `{}` if `cached_intent` has no slots), otherwise `None`.
    """
    slots = re.findall(r"\{\{([a-z0-9_]+)\}\}", cached_intent)
    if not slots:
        return {}

    cleaned_q = re.sub(r"[?!.]+$", "", re.sub(r"\s+", " ", question.strip()))
    cleaned_q = re.sub(r"\bprogram\s+id\b", "program_id", cleaned_q, flags=re.IGNORECASE)
    cleaned_q = re.sub(r"\bcourse\s+id\b", "course_id", cleaned_q, flags=re.IGNORECASE)
    cleaned_q = re.sub(r"\bteacher\s+code\b", "teacher_code", cleaned_q, flags=re.IGNORECASE)
    parts = re.split(r"(\{\{[a-z0-9_]+\}\})", cached_intent.lower())
    pattern_parts: list[str] = ["^"]
    seen_groups: set[str] = set()
    for part in parts:
        m = re.fullmatch(r"\{\{([a-z0-9_]+)\}\}", part)
        if m:
            name = m.group(1)
            if name not in seen_groups:
                seen_groups.add(name)
                pattern_parts.append(f"(?P<{name}>.+?)")
            else:
                pattern_parts.append(r".+?")
        else:
            pattern_parts.append(re.escape(part))
    pattern_parts.append("$")

    match = re.match("".join(pattern_parts), cleaned_q, flags=re.IGNORECASE)
    if not match:
        return None
    extracted: dict[str, Any] = {}
    for k, v in match.groupdict().items():
        val = v.strip()
        if not val:
            return None
        if k in ("date_from", "date_to"):
            coerced = _coerce_date_slot(val, is_end=(k == "date_to"))
            if coerced is None:
                return None
            extracted[k] = coerced
        elif val.isdigit() and k in ("limit", "year", "month"):
            extracted[k] = int(val)
        else:
            extracted[k] = val
    return extracted


def _extract_missing_id_slots(
    question: str,
    cached_intent: str,
    already_extracted: dict[str, Any],
) -> dict[str, Any]:
    """Fallback ID slot extractor when phrasing varies from `cached_intent`.

    When `_extract_slots_from_template()` returns `None` due to minor wording differences
    (e.g. `"course"` vs `"program"`), this checks if `cached_intent` has a single
    unfilled `{{slot}}` and `question` has a single unextracted alphanumeric/numeric ID
    token (e.g. `p139761`), mapping that token to the missing slot.

    Args:
        question: Incoming raw user question.
        cached_intent: Stored `normalized_intent` from the best vector match.
        already_extracted: Slots already extracted by `normalize_question()`.

    Returns:
        Dict containing the inferred `{slot: value}` if unambiguous, else `{}`.
    """
    required_slots = [s for s in re.findall(r"\{\{([a-z0-9_]+)\}\}", cached_intent) if s not in already_extracted]
    if not required_slots:
        return {}

    extracted_vals = {str(v).lower() for v in already_extracted.values()}
    cached_words = set(re.findall(r"[a-z0-9_]+", cached_intent.lower()))
    id_tokens = [
        tok
        for tok in re.findall(r"[A-Za-z0-9_-]+", question)
        if any(ch.isdigit() for ch in tok)
        and tok.lower() not in cached_words
        and tok.lower() not in extracted_vals
    ]

    result: dict[str, Any] = {}
    if len(required_slots) == 1 and len(id_tokens) == 1:
        slot = required_slots[0]
        val = id_tokens[0]
        result[slot] = int(val) if val.isdigit() and slot in ("limit", "year", "month") else val
    return result


def canonicalize_sql(sql: str, dialect: str = "postgres") -> str:
    if "{{" in sql and "}}" in sql:
        return re.sub(r"\s+", " ", sql.strip()).rstrip(";")
    try:
        parsed = sqlglot.parse_one(sql, read=dialect)
        return parsed.sql(dialect=dialect, pretty=False)
    except Exception:
        return re.sub(r"\s+", " ", sql.strip()).rstrip(";")


def bind_sql_template(sql_template: str, params: dict[str, Any]) -> str:
    """Bind safe typed placeholders (e.g. {{limit}}, {{year}}, {{date_from}}) into SQL template."""
    rendered = sql_template
    for key, value in params.items():
        token = f"{{{{{key}}}}}"
        if token not in rendered:
            continue
        if isinstance(value, int):
            rendered = rendered.replace(token, str(value))
        elif isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            rendered = rendered.replace(token, f"'{value}'")
        else:
            safe_str = str(value).replace("'", "''")
            rendered = rendered.replace(token, f"'{safe_str}'")
    return rendered


class _HashEmbedder:
    """Deterministic lightweight fallback embedder for offline tests when ONNX model isn't cached."""

    dim = 384
    is_semantic = False

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row_idx, text in enumerate(texts):
            tokens = re.findall(r"[a-z0-9_]+", text.lower())
            if not tokens:
                vecs[row_idx, 0] = 1.0
                continue
            for tok in tokens:
                digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
                idx = int.from_bytes(digest[:4], "little") % self.dim
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                vecs[row_idx, idx] += sign
            norm = float(np.linalg.norm(vecs[row_idx]))
            if norm > 0:
                vecs[row_idx] /= norm
        return vecs


class _FastEmbedder:
    is_semantic = True

    def __init__(self, model_name: str) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model_name)

    def embed(self, texts: list[str]) -> np.ndarray:
        vectors = list(self._model.embed(texts))
        arr = np.asarray(vectors, dtype=np.float32)
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        return arr / norms


_METRIC_DIMENSION_KEYWORDS = {
    "participant", "participants", "attended", "attendance", "registered", "registrations",
    "new", "repeat", "teacher", "teachers", "instructor", "payment", "transaction",
    "age", "gender", "occupation", "district", "state", "desk", "apex", "email",
    "phone", "average", "avg", "count", "sum", "total", "status", "category", "language",
    "eligible", "inactive", "never", "untaught",
}


def _cache_match_covers_question(
    new_intent: str,
    cached_intent: str,
    cached_sql: str,
    extracted_params: dict[str, Any] | None = None,
) -> bool:
    """Validate that a vector-matched cache entry safely covers the incoming question.

    Rejects false-positive vector matches when:
    1. The new question is significantly longer (extra clauses/requests).
    2. It introduces metric/dimension keywords absent from both `cached_intent` and `cached_sql`.
    3. It contains an alphanumeric/numeric ID token that wasn't extracted into `extracted_params`.
    4. Required `{{slot}}` placeholders in `cached_intent` could not be populated.

    Args:
        new_intent: Normalized intent of the incoming question.
        cached_intent: Stored `normalized_intent` of the candidate cache entry.
        cached_sql: Stored `sql_template` of the candidate cache entry.
        extracted_params: Merged slot values extracted from the incoming question.

    Returns:
        True if the cached template can safely serve the question, False otherwise.
    """
    new_words = re.findall(r"[a-z0-9_]+", new_intent.lower())
    cached_words = set(re.findall(r"[a-z0-9_]+", cached_intent.lower()))
    if len(new_words) > max(len(cached_words) * 1.45, len(cached_words) + 4):
        return False
    sql_lower = cached_sql.lower()
    for word in set(new_words):
        if word in _METRIC_DIMENSION_KEYWORDS and word not in cached_words and word not in sql_lower:
            return False

    # Reject if incoming question has an unextracted alphanumeric/numeric ID token not in cached_intent
    extracted_vals = {str(v).lower() for v in (extracted_params or {}).values()}
    for tok in set(new_words):
        if any(ch.isdigit() for ch in tok) and tok not in cached_words and tok not in extracted_vals:
            return False

    # Reject if cached_intent requires {{slot}} placeholders that were not extracted
    required_slots = set(re.findall(r"\{\{([a-z0-9_]+)\}\}", cached_intent))
    new_slots = set(re.findall(r"\{\{([a-z0-9_]+)\}\}", new_intent))
    for s in new_slots & {"program_id", "course_id", "teacher_code", "employment_type", "limit"}:
        if s not in required_slots and f"{{{{{s}}}}}" not in sql_lower:
            return False
    if required_slots:
        if extracted_params is None:
            if not required_slots.issubset(new_slots):
                return False
        else:
            available_slots = set(extracted_params.keys())
            if "date_from" in extracted_params:
                available_slots.update({"month_year", "month_year_end", "year"})
            if not required_slots.issubset(available_slots):
                return False
    return True


class SQLiteSemanticCache:
    """Lightweight SQLite + numpy vector cache for normalized NLP -> SQL mappings."""

    def __init__(self, db_path: Path | str | None = None, embedder_mode: str | None = None) -> None:
        self.db_path = Path(db_path or os.environ.get("SEMANTIC_CACHE_DB_PATH") or DEFAULT_CACHE_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._embedder_mode = (embedder_mode or os.environ.get("ROADSTER_EMBEDDER_MODE") or "auto").lower()
        self._embedder: _FastEmbedder | _HashEmbedder | None = None
        self._anchor_matrix: np.ndarray | None = None
        self._neg_anchor_matrix: np.ndarray | None = None
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS semantic_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    normalized_intent TEXT NOT NULL UNIQUE,
                    sample_question TEXT NOT NULL,
                    sql_template TEXT NOT NULL,
                    params_json TEXT NOT NULL DEFAULT '{}',
                    intent_label TEXT NOT NULL,
                    answer_template TEXT,
                    explanation TEXT,
                    schema_hash TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    last_confidence REAL,
                    created_by TEXT NOT NULL DEFAULT 'system',
                    review_note TEXT,
                    flagged_by TEXT,
                    embedding BLOB NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cols = {r[1] for r in conn.execute("PRAGMA table_info(semantic_cache)").fetchall()}
            if "review_note" not in cols:
                conn.execute("ALTER TABLE semantic_cache ADD COLUMN review_note TEXT")
            if "flagged_by" not in cols:
                conn.execute("ALTER TABLE semantic_cache ADD COLUMN flagged_by TEXT")
            if "explanation" not in cols:
                conn.execute("ALTER TABLE semantic_cache ADD COLUMN explanation TEXT")
            conn.commit()

    def _get_embedder(self) -> _FastEmbedder | _HashEmbedder:
        if self._embedder is not None:
            return self._embedder
        if self._embedder_mode == "hash":
            self._embedder = _HashEmbedder()
            return self._embedder
        try:
            self._embedder = _FastEmbedder(EMBEDDING_MODEL_NAME)
            logger.info("Loaded FastEmbed model '%s' for semantic cache.", EMBEDDING_MODEL_NAME)
        except Exception as exc:
            logger.warning("Falling back to hash embedder (FastEmbed unavailable: %s).", exc)
            self._embedder = _HashEmbedder()
        return self._embedder

    def _embed_one(self, text: str) -> np.ndarray:
        return self._get_embedder().embed([text])[0]

    def is_in_domain(self, question: str) -> tuple[bool, float]:
        """Check whether a question is semantically close to analytics domain anchors."""
        embedder = self._get_embedder()
        if not embedder.is_semantic:
            return True, 1.0
        if self._anchor_matrix is None:
            self._anchor_matrix = embedder.embed(list(DOMAIN_ANCHORS))
        if self._neg_anchor_matrix is None:
            self._neg_anchor_matrix = embedder.embed(list(NEGATIVE_ANCHORS))
        q_vec = self._embed_one(question)
        max_pos = float(np.max(self._anchor_matrix @ q_vec))
        max_neg = float(np.max(self._neg_anchor_matrix @ q_vec))
        in_domain = max_pos >= DOMAIN_GATE_THRESHOLD and max_pos > max_neg
        return in_domain, max_pos

    def mark_stale_if_schema_changed(self, current_schema_hash: str) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE semantic_cache
                SET status = 'stale', updated_at = ?
                WHERE status = 'active' AND schema_hash != ?
                """,
                (now, current_schema_hash),
            )
            conn.commit()
            return int(cur.rowcount or 0)

    def _load_active_rows(self, schema_hash: str | None = None) -> list[sqlite3.Row]:
        with self._connect() as conn:
            if schema_hash:
                return conn.execute(
                    "SELECT * FROM semantic_cache WHERE status = 'active' AND schema_hash = ?",
                    (schema_hash,),
                ).fetchall()
            return conn.execute("SELECT * FROM semantic_cache WHERE status = 'active'").fetchall()

    def _score_and_filter_rows(
        self,
        question: str,
        normalized_intent: str,
        extracted_params: dict[str, Any],
        rows: list[sqlite3.Row],
        *,
        min_score: float = 0.0,
    ) -> list[tuple[sqlite3.Row, float, dict[str, Any]]]:
        """Score active cache entries and return those passing _cache_match_covers_question in descending order."""
        q_vec = self._embed_one(normalized_intent)
        vectors = []
        valid_rows = []
        for row in rows:
            vec = np.frombuffer(row["embedding"], dtype=np.float32)
            if vec.shape == q_vec.shape:
                vectors.append(vec)
                valid_rows.append(row)

        if not valid_rows:
            return []

        matrix = np.vstack(vectors)
        scores = matrix @ q_vec
        sorted_indices = np.argsort(scores)[::-1]

        covered: list[tuple[sqlite3.Row, float, dict[str, Any]]] = []
        for idx in sorted_indices:
            score = float(scores[int(idx)])
            if score < min_score:
                break
            row = valid_rows[int(idx)]
            aligned = _extract_slots_from_template(question, row["normalized_intent"])
            merged_extracted = {**(aligned or {}), **extracted_params}
            if aligned is None:
                merged_extracted.update(
                    _extract_missing_id_slots(question, row["normalized_intent"], merged_extracted)
                )
            if _cache_match_covers_question(
                normalized_intent,
                row["normalized_intent"],
                row["sql_template"],
                merged_extracted,
            ):
                covered.append((row, score, merged_extracted))

        return covered

    def lookup(
        self,
        question: str,
        *,
        schema_hash: str | None = None,
        threshold: float = 0.90,
    ) -> SemanticMatch | None:
        normalized_intent, extracted_params = normalize_question(question)
        rows = self._load_active_rows(schema_hash)
        if not rows:
            return None

        # Fast exact normalized-intent shortcut
        for row in rows:
            if row["normalized_intent"] == normalized_intent:
                return self._record_hit(row, 1.0, extracted_params)

        # Template-guided slot alignment shortcut (handles arbitrary IDs like c02875 / program_id)
        for row in rows:
            if "{{" in row["normalized_intent"]:
                aligned = _extract_slots_from_template(question, row["normalized_intent"])
                if aligned is not None:
                    merged = {**aligned, **extracted_params}
                    if _cache_match_covers_question(
                        normalized_intent,
                        row["normalized_intent"],
                        row["sql_template"],
                        merged,
                    ):
                        return self._record_hit(row, 1.0, merged)

        covered = self._score_and_filter_rows(
            question,
            normalized_intent,
            extracted_params,
            rows,
            min_score=threshold,
        )
        if not covered:
            return None

        best_row, best_score, merged_extracted = covered[0]
        return self._record_hit(best_row, best_score, merged_extracted)

    def lookup_top_n(
        self,
        question: str,
        *,
        schema_hash: str | None = None,
        top_n: int = 2,
        min_score: float = 0.50,
    ) -> list[SemanticMatch]:
        """Return up to top_n active cache entries ranked by embedding similarity, without recording hits."""
        if top_n <= 0:
            return []
        normalized_intent, _ = normalize_question(question)
        rows = self._load_active_rows(schema_hash)
        if not rows:
            return []

        q_vec = self._embed_one(normalized_intent)
        vectors = []
        valid_rows = []
        for row in rows:
            vec = np.frombuffer(row["embedding"], dtype=np.float32)
            if vec.shape == q_vec.shape:
                vectors.append(vec)
                valid_rows.append(row)

        if not valid_rows:
            return []

        matrix = np.vstack(vectors)
        scores = matrix @ q_vec
        sorted_indices = np.argsort(scores)[::-1]

        results: list[SemanticMatch] = []
        for idx in sorted_indices:
            score = float(scores[int(idx)])
            if score < min_score:
                break
            row = valid_rows[int(idx)]
            saved_params = json.loads(row["params_json"] or "{}")
            example_sql = bind_sql_template(row["sql_template"], saved_params)
            results.append(
                SemanticMatch(
                    sql=example_sql,
                    confidence_score=round(score, 4),
                    intent=row["intent_label"],
                    answer=row["answer_template"],
                    explanation=row["explanation"] if "explanation" in row.keys() else None,
                    cache_id=int(row["id"]),
                    normalized_intent=row["normalized_intent"],
                    sample_question=row["sample_question"],
                )
            )
            if len(results) >= top_n:
                break
        return results

    def _record_hit(self, row: sqlite3.Row, score: float, extracted_params: dict[str, Any]) -> SemanticMatch:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE semantic_cache SET hit_count = hit_count + 1, last_confidence = ?, updated_at = ? WHERE id = ?",
                (round(score, 4), now, row["id"]),
            )
            conn.commit()

        saved_params = json.loads(row["params_json"] or "{}")
        merged_params = {**saved_params, **extracted_params}
        sql = bind_sql_template(row["sql_template"], merged_params)
        return SemanticMatch(
            sql=sql,
            confidence_score=round(score, 4),
            intent=row["intent_label"],
            answer=row["answer_template"],
            explanation=row["explanation"] if "explanation" in row.keys() else None,
            cache_id=int(row["id"]),
            normalized_intent=row["normalized_intent"],
        )

    def store(
        self,
        question: str,
        sql: str,
        intent: str,
        *,
        schema_hash: str = "",
        answer: str | None = None,
        explanation: str | None = None,
        intent_template: str | None = None,
        sql_template: str | None = None,
        params: dict[str, Any] | None = None,
        created_by: str = "system",
        status: str = "active",
    ) -> int:
        norm_intent, extracted_params = normalize_question(question)
        final_intent = norm_intent.strip().lower()
        merged_params = {**extracted_params, **(params or {})}
        raw_template = parameterize_sql(sql_template or sql, merged_params)
        if "{{" not in raw_template:
            raw_template, final_intent, merged_params = ast_parameterize_sql_and_intent(
                question, raw_template, final_intent, merged_params
            )
        else:
            # Parameterize any remaining equality literals (e.g. {{course_name}}) into final_intent
            _, final_intent, merged_params = ast_parameterize_sql_and_intent(
                question, sql, final_intent, merged_params
            )
            raw_template = parameterize_sql(raw_template, merged_params)
        final_sql = canonicalize_sql(raw_template)
        vec = self._embed_one(final_intent).astype(np.float32).tobytes()
        now = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO semantic_cache (
                    normalized_intent, sample_question, sql_template, params_json,
                    intent_label, answer_template, explanation, schema_hash, status, hit_count,
                    last_confidence, created_by, embedding, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1.0, ?, ?, ?, ?)
                ON CONFLICT(normalized_intent) DO UPDATE SET
                    sample_question = excluded.sample_question,
                    sql_template = excluded.sql_template,
                    params_json = excluded.params_json,
                    intent_label = excluded.intent_label,
                    answer_template = excluded.answer_template,
                    explanation = excluded.explanation,
                    schema_hash = excluded.schema_hash,
                    status = excluded.status,
                    embedding = excluded.embedding,
                    updated_at = excluded.updated_at
                """,
                (
                    final_intent,
                    question.strip(),
                    final_sql,
                    json.dumps(merged_params),
                    intent,
                    answer,
                    explanation,
                    schema_hash,
                    status,
                    created_by,
                    vec,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT id FROM semantic_cache WHERE normalized_intent = ?",
                (final_intent,),
            ).fetchone()
            return int(row["id"])

    def list_entries(self, *, status: str | None = None, search: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        args: list[Any] = []
        if status and status != "all":
            clauses.append("status = ?")
            args.append(status)
        if search and search.strip():
            term = f"%{search.strip()}%"
            clauses.append("(normalized_intent LIKE ? OR sample_question LIKE ? OR sql_template LIKE ? OR intent_label LIKE ?)")
            args.extend([term, term, term, term])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT id, normalized_intent, sample_question, sql_template, params_json,
                       intent_label, answer_template, explanation, schema_hash, status, hit_count,
                       last_confidence, created_by, review_note, flagged_by, created_at, updated_at
                FROM semantic_cache
                {where}
                ORDER BY updated_at DESC, id DESC
                """,
                args,
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "normalized_intent": r["normalized_intent"],
                "sample_question": r["sample_question"],
                "sql_template": r["sql_template"],
                "params": json.loads(r["params_json"] or "{}"),
                "intent_label": r["intent_label"],
                "answer_template": r["answer_template"],
                "explanation": r["explanation"],
                "schema_hash": r["schema_hash"],
                "status": r["status"],
                "hit_count": int(r["hit_count"]),
                "last_confidence": r["last_confidence"],
                "created_by": r["created_by"],
                "review_note": r["review_note"],
                "flagged_by": r["flagged_by"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def update_entry(
        self,
        cache_id: int,
        *,
        normalized_intent: str | None = None,
        sql_template: str | None = None,
        answer_template: str | None = None,
        status: str | None = None,
        schema_hash: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM semantic_cache WHERE id = ?", (cache_id,)).fetchone()
            if not existing:
                return None

            next_intent = (normalized_intent or existing["normalized_intent"]).strip().lower()
            next_sql = canonicalize_sql(sql_template) if sql_template is not None else existing["sql_template"]
            next_answer = answer_template if answer_template is not None else existing["answer_template"]
            next_status = status or existing["status"]
            next_hash = schema_hash or existing["schema_hash"]
            next_vec = (
                self._embed_one(next_intent).astype(np.float32).tobytes()
                if normalized_intent is not None
                else existing["embedding"]
            )
            now = datetime.now(timezone.utc).isoformat()
            clear_review = next_status == "active"
            conn.execute(
                """
                UPDATE semantic_cache
                SET normalized_intent = ?, sql_template = ?, answer_template = ?,
                    status = ?, schema_hash = ?, embedding = ?,
                    review_note = CASE WHEN ? THEN NULL ELSE review_note END,
                    flagged_by = CASE WHEN ? THEN NULL ELSE flagged_by END,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    next_intent,
                    next_sql,
                    next_answer,
                    next_status,
                    next_hash,
                    next_vec,
                    clear_review,
                    clear_review,
                    now,
                    cache_id,
                ),
            )
            conn.commit()
        entries = [e for e in self.list_entries() if e["id"] == cache_id]
        return entries[0] if entries else None

    def set_status(
        self,
        cache_id: int,
        status: str,
        *,
        review_note: str | None = None,
        flagged_by: str | None = None,
    ) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE semantic_cache
                SET status = ?,
                    review_note = COALESCE(?, review_note),
                    flagged_by = COALESCE(?, flagged_by),
                    updated_at = ?
                WHERE id = ?
                """,
                (status, review_note, flagged_by, now, cache_id),
            )
            conn.commit()
            return bool(cur.rowcount)

    def delete_entry(self, cache_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM semantic_cache WHERE id = ?", (cache_id,))
            conn.commit()
            return bool(cur.rowcount)


def validate_sql_ast_allowlist(sql: str, allowed_tables: set[str], dialect: str = "postgres") -> str:
    """Parse SQL with sqlglot and enforce single-statement read-only SELECT + table allowlist."""
    cleaned = sql.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    cleaned = cleaned.strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("Empty SQL query.")

    try:
        statements = sqlglot.parse(cleaned, read=dialect)
    except Exception as exc:
        raise ValueError(f"Invalid SQL syntax: {exc}") from exc

    if len(statements) != 1 or statements[0] is None:
        raise ValueError("Only a single SQL statement is permitted.")

    stmt = statements[0]
    if not isinstance(stmt, (exp.Select, exp.Union, exp.Subquery)):
        raise ValueError("Only read-only SELECT queries are permitted.")

    cte_names = {
        cte.alias_or_name.lower()
        for cte in stmt.find_all(exp.CTE)
        if cte.alias_or_name
    }
    referenced = {
        tbl.name.lower()
        for tbl in stmt.find_all(exp.Table)
        if tbl.name and tbl.name.lower() not in cte_names
    }
    disallowed = sorted(referenced - {t.lower() for t in allowed_tables})
    if disallowed:
        raise ValueError(f"Query references disallowed table/view(s): {', '.join(disallowed)}")

    return cleaned
