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
    monkeypatch.delenv("LLM_API_URL", raising=False)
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
        for key in (
            "ip_general_courses",
            "ip_general_participants",
            "ip_vacation_courses",
            "ip_vacation_participants",
            "ip_combined_courses",
            "ip_combined_participants",
            "hp_courses",
            "hp_participants",
            "desk_27_courses",
            "desk_27_participants",
        ):
            assert key in data["kpis"]
            assert data["kpis"][key] >= 0
        assert data["desk_breakdown"]["row_count"] >= 1
        assert data["apex_distribution"]["row_count"] >= 1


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

        # Verify Teacher Search (by code and name) + Teacher Details + TTC journey endpoint
        det = client.get("/api/reports/teachers/TCH-101/details")
        assert det.status_code == 200
        det_data = det.json()
        teacher_name = det_data["personal_details"]["rows"][0]["teacher_name"]

        search_by_name = client.get("/api/reports/teachers/search", params={"q": str(teacher_name)[:4]})
        assert search_by_name.status_code == 200
        assert any(item["teacher_code"] == "TCH-101" for item in search_by_name.json()["items"])

        search_by_code = client.get("/api/reports/teachers/search", params={"q": "TCH-101"})
        assert search_by_code.status_code == 200
        assert search_by_code.json()["items"][0]["teacher_code"] == "TCH-101"
        assert det_data["personal_details"]["row_count"] == 1
        assert "teacher_email" in det_data["personal_details"]["columns"]
        assert "teacher_age" in det_data["personal_details"]["columns"]
        assert det_data["ttc_journey"]["row_count"] >= 2
        assert det_data["ttc_journey"]["columns"] == [
            "teacher_code",
            "global_teacher_id",
            "course_type",
            "ttc_year",
            "course_type_id",
        ]

        # Verify Inactive Eligible Teachers report + NLP MV eligibility view allowlist
        assert validate_read_only_sql("SELECT * FROM v_llm_secure_mv_teacher_eligibility")
        assert validate_read_only_sql("SELECT * FROM v_llm_secure_mv_teacher_course_last_taught")
        bad_inactive = client.post("/api/reports/teachers/inactive", json={"course_type_ids": []})
        assert bad_inactive.status_code == 400

        inactive_res = client.post(
            "/api/reports/teachers/inactive",
            json={"course_type_ids": [first_cid], "teacher_status": "Active"},
        )
        assert inactive_res.status_code == 200
        idata = inactive_res.json()
        assert "eligible_teachers" in idata["summary_by_course_type"]["columns"]
        assert "eligible_courses_not_taught" in idata["teachers"]["columns"]
        assert "program_id" in csv_res.text

        apex_res = client.post(
            "/api/reports/apex",
            json={"apex_name": "India Apex", "course_type_ids": [first_cid]},
        )
        assert apex_res.status_code == 200
        adata = apex_res.json()
        for col in [
            "teacher_name",
            "base_apex",
            "dob",
            "phone",
            "email",
            "teacher_since",
            "courses_taught",
            "total_participants",
        ]:
            assert col in adata["teachers"]["columns"]

        # Future date window should still return all eligible teachers with 0 courses taught
        apex_zero_res = client.post(
            "/api/reports/apex",
            json={
                "apex_name": "India Apex",
                "course_type_ids": [first_cid],
                "date_from": "2099-01-01",
                "date_to": "2099-12-31",
            },
        )
        assert apex_zero_res.status_code == 200
        azdata = apex_zero_res.json()
        assert azdata["teachers"]["row_count"] > 0
        assert all(r["courses_taught"] == 0 for r in azdata["teachers"]["rows"])
        assert all(r["total_participants"] == 0 for r in azdata["teachers"]["rows"])
        assert azdata["summary"]["zero_course_teachers"] == azdata["teachers"]["row_count"]
        assert azdata["summary"]["non_zero_course_teachers"] == 0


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

        phone_search = client.get("/api/reports/participants/search", params={"q": "9700000001"})
        assert phone_search.status_code == 200
        assert len(phone_search.json()["participants"]) == 1

        bad_phone = client.get("/api/reports/participants/search", params={"q": "+919700000001"})
        assert bad_phone.status_code == 400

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
        miss_res = client.post("/api/nlp/query", json={"question": "Show performance for TCH-101"})
        assert miss_res.status_code == 400
        assert "no external LLM endpoint is configured" in miss_res.json()["detail"]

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


