from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field


ChartType = Literal["bar", "line", "area", "pie", "scatter"]


class ChartSuggestion(BaseModel):
    chart_type: ChartType = "bar"
    x_key: str
    y_keys: list[str]
    group_by: str | None = None
    title: str


class DataFrameResponse(BaseModel):
    columns: list[str]
    column_types: dict[str, str]
    rows: list[dict[str, Any]]
    row_count: int
    total_row_count: int = 0
    truncated: bool = False
    sql_query: str | None = None
    sql_params: dict[str, Any] | None = None
    suggested_chart: ChartSuggestion | None = None
    summary: dict[str, Any] | None = None


class TeacherReportRequest(BaseModel):
    teacher_codes: list[str] = Field(default_factory=list)
    course_type_ids: list[str] = Field(default_factory=list)
    employment_type: str = "all"
    desk_id: int | None = None
    apex_name: str | None = None
    state: str | None = None
    date_from: date | None = None
    date_to: date | None = None


class TeacherReportResponse(BaseModel):
    summary_by_course_type: DataFrameResponse
    summary_by_teacher: DataFrameResponse | None = None
    events: DataFrameResponse
    merged_events: DataFrameResponse | None = None
    summary: dict[str, Any]


class ApexPerformanceRequest(BaseModel):
    apex_name: str | None = None
    course_type_ids: list[str] = Field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None


class ApexPerformanceResponse(BaseModel):
    teachers: DataFrameResponse
    summary: dict[str, Any]


class TeacherDetailsResponse(BaseModel):
    personal_details: DataFrameResponse
    ttc_journey: DataFrameResponse


class TeacherSearchItem(BaseModel):
    teacher_code: str
    teacher_name: str
    teacher_apex: str | None = None
    teacher_state: str | None = None
    employment_type: str | None = None
    teacher_status: str | None = None


class TeacherSearchResponse(BaseModel):
    items: list[TeacherSearchItem]


class TeacherInactiveRequest(BaseModel):
    course_type_ids: list[str] = Field(default_factory=list)
    employment_type: str = "all"
    teacher_status: str = "Active"
    desk_id: int | None = None
    apex_name: str | None = None
    state: str | None = None
    district: str | None = None
    city: str | None = None
    date_from: date | None = None
    date_to: date | None = None


class TeacherInactiveResponse(BaseModel):
    summary_by_course_type: DataFrameResponse
    teachers: DataFrameResponse
    summary: dict[str, Any]


class NLPQueryRequest(BaseModel):
    question: str = Field(..., min_length=2)
    llm_endpoint: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    tenant_id: int | None = None
    force_refresh: bool = False


class NLPQueryResponse(DataFrameResponse):
    answer: str
    explanation: str | None = None
    mode: Literal["external_llm", "semantic_cache"]
    intent: str
    confidence_score: float | None = None
    cache_hit: bool = False
    cache_id: int | None = None
    retries_used: int = 0


class SemanticCacheUpdateRequest(BaseModel):
    normalized_intent: str | None = None
    sql_template: str | None = None
    answer_template: str | None = None
    status: Literal["active", "pending_review", "stale", "flagged", "invalid"] | None = None


class SemanticCacheFlagRequest(BaseModel):
    note: str | None = None


class SemanticCacheTestRequest(BaseModel):
    sql_template: str = Field(..., min_length=6)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)


class UserResponse(BaseModel):
    user_name: str
    desk_ids: list[int]
    role: Literal["admin", "power_user", "user"] = "user"


class CsvExportRequest(BaseModel):
    sql_query: str = Field(..., min_length=6)
    sql_params: dict[str, Any] | None = None


class IpMonthlyMatrixRequest(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    month_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    month_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")


class IpMonthlyMatrixMonth(BaseModel):
    key: str
    label: str


class IpMonthlyMatrixCell(BaseModel):
    general_courses: int = 0
    general_pax: int = 0
    vacation_courses: int = 0
    vacation_pax: int = 0
    combined_courses: int = 0
    combined_pax: int = 0
    ip2_courses: int = 0
    ip2_pax: int = 0


class IpMonthlyMatrixRow(BaseModel):
    apex_name: str
    zone: str = "other"
    by_month: dict[str, IpMonthlyMatrixCell] = Field(default_factory=dict)
    total_courses: int = 0
    total_pax: int = 0
    total_ip2_courses: int = 0
    total_ip2_pax: int = 0


class IpMonthlyMatrixResponse(BaseModel):
    months: list[IpMonthlyMatrixMonth]
    rows: list[IpMonthlyMatrixRow]
    grand_total: IpMonthlyMatrixRow
    sql_query: str
