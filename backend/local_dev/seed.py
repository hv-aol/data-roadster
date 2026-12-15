from __future__ import annotations

import os
import random
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

LOCAL_DEV_DIR = Path(__file__).resolve().parent
BACKEND_DIR = LOCAL_DEV_DIR.parent
SCHEMA_FILE = LOCAL_DEV_DIR / "duckdb_schema.sql"
DEFAULT_LOCAL_DB_PATH = LOCAL_DEV_DIR / "data" / "analytics.duckdb"

_DB_LOCK = threading.RLock()
_DUCK_CONN: duckdb.DuckDBPyConnection | None = None
_ACTIVE_DB_PATH: str | None = None


def get_db_path() -> str:
    raw = os.environ.get("ANALYTICS_DB_PATH", str(DEFAULT_LOCAL_DB_PATH))
    if raw == ":memory:":
        return raw
    p = Path(raw)
    return str(p if p.is_absolute() else (BACKEND_DIR / p))


def get_duckdb_connection() -> duckdb.DuckDBPyConnection:
    global _DUCK_CONN, _ACTIVE_DB_PATH
    target_path = get_db_path()
    with _DB_LOCK:
        if _DUCK_CONN is None or _ACTIVE_DB_PATH != target_path:
            if _DUCK_CONN is not None:
                _DUCK_CONN.close()
            if target_path == ":memory:":
                _DUCK_CONN = duckdb.connect(":memory:")
                init_and_seed(_DUCK_CONN)
            else:
                Path(target_path).parent.mkdir(parents=True, exist_ok=True)
                seed_conn = duckdb.connect(target_path)
                try:
                    init_and_seed(seed_conn)
                finally:
                    seed_conn.close()
                _DUCK_CONN = duckdb.connect(target_path, read_only=True)
            _ACTIVE_DB_PATH = target_path
        return _DUCK_CONN


def reset_duckdb_connection() -> None:
    global _DUCK_CONN, _ACTIVE_DB_PATH
    with _DB_LOCK:
        if _DUCK_CONN is not None:
            _DUCK_CONN.close()
        _DUCK_CONN = None
        _ACTIVE_DB_PATH = None


def run_duckdb_query(sql: str, params: dict[str, Any] | None = None) -> pd.DataFrame:
    with _DB_LOCK:
        conn = get_duckdb_connection()
        if params:
            return conn.execute(sql, params).df()
        return conn.execute(sql).df()


