from __future__ import annotations

from contextvars import ContextVar
import csv
from decimal import Decimal
import io
import logging
import math
import os
import re
import textwrap
import time
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import psycopg
from dotenv import load_dotenv

from .schemas import ChartSuggestion, DataFrameResponse
from .secrets import resolve_db_password

logger = logging.getLogger("roadster.db")
current_user_var: ContextVar[str] = ContextVar("roadster_user", default="system")

BACKEND_DIR = Path(__file__).resolve().parent.parent
QUERIES_DIR = Path(__file__).resolve().parent / "queries"
SCHEMA_DESCRIPTIONS_PATH = BACKEND_DIR / "sql" / "schema_descriptions.md"

MAX_DATAFRAME_ROWS = 1_000_000
PREVIEW_ROW_LIMIT = 1_000

load_dotenv(BACKEND_DIR / ".env")

_NAMED_PARAM_RE = re.compile(r"(?<!:):([a-zA-Z_][a-zA-Z0-9_]*)")


def get_backend_mode() -> str:
    if os.environ.get("DATABASE_URL", "").strip() or os.environ.get("PGHOST", "").strip():
        return "postgres"
    return "duckdb"


def parse_desk_ids(desk_ids_header: str | None = None) -> list[int]:
    raw = desk_ids_header if desk_ids_header is not None else os.environ.get("DEFAULT_DESK_IDS", "1,22")
    parsed: list[int] = []
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        if not re.fullmatch(r"-?\d+", token):
            raise ValueError(f"Invalid desk_id '{token}'; expected comma-separated integers.")
        parsed.append(int(token))
    return parsed or [-1]


def load_query_file(filename: str) -> str:
    return (QUERIES_DIR / filename).read_text(encoding="utf-8").strip()


def _bind_named_params(sql: str, dialect: str) -> str:
    if dialect == "postgres":
        return _NAMED_PARAM_RE.sub(r"%(\1)s", sql)
    return _NAMED_PARAM_RE.sub(r"$\1", sql)


def _get_postgres_conninfo() -> tuple[str, dict[str, Any]]:
    dsn = os.environ.get("DATABASE_URL", "").strip()
    kwargs: dict[str, Any] = {
        "options": "-c default_transaction_read_only=on",
        "connect_timeout": 10,
    }
    sslmode = os.environ.get("PGSSLMODE", "").strip()
    sslrootcert = os.environ.get("PGSSLROOTCERT", "").strip()
    if sslmode:
        kwargs["sslmode"] = sslmode
    if sslrootcert:
        kwargs["sslrootcert"] = sslrootcert

    if dsn:
        return dsn, kwargs

    host = os.environ.get("PGHOST", "").strip()
    port = os.environ.get("PGPORT", "5432").strip() or "5432"
    dbname = os.environ.get("PGDATABASE", "").strip()
    user = os.environ.get("PGUSER", "").strip()
    password = resolve_db_password()
    parts = [
        f"host={host}",
        f"port={port}",
        f"dbname={dbname}",
        f"user={user}",
        f"password={password}",
    ]
    return " ".join(parts), kwargs


def init_dev_db_if_needed() -> None:
    if get_backend_mode() == "duckdb":
        from local_dev.seed import get_duckdb_connection

        get_duckdb_connection()


def reset_connection() -> None:
    if get_backend_mode() == "duckdb":
        from local_dev.seed import reset_duckdb_connection

        reset_duckdb_connection()


def format_sql_for_log(sql: str) -> str:
    """Normalize leading indentation while preserving multi-line SQL formatting."""
    return textwrap.dedent(sql).strip()


def run_query(
    sql: str,
    params: dict[str, Any] | None = None,
    *,
    desk_ids: list[int] | None = None,
) -> pd.DataFrame:
    mode = get_backend_mode()
    started = time.perf_counter()
    active_user = current_user_var.get()
    qid = uuid.uuid4().hex[:8]
    if mode == "postgres":
        conninfo, kwargs = _get_postgres_conninfo()
        desk_str = ",".join(str(d) for d in (desk_ids if desk_ids is not None else parse_desk_ids()))
        pg_sql = _bind_named_params(sql, "postgres")
        formatted_sql = format_sql_for_log(pg_sql)
        logger.info(
            "Firing PostgreSQL query | qid=%s | user=%s | desk_ids=[%s] | params=%s | sql=\n%s",
            qid,
            active_user,
            desk_str,
            params or {},
            formatted_sql,
        )
        try:
            with psycopg.connect(conninfo, **kwargs) as conn:
                conn.read_only = True
                with conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT set_config('app.desk_ids', %s, false)", (desk_str,))
                        cur.execute(pg_sql, params or {})
                        rows = cur.fetchmany(MAX_DATAFRAME_ROWS) if cur.description else []
                        cols = [desc.name for desc in cur.description] if cur.description else []
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.exception(
                "PostgreSQL query failed | qid=%s | user=%s | duration_ms=%.1f | desk_ids=[%s] | error=%s | sql=\n%s",
                qid,
                active_user,
                elapsed_ms,
                desk_str,
                exc,
                formatted_sql,
            )
            raise
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info("PostgreSQL query completed | qid=%s | user=%s | rows=%d | duration_ms=%.1f", qid, active_user, len(rows), elapsed_ms)
        return pd.DataFrame(rows, columns=cols)

    from local_dev.seed import run_duckdb_query

    duck_sql = _bind_named_params(sql, "duckdb")
    formatted_sql = format_sql_for_log(duck_sql)
    logger.info("Firing DuckDB query | qid=%s | user=%s | desk_ids=%s | params=%s | sql=\n%s", qid, active_user, desk_ids, params or {}, formatted_sql)
    try:
        df = run_duckdb_query(duck_sql, params)
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.exception(
            "DuckDB query failed | qid=%s | user=%s | duration_ms=%.1f | desk_ids=%s | error=%s | sql=\n%s",
            qid,
            active_user,
            elapsed_ms,
            desk_ids,
            exc,
            formatted_sql,
        )
        raise
    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info("DuckDB query completed | qid=%s | user=%s | rows=%d | duration_ms=%.1f", qid, active_user, len(df), elapsed_ms)
    return df


