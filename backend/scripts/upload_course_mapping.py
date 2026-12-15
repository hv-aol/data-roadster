"""Upload MySQL course master CSV dump into PostgreSQL `llm_course_id_mapping`."""
from __future__ import annotations

import argparse
import csv
import getpass
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_CSV = (
    REPO_ROOT
    / "resources"
    / "All_Courses_with_DeskId__SELECT_cov_label_as_Course_Label_s_course_type_id_as_Course_Id__202612111548.csv"
)

sys.path.insert(0, str(BACKEND_DIR))
from app.secrets import resolve_db_password  # noqa: E402


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload course master CSV into PostgreSQL llm_course_id_mapping.")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="Path to CSV export file")
    parser.add_argument("--user", type=str, default=None, help="Override PGUSER (if .env user is read-only)")
    parser.add_argument("--prompt-password", action="store_true", help="Prompt for password instead of reading .env")
    args = parser.parse_args()

    load_dotenv(BACKEND_DIR / ".env")
    if not args.csv.exists():
        raise FileNotFoundError(f"CSV file not found: {args.csv}")

    with args.csv.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        raise ValueError("CSV file is empty.")

    deduped: dict[tuple[str, int], tuple[str, str, str, int, int]] = {}
    for r in rows:
        cid = str(r["Course_Id"]).strip()
        cname = str(r["Course_Name"]).strip()
        clabel = str(r["Course_Label"]).strip()
        desk_id = int(str(r["Desk_Id"]).strip())
        is_active = int(str(r.get("is_active", "1")).strip() or "1")
        deduped[(cid, desk_id)] = (cid, cname, clabel, desk_id, is_active)

    pg_user = args.user or os.environ["PGUSER"]
    pg_password = getpass.getpass(f"Password for {pg_user}: ") if args.prompt_password else resolve_db_password()

    conn = psycopg.connect(
        host=os.environ["PGHOST"],
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ["PGDATABASE"],
        user=pg_user,
        password=pg_password,
        sslmode=os.environ.get("PGSSLMODE", "require"),
    )

    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_name = 'llm_course_id_mapping'
                    ORDER BY ordinal_position
                    """
                )
                existing_cols = [row[0] for row in cur.fetchall()]
                col_by_lower = {c.lower(): c for c in existing_cols}

                cid_col = col_by_lower.get("course_type_id")
                name_col = col_by_lower.get("course_name")
                label_col = col_by_lower.get("label") or col_by_lower.get("course_label")
                desk_col = col_by_lower.get("desk_id")
                active_col = col_by_lower.get("is_active")
                id_col = col_by_lower.get("id")

                if not all([cid_col, name_col, label_col, desk_col, active_col]):
                    raise RuntimeError(f"Unexpected columns in llm_course_id_mapping: {existing_cols}")

                q_cid = _quote_ident(cid_col)
                q_name = _quote_ident(name_col)
                q_label = _quote_ident(label_col)
                q_desk = _quote_ident(desk_col)
                q_active = _quote_ident(active_col)

                next_id = 0
                if id_col:
                    q_id = _quote_ident(id_col)
                    cur.execute(f"SELECT COALESCE(MAX({q_id}), 0) FROM llm_course_id_mapping")
                    next_id = int(cur.fetchone()[0] or 0)

                updated = 0
                inserted = 0
                for cid, cname, clabel, desk_id, is_active in deduped.values():
                    cur.execute(
                        f"""
                        UPDATE llm_course_id_mapping
                        SET {q_name} = %s, {q_label} = %s, {q_active} = %s
                        WHERE {q_cid}::text = %s AND {q_desk} = %s
                        """,
                        (cname, clabel, is_active, cid, desk_id),
                    )
                    if cur.rowcount and cur.rowcount > 0:
                        updated += cur.rowcount
                    else:
                        if id_col:
                            next_id += 1
                            cur.execute(
                                f"""
                                INSERT INTO llm_course_id_mapping ({q_id}, {q_cid}, {q_name}, {q_label}, {q_desk}, {q_active})
                                VALUES (%s, %s, %s, %s, %s, %s)
                                """,
                                (next_id, cid, cname, clabel, desk_id, is_active),
                            )
                        else:
                            cur.execute(
                                f"""
                                INSERT INTO llm_course_id_mapping ({q_cid}, {q_name}, {q_label}, {q_desk}, {q_active})
                                VALUES (%s, %s, %s, %s, %s)
                                """,
                                (cid, cname, clabel, desk_id, is_active),
                            )
                        inserted += 1

                cur.execute("SELECT COUNT(*) FROM llm_course_id_mapping")
                total_after = cur.fetchone()[0]
                print(
                    f"Done ({args.csv.name}): updated={updated}, inserted={inserted}, "
                    f"total rows in llm_course_id_mapping={total_after}"
                )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
