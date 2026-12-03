from __future__ import annotations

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


@router.get("/meta")
def get_metadata(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    desk_ids = user.desk_ids
    desks_df = run_query(
        "SELECT DISTINCT desk_id, COALESCE(desk_name, 'Desk ' || desk_id::text) AS desk_name "
        "FROM v_llm_secure_event_summary WHERE desk_id IS NOT NULL ORDER BY desk_id",
        desk_ids=desk_ids,
    )
    apex_df = run_query(
        "SELECT DISTINCT apex_name FROM v_llm_secure_event_summary WHERE apex_name IS NOT NULL ORDER BY apex_name",
        desk_ids=desk_ids,
    )
    district_df = run_query(
        "SELECT DISTINCT event_district FROM v_llm_secure_event_summary WHERE event_district IS NOT NULL ORDER BY event_district",
        desk_ids=desk_ids,
    )
    types_df = run_query(
        "SELECT DISTINCT COALESCE(course_label, course_name, course_type_code) AS course_type "
        "FROM v_llm_secure_event_summary WHERE COALESCE(course_label, course_name, course_type_code) IS NOT NULL ORDER BY 1",
        desk_ids=desk_ids,
    )
    status_df = run_query(
        "SELECT DISTINCT event_status FROM v_llm_secure_event_summary WHERE event_status IS NOT NULL ORDER BY event_status",
        desk_ids=desk_ids,
    )
    emp_df = run_query(
        "SELECT DISTINCT employment_type FROM v_llm_secure_teacher_performance WHERE employment_type IS NOT NULL ORDER BY employment_type",
        desk_ids=desk_ids,
    )
    teachers_df = run_query(
        "SELECT teacher_code, MAX(teacher_name) AS teacher_name, MAX(employment_type) AS employment_type "
        "FROM v_llm_secure_teacher_performance WHERE teacher_code IS NOT NULL "
        "GROUP BY teacher_code ORDER BY teacher_code LIMIT 100",
        desk_ids=desk_ids,
    )
    participants_df = run_query(
        "SELECT global_contact_id, MAX(participant_name) AS participant_name, MAX(participant_email) AS participant_email, MAX(participant_district) AS participant_district "
        "FROM v_llm_participant_registrations WHERE participant_email IS NOT NULL "
        "GROUP BY global_contact_id ORDER BY participant_name LIMIT 30",
        desk_ids=desk_ids,
    )
    return {
        "backend_mode": get_backend_mode(),
        "read_only": True,
        "user": {"user_name": user.user_name, "desk_ids": desk_ids},
        "active_desk_ids": desk_ids,
        "desks": desks_df.to_dict(orient="records"),
        "apex_names": apex_df["apex_name"].tolist(),
        "districts": district_df["event_district"].tolist(),
        "course_types": types_df["course_type"].tolist(),
        "statuses": status_df["event_status"].tolist(),
        "employment_types": emp_df["employment_type"].tolist(),
        "teachers": teachers_df.to_dict(orient="records"),
        "sample_participants": participants_df.to_dict(orient="records"),
        "schema": get_live_schema_context(),
    }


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
        where_clauses.append("LOWER(employment_type) = LOWER(:employment_type)")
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
        where_clauses.append("COALESCE(course_label, course_name, course_type_code) = :course_type")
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
    where_clauses = ["1=1"]
    params: dict[str, Any] = {}
    if term:
        where_clauses.append(
            "(LOWER(participant_name) LIKE :term OR LOWER(participant_email) LIKE :term OR LOWER(global_contact_id) LIKE :term)"
        )
        params["term"] = f"%{term}%"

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
    profile_df = run_query(
        """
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
        WHERE LOWER(global_contact_id) = LOWER(:ident) OR LOWER(participant_email) = LOWER(:ident)
        LIMIT 1
        """,
        {"ident": participant_id},
        desk_ids=desk_ids,
    )
    if profile_df.empty:
        raise HTTPException(status_code=404, detail="Participant not found.")

    profile = dataframe_to_response(profile_df).rows[0]
    template = load_query_file("participant_journey.sql")
    sql = template.replace("{{DESK_FILTER}}", "")
    df = run_query(sql, {"ident": participant_id}, desk_ids=desk_ids)

    paid_count = int((df["transaction_status"] == "Paid").sum()) if not df.empty else 0
    attended_count = int((df["participant_status"].str.lower() == "attended").sum()) if not df.empty else 0

    journey_df_resp = dataframe_to_response(
        df,
        sql_query=sql,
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