def _infer_column_type(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_numeric_dtype(series):
        return "number"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "date"
    non_null = series.dropna()
    if not non_null.empty:
        sample = non_null.iloc[0]
        if isinstance(sample, (int, float, Decimal)):
            return "number"
        if isinstance(sample, (date, datetime)):
            return "date"
    return "string"


def _serialize_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, Decimal):
        return int(val) if val == val.to_integral_value() else float(val)
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return None
    if pd.isna(val):
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()[:10]
    if hasattr(val, "item"):
        return val.item()
    return val


def dataframe_to_response(
    df: pd.DataFrame,
    *,
    sql_query: str | None = None,
    sql_params: dict[str, Any] | None = None,
    suggested_chart: ChartSuggestion | None = None,
    summary: dict[str, Any] | None = None,
    preview_limit: int = PREVIEW_ROW_LIMIT,
) -> DataFrameResponse:
    total_rows = int(len(df))
    truncated = total_rows > preview_limit
    preview_df = df.head(preview_limit) if truncated else df
    columns = [str(col) for col in preview_df.columns]
    column_types = {str(col): _infer_column_type(preview_df[col]) for col in preview_df.columns}
    records = [{str(k): _serialize_value(v) for k, v in row.items()} for row in preview_df.to_dict(orient="records")]
    return DataFrameResponse(
        columns=columns,
        column_types=column_types,
        rows=records,
        row_count=len(records),
        total_row_count=total_rows,
        truncated=truncated,
        sql_query=sql_query,
        sql_params=sql_params,
        suggested_chart=suggested_chart,
        summary=summary,
    )


def stream_query_csv(
    sql: str,
    params: dict[str, Any] | None = None,
    *,
    desk_ids: list[int] | None = None,
    max_rows: int = MAX_DATAFRAME_ROWS,
):
    df = run_query(sql, params, desk_ids=desk_ids).head(max_rows)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([str(c) for c in df.columns])
    yield buf.getvalue()
    buf.seek(0)
    buf.truncate(0)

    for row in df.itertuples(index=False, name=None):
        writer.writerow([_serialize_value(v) for v in row])
        if buf.tell() >= 65536:
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)
    if buf.tell() > 0:
        yield buf.getvalue()


def get_live_schema_context() -> str:
    objects = [
        "v_llm_secure_event_summary",
        "v_llm_secure_teacher_performance",
        "v_llm_secure_mv_teacher_eligibility",
        "v_llm_secure_mv_teacher_course_last_taught",
        "v_llm_participant_registrations",
        "view_teacher",
        "llm_course_id_mapping",
    ]
    lines: list[str] = ["PostgreSQL / Analytics Views & Tables:"]
    placeholders = ", ".join(f"'{obj}'" for obj in objects)
    try:
        df = run_query(
            f"""
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_name IN ({placeholders})
            ORDER BY table_name, ordinal_position
            """
        )
        for tbl in objects:
            cols = df[df["table_name"] == tbl]
            if not cols.empty:
                col_str = ", ".join(f"{r['column_name']} ({r['data_type']})" for _, r in cols.iterrows())
                lines.append(f"- {tbl}: {col_str}")
    except Exception:
        lines.append("(Live schema introspection unavailable; using comments/descriptions)")

    comments_path = BACKEND_DIR / "sql" / "postgres_views_comments.sql"
    if comments_path.exists():
        lines.append("")
        lines.append(comments_path.read_text(encoding="utf-8").strip())
    elif SCHEMA_DESCRIPTIONS_PATH.exists():
        lines.append("")
        lines.append(SCHEMA_DESCRIPTIONS_PATH.read_text(encoding="utf-8").strip())
    return "\n".join(lines)