def test_sql_ast_allowlist_and_semantic_cache_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app import nlp
    from app.semantic_cache import SQLiteSemanticCache, normalize_question

    # 1. Disallowed table / system catalog blocked by sqlglot AST guardrail
    with pytest.raises(ValueError, match="disallowed"):
        validate_read_only_sql("SELECT * FROM pg_catalog.pg_tables")
    with pytest.raises(ValueError, match="disallowed"):
        validate_read_only_sql("SELECT * FROM users")

    # 2. Query normalization extracts limit, teacher_code, month_year & date slots
    norm, params = normalize_question("Top 5 teachers in 2025?")
    assert norm == "top {{limit}} teachers in {{year}}"
    assert params == {"limit": 5, "year": 2025, "date_from": "2025-01-01", "date_to": "2025-12-31"}

    norm_tc, params_tc = normalize_question("When will teacher KR0098 teach some course?")
    assert norm_tc == "when will teacher {{teacher_code}} teach some course"
    assert params_tc == {"teacher_code": "KR0098"}

    norm_my, params_my = normalize_question("list of courses that will happen in bengaluru in dec 2025")
    assert norm_my == "list of courses that will happen in {{city}} in {{month_year}}"
    assert params_my == {
        "year": 2025,
        "month": 12,
        "date_from": "2025-12-01",
        "date_to": "2025-12-31",
        "city": "Bengaluru",
    }

    norm_st, params_st = normalize_question(
        "list all teachers are based in state uttar pradesh and employment type as full time"
    )
    assert norm_st == "list all teachers are based in state {{state}} and employment type as {{employment_type}}"
    assert params_st == {"state": "Uttar Pradesh", "employment_type": "FullTime"}

    norm_st2, params_st2 = normalize_question("list all Full time teachers in Uttar Pradesh")
    assert norm_st2 == "list all {{employment_type}} teachers in {{state}}"
    assert params_st2 == {"state": "Uttar Pradesh", "employment_type": "FullTime"}

    from app.semantic_cache import _cache_match_covers_question
    assert _cache_match_covers_question(
        "list of courses that happened in {{city}} in {{month_year}}",
        "list of courses that will happen in {{city}} in {{month_year}}",
        "SELECT course_name, apex_name, event_start_date FROM v_llm_secure_event_summary",
    )
    assert not _cache_match_covers_question(
        "list of courses that happened in {{city}} in {{month_year}}. list number of participants attended in each course",
        "list of courses that will happen in {{city}} in {{month_year}}",
        "SELECT course_name, apex_name, event_start_date FROM v_llm_secure_event_summary",
    )

    # 3. Real SQLiteSemanticCache with offline hash embedder + mocked external LLM retry
    cache_db = tmp_path / "semantic_cache.db"
    real_cache = SQLiteSemanticCache(db_path=cache_db, embedder_mode="hash")
    set_semantic_cache(real_cache)

    # Verify sqlglot AST parameterization + template-guided lookup for arbitrary IDs (e.g. c02875)
    prog_id = real_cache.store(
        "show details of course with program_id c02875",
        "SELECT program_id, course_event_name FROM v_llm_secure_event_summary WHERE LOWER(program_id) = LOWER('c02875')",
        "course_details",
        schema_hash="test_hash",
        status="active",
    )
    assert prog_id > 0
    stored_prog = next(e for e in real_cache.list_entries() if e["id"] == prog_id)
    assert "{{program_id}}" in stored_prog["sql_template"]
    assert "c02875" not in stored_prog["sql_template"]
    prog_hit = real_cache.lookup("show details of course with program_id c09999", schema_hash="test_hash")
    assert prog_hit is not None
    assert "c09999" in prog_hit.sql
    assert "c02875" not in prog_hit.sql

    prog_var_hit = real_cache.lookup(
        "show details of program with program id p139761",
        schema_hash="test_hash",
        threshold=0.70,
    )
    assert prog_var_hit is not None
    assert "p139761" in prog_var_hit.sql
    assert "c02875" not in prog_var_hit.sql

    # Exact template match with 'program id' (space) -> 'program_id' (underscore), preserving uppercase ID
    prog_id2 = real_cache.store(
        "show details of program with program_id TM130259",
        "SELECT program_id, course_event_name FROM v_llm_secure_event_summary WHERE program_id = 'TM130259'",
        "program_details",
        schema_hash="test_hash",
        status="active",
    )
    prog_space_hit = real_cache.lookup("show details of program with program id I44607", schema_hash="test_hash")
    assert prog_space_hit is not None
    assert "'I44607'" in prog_space_hit.sql
    real_cache.delete_entry(prog_id2)
    real_cache.delete_entry(prog_id)

    # Apex parameterization: 'Ashram Apex' keeps 'Apex', others (e.g. 'Haryana Apex') strip 'Apex'
    apex_cid = real_cache.store(
        "show all courses in Haryana apex in dec 2025",
        "SELECT COUNT(*) FROM v_llm_secure_event_summary WHERE apex_name = 'Haryana' AND event_start_date >= '2025-12-01'",
        "apex_courses",
        schema_hash="test_hash",
        status="active",
    )
    stored_apex = next(e for e in real_cache.list_entries() if e["id"] == apex_cid)
    assert "{{apex_name}}" in stored_apex["sql_template"]
    assert "Haryana" not in stored_apex["sql_template"]
    apex_hit = real_cache.lookup("show all courses in Karnataka apex in jan 2026", schema_hash="test_hash")
    assert apex_hit is not None
    assert "'Karnataka'" in apex_hit.sql
    ashram_hit = real_cache.lookup("show all courses in Ashram Apex in jan 2026", schema_hash="test_hash")
    assert ashram_hit is not None
    assert "'Ashram Apex'" in ashram_hit.sql
    real_cache.delete_entry(apex_cid)

    calls = {"n": 0}

    async def fake_llm(prompt: str, endpoint: str, api_key: str | None, model: str | None, tenant_id: int | None = None):
        calls["n"] += 1
        if "weather" in prompt.lower():
            return {"in_scope": False, "reason": "Weather is not in the analytics schema.", "sql": ""}
        if calls["n"] == 1:
            return {
                "in_scope": True,
                "sql": "SELECT nonexistent_col FROM v_llm_secure_event_summary",
                "intent": "desk_events",
            }
        return {
            "in_scope": True,
            "sql": "SELECT desk_id, COUNT(DISTINCT global_event_id) AS events FROM v_llm_secure_event_summary GROUP BY 1 LIMIT 5",
            "intent": "top_desk_events",
            "intent_template": "top {{limit}} desks by events",
            "sql_template": "SELECT desk_id, COUNT(DISTINCT global_event_id) AS events FROM v_llm_secure_event_summary GROUP BY 1 LIMIT {{limit}}",
            "params": {"limit": 5},
            "answer": "Events grouped by desk.",
        }

    monkeypatch.setattr(nlp, "_query_external_llm", fake_llm)

    with TestClient(app) as client:
        _login(client, "admin", "admin123")

        # Out-of-context fails fast (1 LLM call, not cached)
        ooc = client.post(
            "/api/nlp/query",
            json={"question": "What is the weather tomorrow?", "llm_endpoint": "http://mock.local/llm"},
        )
        assert ooc.status_code == 400
        assert "not in the analytics schema" in ooc.json()["detail"]
        assert len(real_cache.list_entries()) == 0

        # Reset call counter; first attempt fails DB column check, second succeeds & caches
        calls["n"] = 0
        res1 = client.post(
            "/api/nlp/query",
            json={"question": "Top 5 desks by events", "llm_endpoint": "http://mock.local/llm"},
        )
        assert res1.status_code == 200
        d1 = res1.json()
        assert d1["mode"] == "external_llm"
        assert d1["retries_used"] == 1
        assert d1["cache_hit"] is False
        assert d1["cache_id"] is not None

        # Similar parameterized query always hits LLM with the cached example in prompt & high confidence
        res2 = client.post(
            "/api/nlp/query",
            json={"question": "Top 3 desks by events", "llm_endpoint": "http://mock.local/llm"},
        )
        assert res2.status_code == 200
        d2 = res2.json()
        assert d2["mode"] == "external_llm"
        assert d2["cache_hit"] is False
        assert d2["confidence_score"] >= 0.90
        assert calls["n"] == 3  # LLM WAS called with the cached example

        # Rephrased query also hits LLM with the cached example in prompt
        res3 = client.post(
            "/api/nlp/query",
            json={"question": "list top 3 desks by events", "llm_endpoint": "http://mock.local/llm"},
        )
        assert res3.status_code == 200
        d3 = res3.json()
        assert d3["mode"] == "external_llm"
        assert d3["cache_hit"] is False
        assert calls["n"] == 4

        # Admin endpoints: list, test, update, flag, delete
        listed = client.get("/api/nlp/cache")
        assert listed.status_code == 200
        assert len(listed.json()["entries"]) == 2
        entry_id = d1["cache_id"]

        tested = client.post(
            "/api/nlp/cache/test",
            json={"sql_template": "SELECT desk_id FROM v_llm_secure_event_summary LIMIT {{limit}}"},
        )
        assert tested.status_code == 200

        flagged = client.post(f"/api/nlp/cache/{entry_id}/flag")
        assert flagged.status_code == 200
        assert flagged.json()["status"] == "flagged"

        updated = client.put(f"/api/nlp/cache/{entry_id}", json={"status": "active"})
        assert updated.status_code == 200
        assert updated.json()["entry"]["status"] == "active"

        deleted = client.delete(f"/api/nlp/cache/{entry_id}")
        assert deleted.status_code == 200

        # Regular user ('ct_analyst', role='user') gets 403 on Inactive Teachers,
        # but can access AI/NLP & Semantic Cache (saving as pending_review)
        _login(client, "ct_analyst", "ct123")
        assert client.post("/api/reports/teachers/inactive", json={"course_type_ids": ["CT-EXP"]}).status_code == 403

        analyst_res = client.post(
            "/api/nlp/query",
            json={"question": "Top 5 desks by events", "llm_endpoint": "http://mock.local/llm"},
        )
        assert analyst_res.status_code == 200
        pending_id = analyst_res.json()["cache_id"]
        assert pending_id is not None

        # Non-admin can view cache & suggest review, but gets 403 on edit/test/delete
        listed_user = client.get("/api/nlp/cache")
        assert listed_user.status_code == 200
        assert listed_user.json()["entries"][0]["status"] == "pending_review"

        suggested = client.post(f"/api/nlp/cache/{pending_id}/flag", json={"note": "Check desk filter"})
        assert suggested.status_code == 200
        assert suggested.json()["review_note"] == "Check desk filter"

        assert client.put(f"/api/nlp/cache/{pending_id}", json={"status": "active"}).status_code == 403
        assert client.post("/api/nlp/cache/test", json={"sql_template": "SELECT 1 FROM v_llm_secure_event_summary"}).status_code == 403
        assert client.delete(f"/api/nlp/cache/{pending_id}").status_code == 403

        # Power user can access Inactive Teachers
        from app.auth import register_user
        assert register_user("power_analyst", "power123", "1", role="power_user")
        _login(client, "power_analyst", "power123")
        assert client.post("/api/reports/teachers/inactive", json={"course_type_ids": ["CT-EXP"]}).status_code == 200


