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
    date_from: date | None = None
    date_to: date | None = None


class TeacherReportResponse(BaseModel):
    summary_by_course_type: DataFrameResponse
    events: DataFrameResponse
    summary: dict[str, Any]


class TeacherDetailsResponse(BaseModel):
    personal_details: DataFrameResponse
    ttc_journey: DataFrameResponse


class NLPQueryRequest(BaseModel):
    question: str = Field(..., min_length=2)
    llm_endpoint: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    tenant_id: int | None = None
    force_refresh: bool = False


class NLPQueryResponse(DataFrameResponse):
    answer: str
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


class UserResponse(BaseModel):
    user_name: str
    desk_ids: list[int]


class CsvExportRequest(BaseModel):
    sql_query: str = Field(..., min_length=6)
    sql_params: dict[str, Any] | None = None
