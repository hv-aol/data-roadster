from __future__ import annotations

import concurrent.futures
import contextvars
import logging
import random
import re
import threading
import time
from datetime import date, timedelta
from typing import Any

import pandas as pd
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from ..auth import AuthenticatedUser, get_current_user
from ..constants import (
    CHILD_TEEN_DESK_ID,
    DESK_27_ID,
    HP_DESK_ID,
    IP_2_COURSE_IDS,
    IP_ALL_COURSE_IDS,
    IP_COMBINED_COURSE_IDS,
    IP_GENERAL_COURSE_IDS,
    IP_VACATION_COURSE_IDS,
    sql_string_list,
)
from ..db import (
    dataframe_to_response,
    get_backend_mode,
    get_live_schema_context,
    load_query_file,
    run_query,
    stream_query_csv,
)
from ..mysql_db import is_staging_mysql_configured, read_apex, read_courses
from ..nlp import execute_nlp_query, get_semantic_cache, validate_read_only_sql
from ..schemas import (
    ApexPerformanceRequest,
    ApexPerformanceResponse,
    ChartSuggestion,
    CsvExportRequest,
    DataFrameResponse,
    IpMonthlyMatrixCell,
    IpMonthlyMatrixMonth,
    IpMonthlyMatrixRequest,
    IpMonthlyMatrixResponse,
    IpMonthlyMatrixRow,
    NLPQueryRequest,
    NLPQueryResponse,
    SemanticCacheFlagRequest,
    SemanticCacheTestRequest,
    SemanticCacheUpdateRequest,
    TeacherDetailsResponse,
    TeacherInactiveRequest,
    TeacherInactiveResponse,
    TeacherSearchItem,
    TeacherSearchResponse,
    TeacherReportRequest,
    TeacherReportResponse,
)
from ..semantic_cache import bind_sql_template, compute_schema_hash

router = APIRouter(prefix="/api", tags=["analytics"])

_TEST_SAMPLE_PARAMS = {
    "limit": 10,
    "year": 2025,
    "date_from": "2025-01-01",
    "date_to": "2026-01-01",
    "teacher_code": "KR0098",
}

_META_CACHE: dict[tuple[str, bool, tuple[int, ...]], tuple[float, dict[str, Any]]] = {}
_OVERVIEW_CACHE: dict[tuple[str, tuple[int, ...]], tuple[float, dict[str, Any]]] = {}
_TEACHER_REPORT_CACHE: dict[tuple[Any, ...], tuple[float, TeacherReportResponse]] = {}
_APEX_REPORT_CACHE: dict[tuple[Any, ...], tuple[float, ApexPerformanceResponse]] = {}
_DESK_MATRIX_CACHE: dict[tuple[Any, ...], tuple[float, IpMonthlyMatrixResponse]] = {}
_COURSES_REPORT_CACHE: dict[tuple[Any, ...], tuple[float, DataFrameResponse]] = {}
_META_TTL_SECONDS = 6 * 60 * 60.0  # 6 hours
_OVERVIEW_TTL_SECONDS = 900.0
_REPORT_TTL_SECONDS = 900.0
_TTL_JITTER_RATIO = 0.20
_WARM_REFRESH_INTERVAL_SECONDS = 660.0  # ~11 min (before 12-18 min TTL expires)
_IN_FLIGHT_LOCK = threading.Lock()
_IN_FLIGHT_KEYS: set[tuple[str, Any]] = set()
_logger = logging.getLogger("roadster.cache")


def _cache_get(
    cache: dict[Any, tuple[float, Any]],
    key: Any,
    *,
    cache_name: str = "",
    refresh_fn: Any = None,
) -> Any | None:
    entry = cache.get(key)
    if not entry:
        return None
    fresh_until, value = entry
    if time.monotonic() >= fresh_until and refresh_fn is not None:
        tag = (cache_name, key)
        with _IN_FLIGHT_LOCK:
            if tag not in _IN_FLIGHT_KEYS:
                _IN_FLIGHT_KEYS.add(tag)

                def _bg_refresh() -> None:
                    try:
                        refresh_fn()
                    except Exception as exc:
                        _logger.warning("Background SWR refresh failed (%s): %s", cache_name, exc)
                    finally:
                        with _IN_FLIGHT_LOCK:
                            _IN_FLIGHT_KEYS.discard(tag)

                threading.Thread(target=_bg_refresh, daemon=True).start()
    return value


def _cache_set(cache: dict[Any, tuple[float, Any]], key: Any, value: Any, base_ttl: float) -> None:
    jittered_ttl = base_ttl * random.uniform(1.0 - _TTL_JITTER_RATIO, 1.0 + _TTL_JITTER_RATIO)
    cache[key] = (time.monotonic() + jittered_ttl, value)


def _desk_filter_sql(desk_ids: list[int]) -> tuple[str, dict[str, Any]]:
    placeholders = ", ".join(f":d_id_{idx}" for idx in range(len(desk_ids)))
    params = {f"d_id_{idx}": d for idx, d in enumerate(desk_ids)}
    return f"desk_id IN ({placeholders})", params


def _compute_meta(desk_ids: list[int], user_name: str = "system", *, force_refresh: bool = False) -> dict[str, Any]:
    staging_enabled = is_staging_mysql_configured()
    cache_key = (get_backend_mode(), staging_enabled, tuple(sorted(desk_ids)))
    if not force_refresh:
        cached = _cache_get(
            _META_CACHE,
            cache_key,
            cache_name="meta",
            refresh_fn=lambda: _compute_meta(desk_ids, user_name=user_name, force_refresh=True),
        )
        if cached is not None:
            return {
                **cached,
                "user": {"user_name": user_name, "desk_ids": desk_ids},
                "active_desk_ids": desk_ids,
            }

    events_meta_df = run_query(
        """
        SELECT DISTINCT
            desk_id,
            COALESCE(desk_name, 'Desk ' || desk_id::text) AS desk_name,
            event_district,
            event_status
        FROM v_llm_secure_event_summary
        """,
        desk_ids=desk_ids,
    )

    desks_map: dict[int, str] = {}
    district_set: set[str] = set()
    status_set: set[str] = set()

    for row in events_meta_df.to_dict(orient="records"):
        if row.get("desk_id") is not None:
            desks_map[int(row["desk_id"])] = str(row["desk_name"])
        if row.get("event_district"):
            district_set.add(str(row["event_district"]))
        if row.get("event_status"):
            status_set.add(str(row["event_status"]))

    desks = [{"desk_id": did, "desk_name": dname} for did, dname in sorted(desks_map.items())]

    # Master courses (scoped by desk_id) and apexes from MySQL Staging DB (or DuckDB fallback)
    courses = read_courses(desk_ids)
    apex_names = read_apex(desk_ids)

    # Course ids switched off (is_active = 0) in public.course_type_sub_group: shown as "Deleted" in the dropdown
    deleted_course_ids: list[str] = []
    try:
        deleted_df = run_query(
            "SELECT DISTINCT course_type_id FROM public.course_type_sub_group WHERE is_active = 0 ORDER BY 1",
            desk_ids=desk_ids,
        )
        deleted_course_ids = [str(v) for v in deleted_df["course_type_id"]]
    except Exception:  # table/column missing (e.g. local DuckDB): no deleted category
        _logger.warning("deleted course ids unavailable", exc_info=True)

    teachers_df = run_query(
        """
        SELECT
            teacher_code,
            teacher_name,
            "full_time/part_time" AS employment_type
        FROM view_teacher
        WHERE teacher_code IS NOT NULL
          AND COALESCE("active/inactive", 'Active') != 'Inactive'
        ORDER BY teacher_code
        LIMIT 100
        """,
        desk_ids=desk_ids,
    )

    payload = {
        "backend_mode": get_backend_mode(),
        "staging_mysql": staging_enabled,
        "read_only": True,
        "user": {"user_name": user_name, "desk_ids": desk_ids},
        "active_desk_ids": desk_ids,
        "desks": desks,
        "apex_names": apex_names,
        "districts": sorted(district_set),
        "courses": courses,
        "deleted_course_ids": deleted_course_ids,
        "statuses": sorted(status_set),
        "employment_types": ["FullTime", "PartTime"],
        "teachers": teachers_df.to_dict(orient="records"),
        "sample_participants": [],
        "schema": get_live_schema_context(),
    }
    _cache_set(_META_CACHE, cache_key, payload, _META_TTL_SECONDS)
    return payload


