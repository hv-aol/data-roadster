from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

import psycopg
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.logging_config import setup_logging  # noqa: E402
from app.secrets import resolve_db_password  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")

# Ensure level 50 renders literally as FATAL in logs
logging.addLevelName(logging.FATAL, "FATAL")
logger = logging.getLogger("roadster.mv_refresh")

MATVIEWS = [
    "public.mv_teacher_course_last_taught",
    "public.mv_teacher_eligibility",
]

ENSURE_STATUS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS public.mv_refresh_status (
    view_name TEXT PRIMARY KEY,
    last_refreshed_at TIMESTAMPTZ,
    last_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status TEXT NOT NULL,
    duration_ms DOUBLE PRECISION,
    error_message TEXT
);
"""

UPSERT_SUCCESS_SQL = """
INSERT INTO public.mv_refresh_status (
    view_name, last_refreshed_at, last_attempt_at, status, duration_ms, error_message
)
VALUES (%s, NOW(), NOW(), 'success', %s, NULL)
ON CONFLICT (view_name) DO UPDATE SET
    last_refreshed_at = EXCLUDED.last_refreshed_at,
    last_attempt_at = EXCLUDED.last_attempt_at,
    status = 'success',
    duration_ms = EXCLUDED.duration_ms,
    error_message = NULL;
"""

UPSERT_FAILURE_SQL = """
INSERT INTO public.mv_refresh_status (
    view_name, last_refreshed_at, last_attempt_at, status, duration_ms, error_message
)
VALUES (%s, NULL, NOW(), 'failed', %s, %s)
ON CONFLICT (view_name) DO UPDATE SET
    last_attempt_at = EXCLUDED.last_attempt_at,
    status = 'failed',
    duration_ms = EXCLUDED.duration_ms,
    error_message = EXCLUDED.error_message;
"""


def _get_rw_conninfo() -> tuple[str, dict[str, str]]:
    kwargs: dict[str, str] = {"connect_timeout": "15"}
    sslmode = os.environ.get("PGSSLMODE", "").strip()
    sslrootcert = os.environ.get("PGSSLROOTCERT", "").strip()
    if sslmode:
        kwargs["sslmode"] = sslmode
    if sslrootcert:
        kwargs["sslrootcert"] = sslrootcert

    refresh_dsn = os.environ.get("PG_REFRESH_DSN", "").strip()
    if refresh_dsn:
        return refresh_dsn, kwargs

    dsn = os.environ.get("DATABASE_URL", "").strip()
    if dsn and not os.environ.get("PG_REFRESH_USER", "").strip():
        return dsn, kwargs

    host = os.environ.get("PGHOST", "").strip()
    port = os.environ.get("PGPORT", "5432").strip() or "5432"
    dbname = os.environ.get("PGDATABASE", "").strip()
    user = os.environ.get("PG_REFRESH_USER", "").strip() or os.environ.get("PGUSER", "").strip()
    password = os.environ.get("PG_REFRESH_PASSWORD", "").strip() or resolve_db_password()
    parts = [
        f"host={host}",
        f"port={port}",
        f"dbname={dbname}",
        f"user={user}",
        f"password={password}",
    ]
    return " ".join(parts), kwargs


def _refresh_one(cur: psycopg.Cursor, view_name: str) -> None:
    try:
        cur.execute(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {view_name};")
    except psycopg.errors.ObjectNotInPrerequisiteState:
        logger.warning(
            "Concurrent refresh unavailable for %s (missing unique index); falling back to blocking refresh.",
            view_name,
        )
        cur.execute(f"REFRESH MATERIALIZED VIEW {view_name};")


def main() -> int:
    setup_logging()
    conninfo, kwargs = _get_rw_conninfo()

    try:
        conn = psycopg.connect(conninfo, autocommit=True, **kwargs)
    except Exception as exc:
        logger.fatal("Cannot connect to PostgreSQL to refresh materialized views: %s", exc, exc_info=True)
        return 1

    failures: list[str] = []
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(ENSURE_STATUS_TABLE_SQL)

                for view_name in MATVIEWS:
                    started = time.perf_counter()
                    logger.info("Refreshing materialized view %s ...", view_name)
                    try:
                        _refresh_one(cur, view_name)
                        elapsed_ms = (time.perf_counter() - started) * 1000
                        cur.execute(UPSERT_SUCCESS_SQL, (view_name, elapsed_ms))
                        logger.info(
                            "Refreshed materialized view %s | duration_ms=%.1f",
                            view_name,
                            elapsed_ms,
                        )
                    except Exception as exc:
                        elapsed_ms = (time.perf_counter() - started) * 1000
                        failures.append(view_name)
                        logger.error(
                            "Failed to refresh materialized view %s | duration_ms=%.1f | error=%s",
                            view_name,
                            elapsed_ms,
                            exc,
                            exc_info=True,
                        )
                        try:
                            cur.execute(UPSERT_FAILURE_SQL, (view_name, elapsed_ms, str(exc)[:2000]))
                        except Exception as status_exc:
                            logger.error(
                                "Failed to record refresh failure for %s in mv_refresh_status: %s",
                                view_name,
                                status_exc,
                                exc_info=True,
                            )
    except Exception as exc:
        logger.fatal("Unexpected error during materialized view refresh job: %s", exc, exc_info=True)
        return 1
    finally:
        conn.close()

    if failures:
        logger.fatal(
            "Materialized view refresh job completed with failures: %s",
            ", ".join(failures),
        )
        return 1

    logger.info("All materialized views refreshed successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
