from __future__ import annotations

import logging
import os
import time
import uuid
from typing import Any

import pymysql
from pymysql.cursors import DictCursor

from .db import current_user_var, format_sql_for_log, get_backend_mode, run_query
from .secrets import resolve_staging_db_password

logger = logging.getLogger("roadster.mysql")


def is_staging_mysql_configured() -> bool:
    return bool(os.environ.get("STAGING_DB_SERVER_IP", "").strip())


def _execute_mysql(sql: str, params: tuple[Any, ...] | list[Any] | None = None) -> list[dict[str, Any]]:
    host = os.environ.get("STAGING_DB_SERVER_IP", "").strip()
    port = int(os.environ.get("STAGING_DB_SERVER_PORT", "3306").strip() or "3306")
    database = os.environ.get("STAGING_DB_NAME", "").strip()
    user = os.environ.get("STAGING_DB_USER_NAME", "").strip()
    password = resolve_staging_db_password()

    started = time.perf_counter()
    formatted_sql = format_sql_for_log(sql)
    active_user = current_user_var.get()
    qid = uuid.uuid4().hex[:8]
    logger.info("Firing MySQL staging query | qid=%s | user=%s | host=%s | params=%s | sql=\n%s", qid, active_user, host, params or (), formatted_sql)
    last_exc: Exception | None = None
    for attempt in range(2):
        conn = None
        try:
            conn = pymysql.connect(
                host=host,
                port=port,
                user=user,
                password=password,
                database=database,
                cursorclass=DictCursor,
                connect_timeout=10,
                read_timeout=20,
            )
            with conn.cursor() as cur:
                cur.execute(sql, params or ())
                rows = list(cur.fetchall())
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.info("MySQL staging query completed | qid=%s | user=%s | rows=%d | duration_ms=%.1f", qid, active_user, len(rows), elapsed_ms)
            return rows
        except pymysql.err.OperationalError as exc:
            last_exc = exc
            if attempt == 0:
                logger.warning("MySQL staging query transient error | qid=%s (%s); retrying once.", qid, exc)
                time.sleep(0.5)
                continue
        except Exception as exc:
            last_exc = exc
            break
        finally:
            if conn is not None:
                conn.close()

    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.exception(
        "MySQL staging query failed | qid=%s | user=%s | host=%s | duration_ms=%.1f | error=%s | sql=\n%s",
        qid,
        active_user,
        host,
        elapsed_ms,
        last_exc,
        formatted_sql,
    )
    raise last_exc  # type: ignore[misc]


def read_courses(desk_ids: list[int]) -> list[dict[str, Any]]:
    if not desk_ids:
        return []

    if is_staging_mysql_configured():
        placeholders = ", ".join(["%s"] * len(desk_ids))
        sql = f"""
        SELECT
            cov.name AS course_name,
            s.course_type_id AS course_type_id,
            s.course_desk_id AS desk_id,
            cov.label AS course_label
        FROM civicrm_course_desk_courses s, civicrm_option_value cov
        WHERE s.course_desk_id IN ({placeholders})
          AND s.refresh_type = 'U'
          AND cov.refresh_type = 'U'
          AND cov.option_group_id = 14
          AND cov.value = s.course_type_id
        ORDER BY desk_id, course_name
        """
        try:
            rows = _execute_mysql(sql, desk_ids)
            return [
                {
                    "course_type_id": str(r["course_type_id"]),
                    "course_name": str(r["course_name"]),
                    "course_label": str(r.get("course_label") or r["course_name"]),
                    "desk_id": int(r["desk_id"]),
                }
                for r in rows
            ]
        except Exception as exc:
            logger.warning("Staging MySQL read_courses failed (%s); falling back to llm_course_id_mapping.", exc)

    # Postgres llm_course_id_mapping / local DuckDB fallback
    placeholders = ", ".join(f":d_{i}" for i in range(len(desk_ids)))
    params = {f"d_{i}": d for i, d in enumerate(desk_ids)}
    if get_backend_mode() == "postgres":
        df = run_query(
            f"""
            SELECT DISTINCT
                course_type_id,
                COALESCE(course_name, label, course_type_id::text) AS course_name,
                COALESCE(label, course_name, course_type_id::text) AS course_label,
                desk_id
            FROM llm_course_id_mapping
            WHERE course_type_id IS NOT NULL
              AND desk_id IN ({placeholders})
              AND COALESCE(is_active, 1) = 1
            ORDER BY desk_id, course_name
            """,
            params,
            desk_ids=desk_ids,
        )
    else:
        df = run_query(
            f"""
            SELECT DISTINCT
                course_type_id,
                COALESCE(course_name, course_label, course_type_id) AS course_name,
                COALESCE(course_label, course_name, course_type_id) AS course_label,
                desk_id
            FROM v_llm_secure_event_summary
            WHERE course_type_id IS NOT NULL
              AND desk_id IN ({placeholders})
            ORDER BY desk_id, course_name
            """,
            params,
            desk_ids=desk_ids,
        )
    return [
        {
            "course_type_id": str(r["course_type_id"]),
            "course_name": str(r["course_name"]),
            "course_label": str(r["course_label"]),
            "desk_id": int(r["desk_id"]),
        }
        for r in df.to_dict(orient="records")
    ]


def read_apex(desk_ids: list[int] | None = None) -> list[str]:
    if is_staging_mysql_configured():
        sql = """
        SELECT center_name
        FROM civicrm_aol_center cac
        WHERE cac.is_apex = 1
        ORDER BY center_name
        """
        rows = _execute_mysql(sql)
        return [str(r["center_name"]) for r in rows if r.get("center_name")]

    df = run_query(
        "SELECT DISTINCT apex_name FROM v_llm_secure_event_summary WHERE apex_name IS NOT NULL ORDER BY apex_name",
        desk_ids=desk_ids,
    )
    return [str(v) for v in df["apex_name"].tolist()]