@router.get("/meta")
def get_metadata(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    return _compute_meta(user.desk_ids, user_name=user.user_name)


def _compute_desk_bucket_metrics(
    df: pd.DataFrame,
    *,
    course_col: str,
    secondary_agg: tuple[str, str],
    primary_col: str,
    primary_agg: str,
) -> dict[str, int]:
    """Compute IP General, IP Vacation, IP Combined, and HP bucket metrics from a DataFrame."""
    if df.empty:
        return {
            "ip_general_primary": 0,
            "ip_general_secondary": 0,
            "ip_vacation_primary": 0,
            "ip_vacation_secondary": 0,
            "ip_combined_primary": 0,
            "ip_combined_secondary": 0,
            "hp_primary": 0,
            "hp_secondary": 0,
        }

    cids = df[course_col].astype(str).str.strip().str.removesuffix(".0")
    desks = pd.to_numeric(df["desk_id"], errors="coerce")
    sec_col, sec_fn = secondary_agg

    def _agg(sub: pd.DataFrame) -> tuple[int, int]:
        if sub.empty:
            return 0, 0
        p_val = int(sub[primary_col].nunique()) if primary_agg == "nunique" else int(sub[primary_col].sum())
        s_val = int(sub[sec_col].nunique()) if sec_fn == "nunique" else int(sub[sec_col].sum())
        return p_val, s_val

    ip_gen_p, ip_gen_s = _agg(df[(desks == CHILD_TEEN_DESK_ID) & cids.isin(IP_GENERAL_COURSE_IDS)])
    ip_vac_p, ip_vac_s = _agg(df[(desks == CHILD_TEEN_DESK_ID) & cids.isin(IP_VACATION_COURSE_IDS)])
    ip_comb_p, ip_comb_s = _agg(df[(desks == CHILD_TEEN_DESK_ID) & cids.isin(IP_COMBINED_COURSE_IDS)])
    hp_p, hp_s = _agg(df[desks == HP_DESK_ID])

    return {
        "ip_general_primary": ip_gen_p,
        "ip_general_secondary": ip_gen_s,
        "ip_vacation_primary": ip_vac_p,
        "ip_vacation_secondary": ip_vac_s,
        "ip_combined_primary": ip_comb_p,
        "ip_combined_secondary": ip_comb_s,
        "hp_primary": hp_p,
        "hp_secondary": hp_s,
    }


def _compute_overview(desk_ids: list[int], *, force_refresh: bool = False) -> dict[str, Any]:
    cache_key = (get_backend_mode(), tuple(sorted(desk_ids)))
    if not force_refresh:
        cached = _cache_get(
            _OVERVIEW_CACHE,
            cache_key,
            cache_name="overview",
            refresh_fn=lambda: _compute_overview(desk_ids, force_refresh=True),
        )
        if cached is not None:
            return cached

    kpis_sql = (
        load_query_file("overview_kpis.sql")
        .replace("{{CHILD_TEEN_DESK_ID}}", str(CHILD_TEEN_DESK_ID))
        .replace("{{HP_DESK_ID}}", str(HP_DESK_ID))
        .replace("{{DESK_27_ID}}", str(DESK_27_ID))
        .replace("{{IP_GENERAL_COURSE_IDS}}", sql_string_list(IP_GENERAL_COURSE_IDS))
        .replace("{{IP_VACATION_COURSE_IDS}}", sql_string_list(IP_VACATION_COURSE_IDS))
        .replace("{{IP_COMBINED_COURSE_IDS}}", sql_string_list(IP_COMBINED_COURSE_IDS))
    )

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        f_kpis = pool.submit(contextvars.copy_context().run, run_query, kpis_sql, desk_ids=desk_ids)
        f_desk = pool.submit(contextvars.copy_context().run, run_query, load_query_file("overview_desk_breakdown.sql"), desk_ids=desk_ids)
        f_apex = pool.submit(contextvars.copy_context().run, run_query, load_query_file("overview_apex_distribution.sql"), desk_ids=desk_ids)

        kpis_df = f_kpis.result()
        desk_df = f_desk.result()
        apex_df = f_apex.result()

    kpis = dataframe_to_response(kpis_df).rows[0]
    payload = {
        "kpis": kpis,
        "desk_breakdown": dataframe_to_response(
            desk_df,
            suggested_chart=ChartSuggestion(
                chart_type="bar",
                x_key="desk_name",
                y_keys=["total_registrations", "events_count"],
                title="All Courses: Events & Registrations by Desk (Last 3M)",
            ),
        ).model_dump(),
        "apex_distribution": dataframe_to_response(
            apex_df,
            suggested_chart=ChartSuggestion(
                chart_type="pie",
                x_key="apex_name",
                y_keys=["total_registrations"],
                title="All Assigned Desks: Registrations by Apex (Last 3M)",
            ),
        ).model_dump(),
    }
    _cache_set(_OVERVIEW_CACHE, cache_key, payload, _OVERVIEW_TTL_SECONDS)
    return payload


@router.get("/overview")
def get_overview(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    return _compute_overview(user.desk_ids)


def _default_months_window(months: int) -> tuple[date, date]:
    today = date.today()
    month = today.month - months
    year = today.year
    while month <= 0:
        month += 12
        year -= 1
    day = min(today.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day), today


def _default_one_year_window() -> tuple[date, date]:
    return _default_months_window(12)


def warm_caches_for_desks(desk_sets: list[list[int]] | None = None, *, loop: bool = False) -> None:
    targets = desk_sets or [
        [CHILD_TEEN_DESK_ID, HP_DESK_ID],
        [CHILD_TEEN_DESK_ID],
        [HP_DESK_ID],
    ]
    while True:
        default_from, default_to = _default_months_window(3)
        for idx, d_ids in enumerate(targets):
            if idx > 0:
                time.sleep(random.uniform(0.3, 1.0))
            try:
                _logger.info("Pre-warming caches for desk_ids=%s", d_ids)
                meta_key = (get_backend_mode(), is_staging_mysql_configured(), tuple(sorted(d_ids)))
                meta_entry = _META_CACHE.get(meta_key)
                if not meta_entry or time.monotonic() >= (meta_entry[0] - _WARM_REFRESH_INTERVAL_SECONDS):
                    _compute_meta(d_ids, force_refresh=True)
                _compute_overview(d_ids, force_refresh=True)
                _compute_teacher_report(
                    TeacherReportRequest(date_from=default_from, date_to=default_to),
                    d_ids,
                    force_refresh=True,
                )
                _compute_courses_report(
                    desk_ids=d_ids,
                    date_from=default_from,
                    date_to=default_to,
                    force_refresh=True,
                )
                _logger.info("Pre-warmed all caches for desk_ids=%s", d_ids)
            except Exception as exc:
                _logger.warning("Cache pre-warm failed for desk_ids=%s: %s", d_ids, exc)
        if not loop:
            break
        sleep_s = _WARM_REFRESH_INTERVAL_SECONDS * random.uniform(0.85, 1.15)
        _logger.info("Next background cache refresh in %.0fs", sleep_s)
        time.sleep(sleep_s)


def _compute_teacher_report(
    req: TeacherReportRequest,
    desk_ids: list[int],
    *,
    force_refresh: bool = False,
) -> TeacherReportResponse:
    cleaned_codes = sorted({c.strip().upper() for c in req.teacher_codes if c.strip()})
    cleaned_cids = sorted({str(cid).strip() for cid in req.course_type_ids if str(cid).strip()})
    emp_key = (req.employment_type or "all").strip().lower()
    apex_key = (req.apex_name or "").strip().lower()
    state_key = (req.state or "").strip().lower()
    cache_key = (
        get_backend_mode(),
        tuple(sorted(desk_ids)),
        tuple(cleaned_codes),
        tuple(cleaned_cids),
        emp_key,
        req.desk_id,
        apex_key,
        state_key,
        req.date_from,
        req.date_to,
    )
    if not force_refresh:
        cached = _cache_get(
            _TEACHER_REPORT_CACHE,
            cache_key,
            cache_name="teacher_report",
            refresh_fn=lambda: _compute_teacher_report(req, desk_ids, force_refresh=True),
        )
        if cached is not None:
            return cached

    where_clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if cleaned_codes:
        placeholders: list[str] = []
        for idx, code in enumerate(cleaned_codes):
            key = f"tcode_{idx}"
            placeholders.append(f":{key}")
            params[key] = code
        where_clauses.append(f"UPPER(v.teacher_code) IN ({', '.join(placeholders)})")

    # Always filter by course_type_id (never name or label)
    if cleaned_cids:
        cid_placeholders: list[str] = []
        for idx, cid in enumerate(cleaned_cids):
            key = f"cid_{idx}"
            cid_placeholders.append(f":{key}")
            params[key] = cid
        where_clauses.append(f"v.course_type::text IN ({', '.join(cid_placeholders)})")

    if req.employment_type and req.employment_type.lower() != "all":
        where_clauses.append(
            "REPLACE(LOWER(COALESCE(v.employment_type, '')), ' ', '') = REPLACE(LOWER(:employment_type), ' ', '')"
        )
        params["employment_type"] = req.employment_type

    if req.desk_id is not None:
        where_clauses.append("v.desk_id = :desk_id")
        params["desk_id"] = req.desk_id

    if req.apex_name and req.apex_name.strip():
        apex_clean = req.apex_name.strip()
        where_clauses.append("LOWER(COALESCE(v.apex_name, '')) LIKE LOWER(:apex_name)")
        params["apex_name"] = f"%{apex_clean.removesuffix(' Apex').removesuffix(' apex').strip()}%"

    if req.state and req.state.strip():
        where_clauses.append("LOWER(COALESCE(v.event_state, '')) LIKE LOWER(:state)")
        params["state"] = f"%{req.state.strip()}%"

    if req.date_from:
        where_clauses.append("v.event_start_date >= :date_from")
        params["date_from"] = req.date_from

    if req.date_to:
        where_clauses.append("v.event_start_date < :date_to_exclusive")
        params["date_to_exclusive"] = req.date_to + timedelta(days=1)

    where_sql = " AND ".join(where_clauses)
    summary_sql = load_query_file("teacher_performance_summary.sql").replace("{{WHERE_CLAUSE}}", where_sql)
    events_sql = load_query_file("teacher_performance_events.sql").replace("{{WHERE_CLAUSE}}", where_sql)
    merged_sql = load_query_file("teacher_performance_merged.sql").replace("{{WHERE_CLAUSE}}", where_sql)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f_sum = pool.submit(contextvars.copy_context().run, run_query, summary_sql, params, desk_ids=desk_ids)
        f_evt = pool.submit(contextvars.copy_context().run, run_query, events_sql, params, desk_ids=desk_ids)
        summary_df = f_sum.result()
        events_df = f_evt.result()

    total_courses = int(events_df["program_id"].nunique()) if not events_df.empty else 0
    total_participants = int(events_df["participants_attended"].sum()) if not events_df.empty else 0
    teachers_matched = int(events_df["teacher_code"].nunique()) if not events_df.empty else 0
    avg_per_course = round(total_participants / total_courses, 1) if total_courses > 0 else 0.0

    buckets = _compute_desk_bucket_metrics(
        events_df,
        course_col="course_type_id",
        primary_col="teacher_code",
        primary_agg="nunique",
        secondary_agg=("program_id", "nunique"),
    )

    events_display_df = events_df.drop(columns=["desk_id"], errors="ignore")

    if not events_df.empty:
        teacher_summary_df = (
            events_df.groupby(["teacher_code", "teacher_name"], as_index=False, dropna=False)
            .agg(
                courses_taught=("program_id", "nunique"),
                total_participants=("participants_attended", "sum"),
            )
            .sort_values(by=["total_participants", "courses_taught"], ascending=[False, False])
            .reset_index(drop=True)
        )
        teacher_summary_df["avg_participants_per_course"] = (
            teacher_summary_df["total_participants"]
            / teacher_summary_df["courses_taught"].replace(0, pd.NA)
        ).round(1)
    else:
        teacher_summary_df = pd.DataFrame(
            columns=[
                "teacher_code",
                "teacher_name",
                "courses_taught",
                "total_participants",
                "avg_participants_per_course",
            ]
        )

    if not events_df.empty:
        merged_source = events_display_df.copy()
        merged_source["_teacher_label"] = (
            merged_source["teacher_code"].fillna("").astype(str).str.strip()
            + " ("
            + merged_source["teacher_name"].fillna("").astype(str).str.strip()
            + ")"
        )
        merged_events_df = (
            merged_source.groupby("program_id", as_index=False, dropna=False)
            .agg(
                course_event_name=("course_event_name", "first"),
                course_type_id=("course_type_id", "first"),
                course_type_name=("course_type_name", "first"),
                event_start_date=("event_start_date", "first"),
                event_city=("event_city", "first"),
                event_district=("event_district", "first"),
                event_state=("event_state", "first"),
                apex_name=("apex_name", "first"),
                desk_name=("desk_name", "first"),
                teacher_count=("teacher_code", "nunique"),
                teachers=("_teacher_label", lambda s: ", ".join(sorted({x for x in s if x and x != " ()"}))),
                participants_attended=("participants_attended", "sum"),
            )
            .sort_values(by="event_start_date", ascending=False)
            .reset_index(drop=True)
        )
    else:
        merged_events_df = pd.DataFrame(
            columns=[
                "program_id",
                "course_event_name",
                "course_type_id",
                "course_type_name",
                "event_start_date",
                "event_city",
                "event_district",
                "event_state",
                "apex_name",
                "desk_name",
                "teacher_count",
                "teachers",
                "participants_attended",
            ]
        )

    summary_resp = dataframe_to_response(
        summary_df,
        sql_query=summary_sql,
        sql_params=params,
        suggested_chart=ChartSuggestion(
            chart_type="bar",
            x_key="course_name",
            y_keys=["total_participants", "courses_taught"],
            title="Courses & Participants by Course Type",
        ),
    )
    teacher_summary_resp = dataframe_to_response(
        teacher_summary_df,
        suggested_chart=ChartSuggestion(
            chart_type="bar",
            x_key="teacher_name",
            y_keys=["total_participants", "courses_taught"],
            title="Courses & Participants by Teacher",
        ),
    )
    events_resp = dataframe_to_response(
        events_display_df,
        sql_query=events_sql,
        sql_params=params,
        suggested_chart=ChartSuggestion(
            chart_type="bar",
            x_key="course_event_name",
            y_keys=["participants_attended"],
            title="Participants by Individual Course Event",
        ),
    )
    merged_events_resp = dataframe_to_response(
        merged_events_df,
        sql_query=merged_sql,
        sql_params=params,
        suggested_chart=ChartSuggestion(
            chart_type="bar",
            x_key="course_event_name",
            y_keys=["participants_attended"],
            title="Participants by Program (Merged Teachers)",
        ),
    )
    resp = TeacherReportResponse(
        summary_by_course_type=summary_resp,
        summary_by_teacher=teacher_summary_resp,
        events=events_resp,
        merged_events=merged_events_resp,
        summary={
            "teachers_matched": teachers_matched,
            "total_courses_taught": total_courses,
            "total_participants_attended": total_participants,
            "avg_per_course": avg_per_course,
            "ip_general_teachers": buckets["ip_general_primary"],
            "ip_general_courses": buckets["ip_general_secondary"],
            "ip_vacation_teachers": buckets["ip_vacation_primary"],
            "ip_vacation_courses": buckets["ip_vacation_secondary"],
            "ip_combined_teachers": buckets["ip_combined_primary"],
            "ip_combined_courses": buckets["ip_combined_secondary"],
            "hp_teachers": buckets["hp_primary"],
            "hp_courses": buckets["hp_secondary"],
        },
    )
    _cache_set(_TEACHER_REPORT_CACHE, cache_key, resp, _REPORT_TTL_SECONDS)
    return resp


@router.post("/reports/teachers", response_model=TeacherReportResponse)
def get_teacher_performance(
    req: TeacherReportRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> TeacherReportResponse:
    return _compute_teacher_report(req, user.desk_ids)


@router.post("/reports/apex", response_model=ApexPerformanceResponse)
def get_apex_performance(
    req: ApexPerformanceRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ApexPerformanceResponse:
    desk_ids = user.desk_ids
    cleaned_cids = sorted({str(cid).strip() for cid in req.course_type_ids if str(cid).strip()})
    apex_key = (req.apex_name or "").strip().lower()
    cache_key = (
        get_backend_mode(),
        tuple(sorted(desk_ids)),
        apex_key,
        tuple(cleaned_cids),
        req.date_from,
        req.date_to,
    )
    cached = _cache_get(_APEX_REPORT_CACHE, cache_key)
    if cached is not None:
        return cached

    elig_desk_sql, elig_desk_params = _desk_filter_sql(desk_ids)
    elig_where_clauses: list[str] = [f"e.{elig_desk_sql}"]
    taught_where_clauses: list[str] = ["1=1"]
    params: dict[str, Any] = dict(elig_desk_params)

    if req.apex_name and req.apex_name.strip():
        apex_clean = req.apex_name.strip()
        elig_where_clauses.append("LOWER(COALESCE(e.teacher_apex, '')) LIKE LOWER(:apex_name)")
        params["apex_name"] = f"%{apex_clean.removesuffix(' Apex').removesuffix(' apex').strip()}%"

    if cleaned_cids:
        cid_placeholders: list[str] = []
        for idx, cid in enumerate(cleaned_cids):
            key = f"cid_{idx}"
            cid_placeholders.append(f":{key}")
            params[key] = cid
        cid_in = ", ".join(cid_placeholders)
        elig_where_clauses.append(f"e.course_type_id IN ({cid_in})")
        taught_where_clauses.append(f"v.course_type::text IN ({cid_in})")

    if req.date_from:
        taught_where_clauses.append("v.event_start_date >= :date_from")
        params["date_from"] = req.date_from

    if req.date_to:
        taught_where_clauses.append("v.event_start_date < :date_to_exclusive")
        params["date_to_exclusive"] = req.date_to + timedelta(days=1)

    sql = (
        load_query_file("apex_performance.sql")
        .replace("{{ELIGIBILITY_WHERE_CLAUSE}}", " AND ".join(elig_where_clauses))
        .replace("{{TAUGHT_WHERE_CLAUSE}}", " AND ".join(taught_where_clauses))
    )
    df = run_query(sql, params, desk_ids=desk_ids)

    teachers_matched = int(df["teacher_code"].nunique()) if not df.empty else 0
    zero_course_teachers = int(df.loc[df["courses_taught"] == 0, "teacher_code"].nunique()) if not df.empty else 0
    non_zero_course_teachers = int(df.loc[df["courses_taught"] > 0, "teacher_code"].nunique()) if not df.empty else 0
    total_courses = int(df["courses_taught"].sum()) if not df.empty else 0
    total_participants = int(df["total_participants"].sum()) if not df.empty else 0
    avg_per_course = round(total_participants / total_courses, 1) if total_courses > 0 else 0.0

    teachers_resp = dataframe_to_response(
        df,
        sql_query=sql,
        sql_params=params,
        suggested_chart=ChartSuggestion(
            chart_type="bar",
            x_key="teacher_name",
            y_keys=["total_participants", "courses_taught"],
            title="Courses & Participants by Base-Apex Teacher",
        ),
    )
    resp = ApexPerformanceResponse(
        teachers=teachers_resp,
        summary={
            "teachers_matched": teachers_matched,
            "zero_course_teachers": zero_course_teachers,
            "non_zero_course_teachers": non_zero_course_teachers,
            "total_courses_taught": total_courses,
            "total_participants_attended": total_participants,
            "avg_per_course": avg_per_course,
        },
    )
    _cache_set(_APEX_REPORT_CACHE, cache_key, resp, _REPORT_TTL_SECONDS)
    return resp


_APEX_ZONE_ORDER: list[tuple[str, str]] = [
    ("north apex", "north"),
    ("punjab", "north"),
    ("uttar pradesh east", "north"),
    ("himachal pradesh", "north"),
    ("uttar pradesh west", "north"),
    ("haryana", "north"),
    ("jammu kashmir ladakh", "north"),
    ("uttarakhand", "north"),
    ("madhya pradesh", "east"),
    ("west bengal", "east"),
    ("bihar", "east"),
    ("odisha", "east"),
    ("chhattisgarh", "east"),
    ("jharkhand", "east"),
    ("tripura", "east"),
    ("north east apex", "east"),
    ("maharashtra", "west"),
    ("gujarat", "west"),
    ("rajasthan", "west"),
    ("goa", "west"),
    ("karnataka", "south"),
    ("telangana", "south"),
    ("andhra pradesh", "south"),
    ("tamil nadu", "south"),
    ("kerala", "south"),
]
_APEX_ZONE_RANK = {name: (idx, zone) for idx, (name, zone) in enumerate(_APEX_ZONE_ORDER)}


def _parse_ym(ym: str) -> tuple[int, int]:
    parts = ym.split("-")
    yr, mo = int(parts[0]), int(parts[1])
    if not (1 <= mo <= 12):
        raise ValueError(f"Invalid month: {ym}")
    return yr, mo


def _build_month_list(y1: int, m1: int, y2: int, m2: int) -> list[IpMonthlyMatrixMonth]:
    months: list[IpMonthlyMatrixMonth] = []
    cur_y, cur_m = y1, m1
    while (cur_y, cur_m) <= (y2, m2):
        dt = date(cur_y, cur_m, 1)
        months.append(IpMonthlyMatrixMonth(key=f"{cur_y:04d}-{cur_m:02d}", label=dt.strftime("%b %y")))
        if len(months) > 12:
            raise HTTPException(status_code=400, detail="Month range cannot exceed 12 months.")
        cur_y, cur_m = (cur_y + 1, 1) if cur_m == 12 else (cur_y, cur_m + 1)
    return months


def _resolve_ip_matrix_window(req: IpMonthlyMatrixRequest) -> tuple[list[IpMonthlyMatrixMonth], date, date]:
    if req.date_from is not None and req.date_to is not None:
        if req.date_from > req.date_to:
            raise HTTPException(status_code=400, detail="date_from must be on or before date_to.")
        start_date = req.date_from
        end_exclusive = req.date_to + timedelta(days=1)
        months = _build_month_list(req.date_from.year, req.date_from.month, req.date_to.year, req.date_to.month)
        return months, start_date, end_exclusive
    if req.month_from and req.month_to:
        y1, m1 = _parse_ym(req.month_from)
        y2, m2 = _parse_ym(req.month_to)
        start_date = date(y1, m1, 1)
        end_exclusive = date(y2 + 1, 1, 1) if m2 == 12 else date(y2, m2 + 1, 1)
        if start_date >= end_exclusive:
            raise HTTPException(status_code=400, detail="month_from must be on or before month_to.")
        return _build_month_list(y1, m1, y2, m2), start_date, end_exclusive
    raise HTTPException(status_code=400, detail="Provide both date_from and date_to (or month_from and month_to).")


@router.post("/reports/desk/ip-monthly-matrix", response_model=IpMonthlyMatrixResponse)
def get_ip_monthly_apex_matrix(
    req: IpMonthlyMatrixRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> IpMonthlyMatrixResponse:
    if user.role != "admin" and CHILD_TEEN_DESK_ID not in user.desk_ids:
        raise HTTPException(status_code=403, detail="This report is restricted to Child & Teen desk.")

    try:
        months, date_from, date_to_exclusive = _resolve_ip_matrix_window(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    desk_ids = user.desk_ids
    cache_key = (get_backend_mode(), tuple(sorted(desk_ids)), date_from, date_to_exclusive)
    cached = _cache_get(_DESK_MATRIX_CACHE, cache_key)
    if cached is not None:
        return cached

    sql = (
        load_query_file("ip_monthly_apex_matrix.sql")
        .replace("{{GENERAL_IDS}}", sql_string_list(IP_GENERAL_COURSE_IDS))
        .replace("{{VACATION_IDS}}", sql_string_list(IP_VACATION_COURSE_IDS))
        .replace("{{IP2_IDS}}", sql_string_list(IP_2_COURSE_IDS))
        .replace("{{ALL_IDS}}", sql_string_list(IP_ALL_COURSE_IDS))
    )
    params = {"date_from": date_from, "date_to_exclusive": date_to_exclusive}
    df = run_query(sql, params, desk_ids=desk_ids)

    by_apex: dict[str, dict[str, IpMonthlyMatrixCell]] = {}
    if not df.empty:
        for rec in df.to_dict(orient="records"):
            apex = str(rec["apex_name"])
            m_key = f"{int(rec['yr']):04d}-{int(rec['mo']):02d}"
            cat = str(rec["category"])
            courses = int(rec["courses_count"] or 0)
            pax = int(rec["pax_count"] or 0)
            apex_map = by_apex.setdefault(apex, {m.key: IpMonthlyMatrixCell() for m in months})
            if m_key not in apex_map:
                continue
            cell = apex_map[m_key]
            if cat == "general":
                cell.general_courses += courses
                cell.general_pax += pax
            elif cat == "vacation":
                cell.vacation_courses += courses
                cell.vacation_pax += pax
            elif cat == "ip2":
                cell.ip2_courses += courses
                cell.ip2_pax += pax
            # Combined IP sums only General + Vacation; IP2 (925) remains separate.
            cell.combined_courses = cell.general_courses + cell.vacation_courses
            cell.combined_pax = cell.general_pax + cell.vacation_pax

    def _sort_key(apex: str) -> tuple[int, str]:
        rank_info = _APEX_ZONE_RANK.get(apex.strip().lower())
        return (rank_info[0], apex.lower()) if rank_info else (len(_APEX_ZONE_ORDER), apex.lower())

    rows: list[IpMonthlyMatrixRow] = []
    grand_by_month = {m.key: IpMonthlyMatrixCell() for m in months}
    grand_courses = 0
    grand_pax = 0
    grand_ip2_courses = 0
    grand_ip2_pax = 0

    for apex in sorted(by_apex.keys(), key=_sort_key):
        apex_map = by_apex[apex]
        rank_info = _APEX_ZONE_RANK.get(apex.strip().lower())
        zone = rank_info[1] if rank_info else "other"
        row_courses = 0
        row_pax = 0
        row_ip2_courses = 0
        row_ip2_pax = 0
        for m in months:
            c = apex_map[m.key]
            row_courses += c.combined_courses
            row_pax += c.combined_pax
            row_ip2_courses += c.ip2_courses
            row_ip2_pax += c.ip2_pax
            g = grand_by_month[m.key]
            g.general_courses += c.general_courses
            g.general_pax += c.general_pax
            g.vacation_courses += c.vacation_courses
            g.vacation_pax += c.vacation_pax
            g.combined_courses += c.combined_courses
            g.combined_pax += c.combined_pax
            g.ip2_courses += c.ip2_courses
            g.ip2_pax += c.ip2_pax
        grand_courses += row_courses
        grand_pax += row_pax
        grand_ip2_courses += row_ip2_courses
        grand_ip2_pax += row_ip2_pax
        rows.append(
            IpMonthlyMatrixRow(
                apex_name=apex,
                zone=zone,
                by_month=apex_map,
                total_courses=row_courses,
                total_pax=row_pax,
                total_ip2_courses=row_ip2_courses,
                total_ip2_pax=row_ip2_pax,
            )
        )

    grand_total = IpMonthlyMatrixRow(
        apex_name="Grand Total",
        zone="total",
        by_month=grand_by_month,
        total_courses=grand_courses,
        total_pax=grand_pax,
        total_ip2_courses=grand_ip2_courses,
        total_ip2_pax=grand_ip2_pax,
    )
    resp = IpMonthlyMatrixResponse(
        months=months,
        rows=rows,
        grand_total=grand_total,
        sql_query=sql,
    )
    _cache_set(_DESK_MATRIX_CACHE, cache_key, resp, _REPORT_TTL_SECONDS)
    return resp


@router.get("/reports/teachers/search", response_model=TeacherSearchResponse)
def search_teachers(
    q: str = Query(..., min_length=1, max_length=100),
    limit: int = Query(default=20, ge=1, le=50),
    user: AuthenticatedUser = Depends(get_current_user),
) -> TeacherSearchResponse:
    term = q.strip()
    if not term:
        return TeacherSearchResponse(items=[])
    sql = load_query_file("teacher_search.sql")
    params = {
        "exact_q": term,
        "prefix_q": f"{term}%",
        "contains_q": f"%{term}%",
        "limit": limit,
    }
    df = run_query(sql, params, desk_ids=user.desk_ids)
    items = [
        TeacherSearchItem(
            teacher_code=str(r["teacher_code"]),
            teacher_name=str(r.get("teacher_name") or ""),
            teacher_apex=r.get("teacher_apex"),
            teacher_state=r.get("teacher_state"),
            employment_type=r.get("employment_type"),
            teacher_status=r.get("teacher_status"),
        )
        for r in df.to_dict(orient="records")
    ]
    return TeacherSearchResponse(items=items)


@router.get("/reports/teachers/{teacher_code}/details", response_model=TeacherDetailsResponse)
def get_teacher_details(
    teacher_code: str,
    user: AuthenticatedUser = Depends(get_current_user),
) -> TeacherDetailsResponse:
    code = teacher_code.strip()
    if not code:
        raise HTTPException(status_code=400, detail="Teacher code is required.")

    details_sql = load_query_file("teacher_details.sql")
    ttc_sql = load_query_file("teacher_ttc_journey.sql")
    params = {"teacher_code": code}

    details_df = run_query(details_sql, params, desk_ids=user.desk_ids)
    if details_df.empty:
        raise HTTPException(status_code=404, detail=f"Teacher '{code}' not found.")

    ttc_df = run_query(ttc_sql, params, desk_ids=user.desk_ids)
    return TeacherDetailsResponse(
        personal_details=dataframe_to_response(details_df, sql_query=details_sql, sql_params=params),
        ttc_journey=dataframe_to_response(ttc_df, sql_query=ttc_sql, sql_params=params),
    )


@router.post("/reports/teachers/inactive", response_model=TeacherInactiveResponse)
def get_inactive_teachers_report(
    req: TeacherInactiveRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> TeacherInactiveResponse:
    _require_power_user(user)
    desk_ids = user.desk_ids
    cleaned_cids = sorted({str(cid).strip() for cid in req.course_type_ids if str(cid).strip()})
    if not cleaned_cids:
        raise HTTPException(status_code=400, detail="Please select at least one course.")

    default_from, default_to = _default_months_window(3)
    date_from = req.date_from or default_from
    date_to = req.date_to or default_to

    where_clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {"date_from": date_from, "date_to": date_to + timedelta(days=1)}

    cid_placeholders: list[str] = []
    for idx, cid in enumerate(cleaned_cids):
        key = f"cid_{idx}"
        cid_placeholders.append(f":{key}")
        params[key] = cid
    where_clauses.append(f"e.course_type_id IN ({', '.join(cid_placeholders)})")

    if req.employment_type and req.employment_type.lower() != "all":
        where_clauses.append(
            "REPLACE(LOWER(COALESCE(e.employment_type, '')), ' ', '') = REPLACE(LOWER(:employment_type), ' ', '')"
        )
        params["employment_type"] = req.employment_type

    if req.teacher_status and req.teacher_status.lower() != "all":
        where_clauses.append("LOWER(TRIM(COALESCE(e.teacher_status, 'Active'))) = LOWER(:teacher_status)")
        params["teacher_status"] = req.teacher_status

    mv_desk_ids = (
        [req.desk_id]
        if (req.desk_id is not None and req.desk_id in desk_ids)
        else ([-1] if req.desk_id is not None else desk_ids)
    )
    mv_desk_sql, mv_desk_params = _desk_filter_sql(mv_desk_ids)
    params.update(mv_desk_params)
    where_clauses.append(f"e.{mv_desk_sql}")

    if req.apex_name and req.apex_name.strip():
        apex_clean = req.apex_name.strip()
        where_clauses.append("LOWER(COALESCE(e.teacher_apex, '')) LIKE LOWER(:apex_name)")
        params["apex_name"] = f"%{apex_clean.removesuffix(' Apex').removesuffix(' apex').strip()}%"

    if req.district and req.district.strip():
        where_clauses.append("LOWER(TRIM(COALESCE(e.teacher_district, ''))) = LOWER(:district)")
        params["district"] = req.district.strip()

    if req.state and req.state.strip():
        where_clauses.append("LOWER(COALESCE(e.teacher_state, '')) LIKE LOWER(:state)")
        params["state"] = f"%{req.state.strip()}%"

    if req.city and req.city.strip():
        where_clauses.append("LOWER(COALESCE(e.teacher_city, '')) LIKE LOWER(:city)")
        params["city"] = f"%{req.city.strip()}%"

    where_sql = " AND ".join(where_clauses)
    selected_cids_sql = ", ".join(cid_placeholders)
    mv_desk_filter_sql = f"m.{mv_desk_sql}"

    summary_sql = (
        load_query_file("teacher_inactive_summary.sql")
        .replace("{{WHERE_CLAUSE}}", where_sql)
        .replace("{{SELECTED_COURSE_IDS}}", selected_cids_sql)
        .replace("{{MV_DESK_FILTER}}", mv_desk_filter_sql)
    )
    list_sql = (
        load_query_file("teacher_inactive_list.sql")
        .replace("{{WHERE_CLAUSE}}", where_sql)
        .replace("{{SELECTED_COURSE_IDS}}", selected_cids_sql)
        .replace("{{MV_DESK_FILTER}}", mv_desk_filter_sql)
    )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f_sum = pool.submit(contextvars.copy_context().run, run_query, summary_sql, params, desk_ids=desk_ids)
        f_list = pool.submit(contextvars.copy_context().run, run_query, list_sql, params, desk_ids=desk_ids)
        summary_df = f_sum.result()
        list_df = f_list.result()

    summary_resp = dataframe_to_response(
        summary_df,
        sql_query=summary_sql,
        sql_params=params,
        suggested_chart=ChartSuggestion(
            chart_type="bar",
            x_key="course_name",
            y_keys=["not_taught_count", "taught_count"],
            title="Eligible Teachers: Not Taught vs Taught by Course Type",
        ),
    )
    teachers_resp = dataframe_to_response(list_df, sql_query=list_sql, sql_params=params)
    return TeacherInactiveResponse(
        summary_by_course_type=summary_resp,
        teachers=teachers_resp,
        summary={"courses_selected": len(cleaned_cids)},
    )


def _compute_courses_report(
    *,
    desk_ids: list[int],
    apex_name: str | None = None,
    district: str | None = None,
    desk_id: int | None = None,
    course_type_ids: list[str] | None = None,
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    search: str | None = None,
    program_id: str | None = None,
    force_refresh: bool = False,
) -> DataFrameResponse:
    cleaned_cids = sorted({str(cid).strip() for cid in (course_type_ids or []) if str(cid).strip()})
    pid_clean = (program_id or "").strip()
    cache_key = (
        get_backend_mode(),
        tuple(sorted(desk_ids)),
        apex_name or "",
        district or "",
        desk_id,
        tuple(cleaned_cids),
        (status or "").lower(),
        date_from,
        date_to,
        (search or "").strip().lower(),
        pid_clean.lower(),
    )
    if not force_refresh:
        cached = _cache_get(
            _COURSES_REPORT_CACHE,
            cache_key,
            cache_name="courses_report",
            refresh_fn=lambda: _compute_courses_report(
                desk_ids=desk_ids,
                apex_name=apex_name,
                district=district,
                desk_id=desk_id,
                course_type_ids=course_type_ids,
                status=status,
                date_from=date_from,
                date_to=date_to,
                search=search,
                program_id=program_id,
                force_refresh=True,
            ),
        )
        if cached is not None:
            return cached

    where_clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if pid_clean:
        where_clauses.append("LOWER(program_id) = LOWER(:program_id)")
        params["program_id"] = pid_clean
    else:
        if apex_name:
            where_clauses.append("apex_name = :apex_name")
            params["apex_name"] = apex_name
        if district:
            where_clauses.append("event_district = :district")
            params["district"] = district
        if desk_id is not None:
            where_clauses.append("desk_id = :desk_id")
            params["desk_id"] = desk_id

        # Always filter by course_type_id (never name or label)
        if cleaned_cids:
            cid_placeholders: list[str] = []
            for idx, cid in enumerate(cleaned_cids):
                key = f"cid_{idx}"
                cid_placeholders.append(f":{key}")
                params[key] = cid
            where_clauses.append(f"course_type_id::text IN ({', '.join(cid_placeholders)})")

        if status and status.upper() == "ALL":
            pass
        elif status:
            where_clauses.append("LOWER(event_status) = LOWER(:status)")
            params["status"] = status
        else:
            where_clauses.append("COALESCE(event_status, 'Not Cancelled') != 'Cancelled'")

        if date_from:
            where_clauses.append("event_start_date >= :date_from")
            params["date_from"] = date_from
        if date_to:
            where_clauses.append("event_start_date < :date_to_exclusive")
            params["date_to_exclusive"] = date_to + timedelta(days=1)
        if search and search.strip():
            where_clauses.append("LOWER(course_event_name) LIKE :search")
            params["search"] = f"%{search.strip().lower()}%"

    template = load_query_file("events_explorer.sql")
    sql = template.replace("{{WHERE_CLAUSE}}", " AND ".join(where_clauses))
    df = run_query(sql, params, desk_ids=desk_ids)

    active_df = df[df["event_status"].fillna("Not Cancelled") != "Cancelled"] if not df.empty else df
    buckets = _compute_desk_bucket_metrics(
        active_df,
        course_col="course_type_id",
        primary_col="global_event_id",
        primary_agg="nunique",
        secondary_agg=("total_registered_participants", "sum"),
    )

    display_df = df.drop(columns=["course_type_id"], errors="ignore")

    summary = {
        "total_events": int(len(df)),
        "total_registrations": int(df["total_registered_participants"].sum()) if not df.empty else 0,
        "new_participants": int(df["new_participants_count"].sum()) if not df.empty else 0,
        "repeat_participants": int(df["repeat_participants_count"].sum()) if not df.empty else 0,
        "ip_general_courses": buckets["ip_general_primary"],
        "ip_general_participants": buckets["ip_general_secondary"],
        "ip_vacation_courses": buckets["ip_vacation_primary"],
        "ip_vacation_participants": buckets["ip_vacation_secondary"],
        "ip_combined_courses": buckets["ip_combined_primary"],
        "ip_combined_participants": buckets["ip_combined_secondary"],
        "hp_courses": buckets["hp_primary"],
        "hp_participants": buckets["hp_secondary"],
    }
    resp = dataframe_to_response(
        display_df,
        sql_query=sql,
        sql_params=params,
        suggested_chart=ChartSuggestion(
            chart_type="bar",
            x_key="event_district",
            y_keys=["new_participants_count", "repeat_participants_count"],
            title="New vs Repeat Participants by District",
        ),
        summary=summary,
    )
    _cache_set(_COURSES_REPORT_CACHE, cache_key, resp, _REPORT_TTL_SECONDS)
    return resp


@router.get("/reports/courses", response_model=DataFrameResponse)
def get_courses_report(
    apex_name: str | None = Query(default=None),
    district: str | None = Query(default=None),
    desk_id: int | None = Query(default=None),
    course_type_ids: list[str] = Query(default=[]),
    status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    search: str | None = Query(default=None),
    program_id: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> DataFrameResponse:
    return _compute_courses_report(
        desk_ids=user.desk_ids,
        apex_name=apex_name,
        district=district,
        desk_id=desk_id,
        course_type_ids=course_type_ids,
        status=status,
        date_from=date_from,
        date_to=date_to,
        search=search,
        program_id=program_id,
    )


@router.get("/reports/participants/search")
def search_participants(
    q: str = Query(default=""),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    desk_ids = user.desk_ids
    raw = q.strip()
    if len(raw) < 2:
        return {"participants": []}

    params: dict[str, Any] = {}

    # Avoid multi-column OR + LOWER() which prevents index usage in Postgres 10
    if "@" in raw or ("." in raw and " " not in raw):
        match_clause = "participant_email ILIKE :term"
        params["term"] = f"%{raw}%"
    elif re.fullmatch(r"[\d\s+\-]+", raw):
        digits = re.sub(r"\D", "", raw)
        if len(digits) != 10:
            raise HTTPException(
                status_code=400,
                detail="Please enter a 10-digit phone number (without +91 country code).",
            )
        match_clause = (
            "participant_phone IN (:phone_plain, :phone_plus91, :phone_91, :phone_plus91_space, :phone_plus91_dash)"
        )
        params["phone_plain"] = digits
        params["phone_plus91"] = f"+91{digits}"
        params["phone_91"] = f"91{digits}"
        params["phone_plus91_space"] = f"+91 {digits}"
        params["phone_plus91_dash"] = f"+91-{digits}"
    else:
        match_clause = "participant_name ILIKE :term"
        params["term"] = f"%{raw}%"

    template = load_query_file("participants_search.sql")
    sql = template.replace("{{WHERE_CLAUSE}}", match_clause)
    df = run_query(sql, params, desk_ids=desk_ids)
    return {"participants": dataframe_to_response(df).rows}


@router.get("/reports/participants/{participant_id}/journey")
def get_participant_journey(
    participant_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    desk_ids = user.desk_ids
    desk_sql, desk_params = _desk_filter_sql(desk_ids)
    ident = participant_id.strip()

    # Single query: avoid separate profile scan and avoid OR across columns
    if "@" in ident:
        ident_filter = "participant_email ILIKE :ident"
    else:
        ident_filter = "global_contact_id = :ident"

    template = load_query_file("participant_journey.sql")
    sql = (
        template.replace("{{IDENT_FILTER}}", ident_filter)
        .replace("{{DESK_FILTER}}", f"AND {desk_sql}")
    )
    params = {**desk_params, "ident": ident}
    df = run_query(sql, params, desk_ids=desk_ids)

    if df.empty:
        raise HTTPException(status_code=404, detail="Participant not found.")

    first_row = dataframe_to_response(df.head(1)).rows[0]
    profile = {
        "global_contact_id": first_row.get("global_contact_id"),
        "participant_name": first_row.get("participant_name"),
        "participant_email": first_row.get("participant_email"),
        "participant_age": first_row.get("participant_age"),
        "participant_gender": first_row.get("participant_gender"),
        "participant_district": first_row.get("participant_district"),
        "participant_state": first_row.get("participant_state"),
        "participant_occupation": first_row.get("participant_occupation"),
    }

    paid_count = int((df["transaction_status"] == "Paid").sum()) if not df.empty else 0
    attended_count = int((df["participant_status"].str.lower() == "attended").sum()) if not df.empty else 0

    journey_df_resp = dataframe_to_response(
        df,
        sql_query=sql,
        sql_params=params,
        suggested_chart=ChartSuggestion(
            chart_type="bar",
            x_key="course_event_start_date",
            y_keys=["desk_id"],
            title=f"Course Timeline — {profile['participant_name']}",
        ),
        summary={
            "total_courses": int(len(df)),
            "attended_courses": attended_count,
            "paid_transactions": paid_count,
        },
    )
    return {
        "profile": profile,
        "journey": journey_df_resp.model_dump(),
    }


@router.post("/nlp/query", response_model=NLPQueryResponse)
async def run_nlp_query(
    req: NLPQueryRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> NLPQueryResponse:
    desk_ids = user.desk_ids
    try:
        return await execute_nlp_query(
            req.question,
            desk_ids=desk_ids,
            llm_endpoint=req.llm_endpoint,
            llm_api_key=req.llm_api_key,
            llm_model=req.llm_model,
            tenant_id=req.tenant_id,
            force_refresh=req.force_refresh,
            user_name=user.user_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"NLP query execution failed: {exc}") from exc


def _require_admin(user: AuthenticatedUser) -> None:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required.")


def _require_power_user(user: AuthenticatedUser) -> None:
    if user.role not in ("admin", "power_user"):
        raise HTTPException(status_code=403, detail="Power user or admin privileges required.")


@router.post("/nlp/cache/{cache_id}/flag")
def flag_semantic_cache_entry(
    cache_id: int,
    req: SemanticCacheFlagRequest | None = Body(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    note = req.note.strip() if req and req.note else None
    ok = get_semantic_cache().set_status(
        cache_id,
        "flagged",
        review_note=note,
        flagged_by=user.user_name,
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Cached query entry not found.")
    return {"status": "flagged", "cache_id": cache_id, "review_note": note}


@router.get("/nlp/cache")
def list_semantic_cache(
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    schema_hash = compute_schema_hash(get_live_schema_context())
    entries = get_semantic_cache().list_entries(status=status, search=search)
    return {"current_schema_hash": schema_hash, "entries": entries}


@router.put("/nlp/cache/{cache_id}")
def update_semantic_cache_entry(
    cache_id: int,
    req: SemanticCacheUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    if req.sql_template is not None:
        try:
            test_sql = bind_sql_template(req.sql_template, _TEST_SAMPLE_PARAMS)
            validate_read_only_sql(test_sql)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    schema_hash = compute_schema_hash(get_live_schema_context()) if req.status == "active" else None
    updated = get_semantic_cache().update_entry(
        cache_id,
        normalized_intent=req.normalized_intent,
        sql_template=req.sql_template,
        answer_template=req.answer_template,
        status=req.status,
        schema_hash=schema_hash,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Cached query entry not found.")
    return {"entry": updated}


@router.post("/nlp/cache/test")
def test_semantic_cache_sql(
    req: SemanticCacheTestRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DataFrameResponse:
    _require_admin(user)
    try:
        rendered = bind_sql_template(req.sql_template, _TEST_SAMPLE_PARAMS)
        safe_sql = validate_read_only_sql(rendered)
        df = run_query(safe_sql, desk_ids=user.desk_ids)
        return dataframe_to_response(df, sql_query=safe_sql)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Test query failed: {exc}") from exc


@router.delete("/nlp/cache/{cache_id}")
def delete_semantic_cache_entry(
    cache_id: int,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    _require_admin(user)
    ok = get_semantic_cache().delete_entry(cache_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Cached query entry not found.")
    return {"deleted": True, "cache_id": cache_id}


@router.post("/export/csv")
def export_csv(
    req: CsvExportRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> StreamingResponse:
    try:
        safe_sql = validate_read_only_sql(req.sql_query)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return StreamingResponse(
        stream_query_csv(safe_sql, params=req.sql_params, desk_ids=user.desk_ids),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="dataframe-export.csv"'},
    )
