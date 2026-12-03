from __future__ import annotations

import time
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from ..auth import AuthenticatedUser, get_current_user
from ..db import (
    dataframe_to_response,
    get_backend_mode,
    get_live_schema_context,
    load_query_file,
    run_query,
    stream_query_csv,
)
from ..nlp import execute_nlp_query, validate_read_only_sql
from ..schemas import (
    ChartSuggestion,
    CsvExportRequest,
    DataFrameResponse,
    NLPQueryRequest,
    NLPQueryResponse,
    TeacherReportRequest,
)

router = APIRouter(prefix="/api", tags=["analytics"])

_META_CACHE: dict[tuple[str, tuple[int, ...]], tuple[float, dict[str, Any]]] = {}
_META_TTL_SECONDS = 600.0


def _desk_filter_sql(desk_ids: list[int]) -> tuple[str, dict[str, Any]]:
    placeholders = ", ".join(f":d_id_{idx}" for idx in range(len(desk_ids)))
    params = {f"d_id_{idx}": d for idx, d in enumerate(desk_ids)}
    return f"desk_id IN ({placeholders})", params


@router.get("/meta")
def get_metadata(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    desk_ids = user.desk_ids
    cache_key = (get_backend_mode(), tuple(sorted(desk_ids)))
    now = time.monotonic()
    cached = _META_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _META_TTL_SECONDS:
        return {
            **cached[1],
            "user": {"user_name": user.user_name, "desk_ids": desk_ids},
            "active_desk_ids": desk_ids,
        }

    events_meta_df = run_query(
        """
        SELECT DISTINCT
            desk_id,
            COALESCE(desk_name, 'Desk ' || desk_id::text) AS desk_name,
            apex_name,
            event_district,
            COALESCE(course_name, course_label, course_type_code) AS course_type,
            event_status
        FROM v_llm_secure_event_summary
        """,
        desk_ids=desk_ids,
    )

    desks_map: dict[int, str] = {}
    apex_set: set[str] = set()
    district_set: set[str] = set()
    type_set: set[str] = set()
    status_set: set[str] = set()

    for row in events_meta_df.to_dict(orient="records"):
        if row.get("desk_id") is not None:
            desks_map[int(row["desk_id"])] = str(row["desk_name"])
        if row.get("apex_name"):
            apex_set.add(str(row["apex_name"]))
        if row.get("event_district"):
            district_set.add(str(row["event_district"]))
        if row.get("course_type"):
            type_set.add(str(row["course_type"]))
        if row.get("event_status"):
            status_set.add(str(row["event_status"]))

    desks = [{"desk_id": did, "desk_name": dname} for did, dname in sorted(desks_map.items())]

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
        "read_only": True,
        "user": {"user_name": user.user_name, "desk_ids": desk_ids},
        "active_desk_ids": desk_ids,
        "desks": desks,
        "apex_names": sorted(apex_set),
        "districts": sorted(district_set),
        "course_types": sorted(type_set),
        "statuses": sorted(status_set),
        "employment_types": ["FullTime", "PartTime"],
        "teachers": teachers_df.to_dict(orient="records"),
        "sample_participants": [],
        "schema": get_live_schema_context(),
    }
    _META_CACHE[cache_key] = (now, payload)
    return payload