def init_and_seed(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    existing = conn.execute("SELECT COUNT(*) FROM event").fetchone()[0]
    if existing and existing > 0:
        return

    rng = random.Random(42)

    desks = [
        (1, "Child & Teen Desk"),
        (22, "National Desk"),
    ]
    course_mappings = [
        ("CT-EXP", "Little Explorers Camp", "Kids Foundation", 1),
        ("CT-TN", "Mindful Teens Intensive", "Teen Resilience", 1),
        ("CT-ART", "Creative Focus Lab", "Kids & Teens Arts", 1),
        ("NAT-LDR", "Campus Leadership Bootcamp", "Youth Leadership", 22),
        ("NAT-FND", "Foundations of Stillness", "Foundations Workshop", 22),
        ("NAT-RET", "Deep Dive Weekend Retreat", "Deep Dive Retreat", 22),
        ("NAT-FOC", "Executive Presence & Focus", "Workplace Wellness", 22),
        ("NAT-TM", "Sustainable Teams Sprint", "Corporate Leadership", 22),
    ]
    conn.executemany(
        "INSERT INTO llm_course_id_mapping VALUES (?, ?, ?, ?, 1)",
        [(c[0], c[1], c[2], c[3]) for c in course_mappings],
    )
    conn.executemany(
        "INSERT INTO temp_course_id_mapping VALUES (?, ?, ?, ?, ?)",
        [(idx, c[2], c[0], c[1], datetime(2026, 11, 1, 9, 0, 0)) for idx, c in enumerate(course_mappings, start=1)],
    )

    locations = [
        ("Karnataka Apex", "Bengaluru Urban", "Bengaluru", "Karnataka"),
        ("Karnataka Apex", "Mysuru", "Mysuru", "Karnataka"),
        ("Maharashtra Apex", "Pune", "Pune", "Maharashtra"),
        ("Maharashtra Apex", "Mumbai Suburban", "Mumbai", "Maharashtra"),
        ("Delhi NCR Apex", "South Delhi", "New Delhi", "Delhi"),
        ("Delhi NCR Apex", "Gurugram", "Gurugram", "Haryana"),
        ("Tamil Nadu Apex", "Chennai", "Chennai", "Tamil Nadu"),
        ("Tamil Nadu Apex", "Coimbatore", "Coimbatore", "Tamil Nadu"),
        ("Gujarat Apex", "Ahmedabad", "Ahmedabad", "Gujarat"),
        ("Gujarat Apex", "Surat", "Surat", "Gujarat"),
    ]

    teacher_names = [
        "Ananya Deshmukh", "Rohan Kulkarni", "Meera Krishnan", "Vikramaditya Rao",
        "Priya Nair", "Siddharth Mehta", "Kavita Joshi", "Arjun Malhotra",
        "Deepa Subramanian", "Nikhil Agarwal", "Shruti Iyer", "Aditya Verma",
        "Nandini Patel", "Karthik Reddy", "Pooja Sharma", "Rahul Menon",
        "Sneha Chatterjee", "Varun Kapoor", "Divya Bansal", "Harishankar Pillai",
        "Tanya Bose", "Manish Tiwari", "Ritu Saxena", "Saurabh Sengupta",
    ]
    contacts: list[tuple[Any, ...]] = []
    teachers_rows: list[tuple[Any, ...]] = []
    ttc_rows: list[tuple[Any, ...]] = []

    for idx, tname in enumerate(teacher_names, start=1):
        gid = f"CON-TCH-{100 + idx}"
        tcode = f"TCH-{100 + idx}"
        emp_type = "FullTime" if idx % 3 == 0 else "PartTime"
        loc = locations[idx % len(locations)]
        email = tname.lower().replace(" ", ".") + "@roadster.org"
        base_ttc_year = str(2018 + (idx % 6))
        contacts.append((
            gid, tname, date(1985, 1, 1) + timedelta(days=idx * 210),
            f"+91-98000{idx:05d}", "F" if idx % 2 == 1 else "M",
            loc[2], loc[1], loc[3], "India", "Educator", email, 30 + (idx % 15), 0,
        ))
        teachers_rows.append((gid, tcode, emp_type, "Active", base_ttc_year))
        for offset, cmap in enumerate(course_mappings[: 2 + (idx % 3)]):
            ttc_rows.append((gid, cmap[1], cmap[1], "Active", 0, str(int(base_ttc_year) + offset), cmap[0]))

    first_names = [
        "Aarav", "Vivaan", "Diya", "Anika", "Ishaan", "Myra", "Kabir", "Saanvi",
        "Advait", "Rhea", "Reyansh", "Kiara", "Aryan", "Tara", "Vihaan", "Zoya",
        "Dev", "Nisha", "Pranav", "Maya", "Karan", "Elena", "Rishi", "Ira",
    ]
    last_names = [
        "Sharma", "Nair", "Patel", "Kulkarni", "Iyer", "Gupta", "Menon",
        "Desai", "Verma", "Rao", "Singh", "Bhat", "Joshi", "Kapoor",
    ]
    participant_ids_list: list[tuple[str, int]] = []
    used_emails: set[str] = set()
    for p_idx in range(1, 121):
        fname = first_names[(p_idx * 5) % len(first_names)]
        lname = last_names[(p_idx * 3 + p_idx // 10) % len(last_names)]
        full_name = f"{fname} {lname}"
        email_base = f"{fname.lower()}.{lname.lower()}"
        email = f"{email_base}@example.org"
        if email in used_emails:
            email = f"{email_base}.{p_idx}@example.org"
        used_emails.add(email)
        loc = locations[p_idx % len(locations)]
        age_val = rng.choice([10, 14, 16, 21, 28, 35, 42, 51])
        gid = f"CON-PRT-{1000 + p_idx}"
        contacts.append((
            gid, full_name, date(2026 - age_val, 5, 10),
            f"+91-97000{p_idx:05d}", "F" if p_idx % 2 == 0 else "M",
            loc[2], loc[1], loc[3], "India",
            "Student" if age_val < 23 else "Professional",
            email, age_val, 0,
        ))
        participant_ids_list.append((gid, age_val))

    conn.executemany("INSERT INTO contact VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", contacts)
    conn.executemany("INSERT INTO teacher VALUES (?, ?, ?, ?, ?)", teachers_rows)
    conn.executemany("INSERT INTO teacher_course_type VALUES (?, ?, ?, ?, ?, ?, ?)", ttc_rows)

    events_rows: list[tuple[Any, ...]] = []
    ctf_rows: list[tuple[Any, ...]] = []
    languages = ["English", "Hindi", "Kannada", "Tamil", "Marathi", "Gujarati"]
    base_date = date(2025, 4, 1)
    ref_today = date(2026, 12, 2)

    for i in range(1, 73):
        ctype_id, cname, clabel, desk_id = course_mappings[i % len(course_mappings)]
        desk_name = dict(desks)[desk_id]
        loc = locations[(i * 3 + rng.randint(0, 2)) % len(locations)]
        start_dt = base_date + timedelta(days=i * 9 + rng.randint(-3, 4))
        end_dt = start_dt + timedelta(days=rng.choice([2, 3, 4, 5, 7]))
        status = "Cancelled" if i % 18 == 0 else "Not Cancelled"

        geid = f"EVT-{i:04d}"
        prog_id = f"PRG-{start_dt.year}-{i:03d}"
        title = f"{cname} — {loc[1]} #{((i - 1) // 8) + 1}"
        new_pax = rng.randint(8, 22)
        repeat_pax = rng.randint(3, 14)
        events_rows.append((
            geid, prog_id, title, ctype_id, clabel, status, start_dt, end_dt,
            rng.choice(languages), loc[2], loc[1], loc[3], "India",
            new_pax, repeat_pax, loc[0], desk_id, desk_name, 0,
        ))

        lead = teachers_rows[i % len(teachers_rows)]
        ctf_rows.append((lead[0], geid, new_pax + repeat_pax, "Auto", 0))
        if i % 2 == 0:
            co = teachers_rows[(i + 5) % len(teachers_rows)]
            ctf_rows.append((co[0], geid, new_pax + repeat_pax, "Auto", 0))

    conn.executemany(
        "INSERT INTO event VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        events_rows,
    )
    conn.executemany("INSERT INTO course_teacher_fact VALUES (?, ?, ?, ?, ?)", ctf_rows)

    reg_rows: list[tuple[Any, ...]] = []
    pay_rows: list[tuple[Any, ...]] = []
    reg_counter = 1
    for gid, age_val in participant_ids_list:
        if age_val <= 17:
            preferred = [e for e in events_rows if e[16] == 1]
        else:
            preferred = [e for e in events_rows if e[16] == 22]

        chosen = rng.sample(preferred, min(rng.randint(2, 5), len(preferred)))
        for ev in chosen:
            geid = ev[0]
            start_dt = ev[6]
            ev_status = ev[5]
            reg_dt = start_dt - timedelta(days=rng.randint(2, 20))
            p_status = "Completed" if ev_status == "Not Cancelled" and start_dt < ref_today else "Registered"
            gpid = f"AOLT{reg_counter:05d}"
            reg_rows.append((gpid, gid, geid, reg_dt, p_status, 0, 0))
            pay_status = 2 if p_status == "Completed" else rng.choice([1, 2])
            pay_rows.append((
                gpid, f"TXN-{reg_counter:06d}", pay_status,
                datetime.combine(reg_dt, datetime.min.time()),
                datetime.combine(reg_dt, datetime.min.time()) if pay_status == 2 else None,
                0,
            ))
            reg_counter += 1

    conn.executemany("INSERT INTO participant_registration_fact VALUES (?, ?, ?, ?, ?, ?, ?)", reg_rows)
    conn.executemany("INSERT INTO payment_transactions VALUES (?, ?, ?, ?, ?, ?)", pay_rows)