def test_semantic_cache_top_n_examples_passed_to_llm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app import nlp
    from app.semantic_cache import SQLiteSemanticCache

    cache_db = tmp_path / "semantic_cache_topn.db"
    cache = SQLiteSemanticCache(db_path=cache_db, embedder_mode="hash")
    set_semantic_cache(cache)

    id1 = cache.store(
        "show total courses by desk",
        "SELECT desk_id, COUNT(DISTINCT global_event_id) AS courses FROM v_llm_secure_event_summary GROUP BY 1",
        "courses_by_desk",
        schema_hash="h1",
        explanation="Counts distinct courses grouped by desk.",
        status="active",
    )
    id2 = cache.store(
        "list courses by desk and status",
        "SELECT desk_id, event_status, COUNT(DISTINCT global_event_id) AS courses FROM v_llm_secure_event_summary GROUP BY 1, 2",
        "courses_by_desk_status",
        schema_hash="h1",
        explanation="Counts distinct courses by desk and status.",
        status="active",
    )
    # Third entry that will fail _cache_match_covers_question for a shorter desk query or rank lower
    id3 = cache.store(
        "show total participants by apex",
        "SELECT apex_name, SUM(total_registered_participants) AS pax FROM v_llm_secure_event_summary GROUP BY 1",
        "pax_by_apex",
        schema_hash="h1",
        explanation="Sums registered participants per apex.",
        status="active",
    )
    assert id1 > 0 and id2 > 0 and id3 > 0

    top_examples = cache.lookup_top_n("courses by desk", schema_hash="h1", top_n=2)
    assert len(top_examples) == 2
    assert all(ex.sample_question and ex.sql and ex.explanation for ex in top_examples)
    # lookup_top_n must NOT increment hit_count
    assert all(e["hit_count"] == 0 for e in cache.list_entries())

    captured_prompts: list[str] = []

    async def fake_llm(prompt: str, endpoint: str, api_key: str | None, model: str | None, tenant_id: int | None = None):
        captured_prompts.append(prompt)
        return {
            "in_scope": True,
            "sql": "SELECT desk_id, COUNT(DISTINCT global_event_id) AS courses FROM v_llm_secure_event_summary GROUP BY 1",
            "intent": "courses_by_desk_custom",
            "explanation": "Counts distinct courses grouped by desk.",
            "answer": "Courses grouped by desk.",
        }

    monkeypatch.setattr(nlp, "_query_external_llm", fake_llm)
    monkeypatch.setattr(nlp, "compute_schema_hash", lambda _ctx: "h1")

    with TestClient(app) as client:
        _login(client, "admin", "admin123")
        resp = client.post(
            "/api/nlp/query",
            json={
                "question": "courses by desk",
                "llm_endpoint": "http://mock.local/llm",
                "force_refresh": True,
            },
        )
        assert resp.status_code == 200
        assert resp.json()["confidence_score"] is not None
        assert len(captured_prompts) == 1
        sent = captured_prompts[0]
        assert "Examples:" in sent
        assert "Example 1:" in sent
        assert "Example 2:" in sent
        assert "Utterance:" in sent
        assert "SQL:" in sent
        assert "Explanation:" in sent
        assert "User Question: courses by desk" in sent

        # When no matching examples exist, LLM is hit without Examples and confidence_score is None
        resp_no_ex = client.post(
            "/api/nlp/query",
            json={
                "question": "show participant age and gender by district",
                "llm_endpoint": "http://mock.local/llm",
            },
        )
        assert resp_no_ex.status_code == 200
        assert resp_no_ex.json()["confidence_score"] is None
        assert "Examples:" not in captured_prompts[-1]