@router.get("/overview")
def get_overview(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    desk_ids = user.desk_ids
    kpis_df = run_query(load_query_file("overview_kpis.sql"), desk_ids=desk_ids)
    desk_df = run_query(load_query_file("overview_desk_breakdown.sql"), desk_ids=desk_ids)
    trend_df = run_query(load_query_file("overview_monthly_trend.sql"), desk_ids=desk_ids)
    apex_df = run_query(load_query_file("overview_apex_distribution.sql"), desk_ids=desk_ids)

    kpis = dataframe_to_response(kpis_df).rows[0]
    return {
        "kpis": kpis,
        "desk_breakdown": dataframe_to_response(
            desk_df,
            suggested_chart=ChartSuggestion(
                chart_type="bar",
                x_key="desk_name",
                y_keys=["total_registrations", "events_count"],
                title="Events & Registrations by Desk",
            ),
        ).model_dump(),
        "monthly_trend": dataframe_to_response(
            trend_df,
            suggested_chart=ChartSuggestion(
                chart_type="area",
                x_key="month",
                y_keys=["new_participants", "repeat_participants"],
                title="Monthly New vs Repeat Participants",
            ),
        ).model_dump(),
        "apex_distribution": dataframe_to_response(
            apex_df,
            suggested_chart=ChartSuggestion(
                chart_type="pie",
                x_key="apex_name",
                y_keys=["total_registrations"],
                title="Registrations by Apex",
            ),
        ).model_dump(),
    }


@router.post("/reports/teachers", response_model=DataFrameResponse)
def get_teacher_performance(
    req: TeacherReportRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DataFrameResponse:
    desk_ids = user.desk_ids
    where_clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    cleaned_codes = [c.strip().upper() for c in req.teacher_codes if c.strip()]
    if cleaned_codes:
        placeholders: list[str] = []
        for idx, code in enumerate(cleaned_codes):
            key = f"tcode_{idx}"
            placeholders.append(f":{key}")
            params[key] = code
        where_clauses.append(f"UPPER(teacher_code) IN ({', '.join(placeholders)})")

    if req.employment_type and req.employment_type.lower() != "all":
        where_clauses.append(
            "REPLACE(LOWER(COALESCE(employment_type, '')), ' ', '') = REPLACE(LOWER(:employment_type), ' ', '')"
        )
        params["employment_type"] = req.employment_type

    if req.desk_id is not None:
        where_clauses.append("desk_id = :desk_id")
        params["desk_id"] = req.desk_id

    if req.date_from:
        where_clauses.append("event_start_date >= :date_from")
        params["date_from"] = req.date_from

    if req.date_to:
        where_clauses.append("event_start_date <= :date_to")
        params["date_to"] = req.date_to

    template = load_query_file("teacher_performance.sql")
    sql = template.replace("{{WHERE_CLAUSE}}", " AND ".join(where_clauses))
    df = run_query(sql, params, desk_ids=desk_ids)

    summary = {
        "teachers_matched": int(len(df)),
        "total_courses_taught": int(df["courses_taught"].sum()) if not df.empty else 0,
        "total_participants_attended": int(df["total_participants_attended"].sum()) if not df.empty else 0,
        "avg_per_course": round(float(df["avg_participants_per_course"].dropna().mean()), 1)
        if not df.empty and not df["avg_participants_per_course"].dropna().empty
        else 0.0,
    }
    return dataframe_to_response(
        df,
        sql_query=sql,
        sql_params=params,
        suggested_chart=ChartSuggestion(
            chart_type="bar",
            x_key="teacher_name",
            y_keys=["total_participants_attended", "courses_taught"],
            title="Teacher Performance: Participants Attended & Courses Taught",
        ),
        summary=summary,
    )


@router.get("/reports/courses", response_model=DataFrameResponse)
def get_courses_report(
    apex_name: str | None = Query(default=None),
    district: str | None = Query(default=None),
    desk_id: int | None = Query(default=None),
    course_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    search: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> DataFrameResponse:
    desk_ids = user.desk_ids
    where_clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if apex_name:
        where_clauses.append("apex_name = :apex_name")
        params["apex_name"] = apex_name
    if district:
        where_clauses.append("event_district = :district")
        params["district"] = district
    if desk_id is not None:
        where_clauses.append("desk_id = :desk_id")
        params["desk_id"] = desk_id
    if course_type:
        where_clauses.append("COALESCE(course_name, course_label, course_type_code) = :course_type")
        params["course_type"] = course_type
    if status:
        where_clauses.append("LOWER(event_status) = LOWER(:status)")
        params["status"] = status
    if date_from:
        where_clauses.append("event_start_date >= :date_from")
        params["date_from"] = date_from
    if date_to:
        where_clauses.append("event_end_date <= :date_to")
        params["date_to"] = date_to
    if search and search.strip():
        where_clauses.append("(LOWER(course_event_name) LIKE :search OR LOWER(program_id) LIKE :search)")
        params["search"] = f"%{search.strip().lower()}%"

    template = load_query_file("events_explorer.sql")
    sql = template.replace("{{WHERE_CLAUSE}}", " AND ".join(where_clauses))
    df = run_query(sql, params, desk_ids=desk_ids)

    summary = {
        "total_events": int(len(df)),
        "total_registrations": int(df["total_registered_participants"].sum()) if not df.empty else 0,
        "new_participants": int(df["new_participants_count"].sum()) if not df.empty else 0,
        "repeat_participants": int(df["repeat_participants_count"].sum()) if not df.empty else 0,
    }
    return dataframe_to_response(
        df,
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


@router.get("/reports/participants/search")
def search_participants(
    q: str = Query(default=""),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    desk_ids = user.desk_ids
    term = q.strip().lower()
    if len(term) < 2:
        return {"participants": []}

    desk_sql, desk_params = _desk_filter_sql(desk_ids)
    where_clauses = [
        desk_sql,
        "(LOWER(participant_name) LIKE :term OR LOWER(participant_email) LIKE :term OR LOWER(global_contact_id) LIKE :term)",
    ]
    params: dict[str, Any] = {**desk_params, "term": f"%{term}%"}

    template = load_query_file("participants_search.sql")
    sql = template.replace("{{WHERE_CLAUSE}}", " AND ".join(where_clauses))
    df = run_query(sql, params, desk_ids=desk_ids)
    return {"participants": dataframe_to_response(df).rows}


@router.get("/reports/participants/{participant_id}/journey")
def get_participant_journey(
    participant_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    desk_ids = user.desk_ids
    desk_sql, desk_params = _desk_filter_sql(desk_ids)
    profile_df = run_query(
        f"""
        SELECT
            global_contact_id,
            participant_name,
            participant_email,
            participant_age,
            participant_gender,
            participant_district,
            participant_state,
            participant_occupation
        FROM v_llm_participant_registrations
        WHERE (LOWER(global_contact_id) = LOWER(:ident) OR LOWER(participant_email) = LOWER(:ident))
          AND {desk_sql}
        LIMIT 1
        """,
        {**desk_params, "ident": participant_id},
        desk_ids=desk_ids,
    )
    if profile_df.empty:
        raise HTTPException(status_code=404, detail="Participant not found.")

    profile = dataframe_to_response(profile_df).rows[0]
    template = load_query_file("participant_journey.sql")
    sql = template.replace("{{DESK_FILTER}}", f"AND {desk_sql}")
    params = {**desk_params, "ident": participant_id}
    df = run_query(sql, params, desk_ids=desk_ids)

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
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"NLP query execution failed: {exc}") from exc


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
