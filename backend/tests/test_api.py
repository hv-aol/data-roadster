from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import get_backend_mode, reset_connection
from app.main import app
from app.nlp import NoopSemanticCache, SemanticMatch, set_semantic_cache, validate_read_only_sql
from app.secrets import decrypt_secret, encrypt_secret, generate_master_key, resolve_db_password


@pytest.fixture(autouse=True)
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_analytics.duckdb"
    users_file = tmp_path / "test_users.db"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("PGHOST", raising=False)
    monkeypatch.delenv("STAGING_DB_SERVER_IP", raising=False)
    monkeypatch.setenv("ANALYTICS_DB_PATH", str(db_file))
    monkeypatch.setenv("USERS_DB_PATH", str(users_file))
    reset_connection()
    set_semantic_cache(NoopSemanticCache())
    yield
    reset_connection()
    set_semantic_cache(NoopSemanticCache())


def _login(client: TestClient, username: str = "admin", password: str = "admin123") -> None:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200


def test_auth_required_and_login_desks():
    assert get_backend_mode() == "duckdb"
    with TestClient(app) as client:
        unauth = client.get("/api/meta")
        assert unauth.status_code == 401

        _login(client, "ct_analyst", "ct123")
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["desk_ids"] == [1]

        _login(client, "admin", "admin123")
        meta = client.get("/api/meta")
        assert meta.status_code == 200
        data = meta.json()
        assert data["read_only"] is True
        assert data["active_desk_ids"] == [1, 22]
        assert len(data["desks"]) == 2
        assert {d["desk_id"] for d in data["desks"]} == {1, 22}


def test_overview_kpis_and_dataframes():
    with TestClient(app) as client:
        _login(client)
        res = client.get("/api/overview")
        assert res.status_code == 200
        data = res.json()
        assert 0 < data["kpis"]["total_events"] <= 68
        assert data["kpis"]["total_teachers"] == 24
        assert data["desk_breakdown"]["row_count"] == 2
        assert data["monthly_trend"]["row_count"] > 0


def test_teacher_performance_and_csv_export():
    with TestClient(app) as client:
        _login(client)
        meta = client.get("/api/meta").json()
        assert len(meta["courses"]) > 0
        first_cid = meta["courses"][0]["course_type_id"]

        res = client.post(
            "/api/reports/teachers",
            json={"teacher_codes": ["TCH-101", "tch-103"], "course_type_ids": [first_cid]},
        )
        assert res.status_code == 200
        data = res.json()
        assert "summary_by_course_type" in data
        assert "events" in data
        assert "course_type_id" in data["summary_by_course_type"]["columns"]
        assert "program_id" in data["events"]["columns"]

        # Verify streaming CSV export works on parameterized read-only SQL
        csv_res = client.post(
            "/api/export/csv",
            json={
                "sql_query": data["events"]["sql_query"],
                "sql_params": data["events"]["sql_params"],
            },
        )
        assert csv_res.status_code == 200
        assert "program_id" in csv_res.text


def test_courses_filter_bucket():
    with TestClient(app) as client:
        _login(client)
        res = client.get(
            "/api/reports/courses",
            params={"apex_name": "Karnataka Apex", "desk_id": 1, "course_type_ids": ["CT-EXP", "CT-TN"]},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["row_count"] > 0
        assert all(r["apex_name"] == "Karnataka Apex" for r in data["rows"])
        assert all(r["desk_id"] == 1 for r in data["rows"])


def test_participant_journey_bucket():
    with TestClient(app) as client:
        _login(client)
        search = client.get("/api/reports/participants/search", params={"q": "example.org"})
        assert search.status_code == 200
        participants = search.json()["participants"]
        assert len(participants) > 0

        first = participants[0]
        journey = client.get(f"/api/reports/participants/{first['participant_email']}/journey")
        assert journey.status_code == 200
        jdata = journey.json()
        assert jdata["profile"]["global_contact_id"] == first["global_contact_id"]
        assert jdata["journey"]["row_count"] >= 2


def test_nlp_builtin_and_semantic_cache_hook():
    with pytest.raises(ValueError):
        validate_read_only_sql("DROP TABLE event")
    with pytest.raises(ValueError):
        validate_read_only_sql("SELECT * FROM v_llm_secure_event_summary; DELETE FROM event")

    class FakeVectorCache:
        def lookup(self, question: str) -> SemanticMatch | None:
            if "cached" in question.lower():
                return SemanticMatch(
                    sql="SELECT desk_id, desk_name, COUNT(*) AS events_count FROM v_llm_secure_event_summary GROUP BY 1, 2",
                    confidence_score=0.94,
                    intent="cached_desk_count",
                )
            return None

        def store(self, question: str, sql: str, intent: str) -> None:
            return None

    with TestClient(app) as client:
        _login(client)
        for question in [
            "Show performance for TCH-101 and TCH-102",
            "Courses in Karnataka",
            "Courses taught by Ananya",
        ]:
            res = client.post("/api/nlp/query", json={"question": question})
            assert res.status_code == 200
            data = res.json()
            assert data["mode"] == "builtin_nlp"
            assert data["row_count"] > 0

        set_semantic_cache(FakeVectorCache())
        cached_res = client.post("/api/nlp/query", json={"question": "Run cached desk count"})
        assert cached_res.status_code == 200
        cdata = cached_res.json()
        assert cdata["mode"] == "semantic_cache"
        assert cdata["cache_hit"] is True
        assert cdata["confidence_score"] == pytest.approx(0.94)


def test_encrypted_db_password_roundtrip(monkeypatch: pytest.MonkeyPatch):
    master_key = generate_master_key()
    other_key = generate_master_key()
    secret = "s3cr3t!PgPass#2026"

    token = encrypt_secret(secret, master_key=master_key)
    assert token.startswith("fernet:")
    assert secret not in token
    assert decrypt_secret(token, master_key=master_key) == secret

    with pytest.raises(ValueError):
        decrypt_secret(token, master_key=other_key)

    monkeypatch.setenv("ROADSTER_MASTER_KEY", master_key)
    monkeypatch.setenv("PGPASSWORD_ENC", token)
    assert resolve_db_password() == secret