def test_template_slot_alignment_preserves_normalized_iso_dates(tmp_path: Path):
    from app.semantic_cache import SQLiteSemanticCache

    cache = SQLiteSemanticCache(db_path=tmp_path / "cache_dates.db", embedder_mode="hash")
    cache.store(
        "Count unique teachers who taught the Happiness Program between April 2026 and September 2026",
        "SELECT COUNT(DISTINCT global_teacher_id) FROM v_llm_secure_teacher_performance WHERE course_name = 'Happiness Program' AND event_start_date >= '2026-04-01' AND event_start_date <= '2026-09-30'",
        "unique_teachers_course",
        schema_hash="h_dates",
        intent_template="count unique teachers who taught the {{course_name}} between {{date_from}} and {{date_to}}",
        sql_template="SELECT COUNT(DISTINCT global_teacher_id) FROM v_llm_secure_teacher_performance WHERE course_name = {{course_name}} AND event_start_date >= {{date_from}} AND event_start_date <= {{date_to}}",
        params={"course_name": "Happiness Program", "date_from": "2026-04-01", "date_to": "2026-09-30"},
        status="active",
    )

    hit = cache.lookup(
        "Count unique teachers who taught the Happiness Program between May 2026 and September 2026",
        schema_hash="h_dates",
        threshold=1.0,
    )
    assert hit is not None
    assert "'2026-05-01'" in hit.sql
    assert "'2026-09-30'" in hit.sql
    assert "'May 2026'" not in hit.sql
    assert "'Happiness Program'" in hit.sql

    from app.semantic_cache import normalize_question, _extract_slots_from_template

    _, p_dash = normalize_question("courses taught between April 2025 - Oct 2026")
    assert p_dash["date_from"] == "2025-04-01"
    assert p_dash["date_to"] == "2026-10-31"

    _, p_short = normalize_question("courses taught between March 26 - Dec 26")
    assert p_short["date_from"] == "2026-03-01"
    assert p_short["date_to"] == "2026-12-31"

    _, p_apos = normalize_question("courses taught between Apr '25 - Oct '26")
    assert p_apos["date_from"] == "2025-04-01"
    assert p_apos["date_to"] == "2026-10-31"

    _, p_exact = normalize_question("courses taught between 15 April 2026 to May 20, 2026")
    assert p_exact["date_from"] == "2026-04-15"
    assert p_exact["date_to"] == "2026-05-20"

    assert (
        _extract_slots_from_template(
            "courses between last month and today",
            "courses between {{date_from}} and {{date_to}}",
        )
        is None
    )

    # Explicit course_id=914 must NOT be swallowed into {{course_name}} by template alignment
    course_id_miss = cache.lookup(
        "Count unique teachers who taught the program with course_id=914 between May 2026 and September 2026",
        schema_hash="h_dates",
        threshold=0.70,
    )
    assert course_id_miss is None


def test_ip_monthly_apex_matrix_endpoint():
    with TestClient(app) as client:
        _login(client, "ct_analyst", "ct123")
        res = client.post(
            "/api/reports/desk/ip-monthly-matrix",
            json={"date_from": "2026-01-01", "date_to": "2026-12-31"},
        )
        assert res.status_code == 200
        body = res.json()
        assert len(body["months"]) == 12
        assert body["grand_total"]["apex_name"] == "Grand Total"
        assert body["grand_total"]["total_courses"] >= 0
        assert body["grand_total"]["total_pax"] >= 0
        assert body["grand_total"]["total_ip2_courses"] >= 0
        assert body["grand_total"]["total_ip2_pax"] >= 0
        for row in body["rows"]:
            for m in body["months"]:
                cell = row["by_month"][m["key"]]
                assert cell["combined_courses"] == cell["general_courses"] + cell["vacation_courses"]
                assert cell["combined_pax"] == cell["general_pax"] + cell["vacation_pax"]
            assert row["total_courses"] == sum(
                row["by_month"][m["key"]]["combined_courses"] for m in body["months"]
            )
            assert row["total_pax"] == sum(
                row["by_month"][m["key"]]["combined_pax"] for m in body["months"]
            )
            assert row["total_ip2_courses"] == sum(
                row["by_month"][m["key"]]["ip2_courses"] for m in body["months"]
            )
            assert row["total_ip2_pax"] == sum(
                row["by_month"][m["key"]]["ip2_pax"] for m in body["months"]
            )

        # HP-only user (desk 22, not Child & Teen desk 1) is forbidden
        from app.auth import register_user
        register_user("hp_matrix_user", "hp123", "22", role="user")
        _login(client, "hp_matrix_user", "hp123")
        denied = client.post(
            "/api/reports/desk/ip-monthly-matrix",
            json={"month_from": "2026-11", "month_to": "2026-12"},
        )
        assert denied.status_code == 403


def test_change_password_utility():
    from app.auth import register_user

    register_user("pwd_test_user", "oldpass123", "1", role="user")
    with TestClient(app) as client:
        _login(client, "pwd_test_user", "oldpass123")

        bad = client.post(
            "/api/auth/change-password",
            json={"current_password": "wrong", "new_password": "newpass123"},
        )
        assert bad.status_code == 400

        same = client.post(
            "/api/auth/change-password",
            json={"current_password": "oldpass123", "new_password": "oldpass123"},
        )
        assert same.status_code == 400

        ok = client.post(
            "/api/auth/change-password",
            json={"current_password": "oldpass123", "new_password": "newpass123"},
        )
        assert ok.status_code == 200
        assert ok.json()["status"] == "password_updated"

        assert client.post("/api/auth/login", json={"username": "pwd_test_user", "password": "oldpass123"}).status_code == 401
        _login(client, "pwd_test_user", "newpass123")
