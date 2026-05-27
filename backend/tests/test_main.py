"""
Tests for muscu-app FastAPI backend.
Run with: cd backend && python -m pytest tests/ -v
"""
import os
import pytest
import tempfile


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test.db"
    os.environ["MUSCU_API_KEY"] = "test-key"
    os.environ["MUSCU_DB_PATH"] = str(db_file)

    # Force re-import so module picks up new env vars
    import importlib
    import sys
    for key in list(sys.modules.keys()):
        if key == "main":
            del sys.modules[key]

    import main as app_module
    app_module.init_db()

    from fastapi.testclient import TestClient
    with TestClient(app_module.app) as c:
        yield c


HEADERS = {"X-API-Key": "test-key"}


@pytest.fixture()
def auth_headers():
    return HEADERS


class TestAuth:
    def test_api_requires_key(self, client):
        r = client.get("/api/sessions")
        assert r.status_code == 401

    def test_api_wrong_key(self, client):
        r = client.get("/api/sessions", headers={"X-API-Key": "wrong"})
        assert r.status_code == 401

    def test_api_valid_key(self, client):
        r = client.get("/api/sessions", headers=HEADERS)
        assert r.status_code == 200

    def test_config_no_auth_required(self, client):
        """GET /config must not require auth (fetched before API_KEY is known)."""
        r = client.get("/config")
        assert r.status_code == 200
        assert "api_key" in r.json()


class TestSessions:
    def test_list_empty(self, client):
        r = client.get("/api/sessions", headers=HEADERS)
        body = r.json()
        assert body["data"] == []
        assert body["total"] == 0

    def test_create_and_list(self, client):
        r = client.post("/api/sessions", headers=HEADERS,
                        json={"date": "2024-01-15", "notes": "Test", "tags": ["push"]})
        assert r.status_code == 200
        session_id = r.json()["id"]

        sessions = client.get("/api/sessions", headers=HEADERS).json()["data"]
        assert len(sessions) == 1
        assert sessions[0]["id"] == session_id
        assert sessions[0]["date"] == "2024-01-15"
        assert "push" in sessions[0]["tags"]

    def test_exercise_count_in_sessions(self, client):
        r = client.post("/api/sessions", headers=HEADERS,
                        json={"date": "2024-01-15", "notes": "", "tags": []})
        sid = r.json()["id"]
        client.post(f"/api/sessions/{sid}/logs", headers=HEADERS,
                    json={"exercise": "Squat", "sets": [{"reps": 5, "weight": 100}]})
        client.post(f"/api/sessions/{sid}/logs", headers=HEADERS,
                    json={"exercise": "Bench", "sets": [{"reps": 5, "weight": 80}]})

        sessions = client.get("/api/sessions", headers=HEADERS).json()["data"]
        assert sessions[0]["exercise_count"] == 2

    def test_delete_session(self, client):
        r = client.post("/api/sessions", headers=HEADERS,
                        json={"date": "2024-01-15", "notes": "", "tags": []})
        sid = r.json()["id"]
        client.delete(f"/api/sessions/{sid}", headers=HEADERS)
        body = client.get("/api/sessions", headers=HEADERS).json()
        assert body["data"] == []

    def test_tag_filter(self, client):
        client.post("/api/sessions", headers=HEADERS,
                    json={"date": "2024-01-15", "notes": "", "tags": ["push"]})
        client.post("/api/sessions", headers=HEADERS,
                    json={"date": "2024-01-16", "notes": "", "tags": ["pull"]})

        push = client.get("/api/sessions?tag=push", headers=HEADERS).json()["data"]
        assert len(push) == 1
        assert "push" in push[0]["tags"]

    def test_sessions_pagination(self, client, auth_headers):
        for i in range(1, 4):
            client.post("/api/sessions", headers=auth_headers,
                        json={"date": f"2024-01-{i:02d}", "notes": "", "tags": []})

        body = client.get("/api/sessions?limit=2", headers=auth_headers).json()
        assert body["total"] == 3
        assert len(body["data"]) == 2
        assert body["limit"] == 2
        assert body["offset"] == 0

    def test_sessions_offset(self, client, auth_headers):
        for i in range(1, 4):
            client.post("/api/sessions", headers=auth_headers,
                        json={"date": f"2024-01-{i:02d}", "notes": "", "tags": []})

        body = client.get("/api/sessions?offset=2", headers=auth_headers).json()
        assert body["total"] == 3
        assert len(body["data"]) == 1


class TestLogs:
    def _create_session(self, client):
        r = client.post("/api/sessions", headers=HEADERS,
                        json={"date": "2024-01-15", "notes": "", "tags": []})
        return r.json()["id"]

    def test_log_exercise(self, client):
        sid = self._create_session(client)
        r = client.post(f"/api/sessions/{sid}/logs", headers=HEADERS,
                        json={"exercise": "Deadlift", "sets": [{"reps": 3, "weight": 150}]})
        assert r.status_code == 200

        logs = client.get(f"/api/sessions/{sid}/logs", headers=HEADERS).json()
        assert len(logs) == 1
        assert logs[0]["exercise"] == "Deadlift"

    def test_delete_log(self, client):
        sid = self._create_session(client)
        client.post(f"/api/sessions/{sid}/logs", headers=HEADERS,
                    json={"exercise": "Squat", "sets": [{"reps": 5, "weight": 100}]})
        logs = client.get(f"/api/sessions/{sid}/logs", headers=HEADERS).json()
        lid = logs[0]["id"]
        client.delete(f"/api/logs/{lid}", headers=HEADERS)
        logs_after = client.get(f"/api/sessions/{sid}/logs", headers=HEADERS).json()
        assert logs_after == []


class TestExercises:
    def test_exercises_list(self, client):
        client.post("/api/sessions", headers=HEADERS,
                    json={"date": "2024-01-15", "notes": "", "tags": []})
        sessions = client.get("/api/sessions", headers=HEADERS).json()["data"]
        sid = sessions[0]["id"]
        client.post(f"/api/sessions/{sid}/logs", headers=HEADERS,
                    json={"exercise": "OHP", "sets": [{"reps": 5, "weight": 50}]})

        exercises = client.get("/api/exercises", headers=HEADERS).json()
        assert "OHP" in exercises

    def test_frequent_exercises(self, client):
        r = client.get("/api/exercises/frequent", headers=HEADERS)
        assert r.status_code == 200
        assert isinstance(r.json(), list)


class TestSessionById:
    def test_get_session_ok(self, client):
        r = client.post("/api/sessions", headers=HEADERS,
                        json={"date": "2024-03-10", "notes": "leg day", "tags": ["legs"]})
        sid = r.json()["id"]
        r2 = client.get(f"/api/sessions/{sid}", headers=HEADERS)
        assert r2.status_code == 200
        body = r2.json()
        assert body["id"] == sid
        assert body["date"] == "2024-03-10"
        assert body["notes"] == "leg day"
        assert "legs" in body["tags"]

    def test_get_session_not_found(self, client):
        r = client.get("/api/sessions/9999", headers=HEADERS)
        assert r.status_code == 404

    def test_get_session_exercise_count(self, client):
        r = client.post("/api/sessions", headers=HEADERS,
                        json={"date": "2024-03-10", "notes": "", "tags": []})
        sid = r.json()["id"]
        client.post(f"/api/sessions/{sid}/logs", headers=HEADERS,
                    json={"exercise": "Squat", "sets": [{"reps": 5, "weight": 100}]})
        client.post(f"/api/sessions/{sid}/logs", headers=HEADERS,
                    json={"exercise": "RDL", "sets": [{"reps": 8, "weight": 80}]})
        body = client.get(f"/api/sessions/{sid}", headers=HEADERS).json()
        assert body["exercise_count"] == 2


class TestSessionPatch:
    def test_patch_session(self, client):
        r = client.post("/api/sessions", headers=HEADERS,
                        json={"date": "2024-02-01", "notes": "original", "tags": ["push"]})
        sid = r.json()["id"]
        patch = client.patch(f"/api/sessions/{sid}", headers=HEADERS,
                             json={"date": "2024-02-02", "notes": "updated", "tags": ["pull"]})
        assert patch.status_code == 200

        s = client.get(f"/api/sessions/{sid}", headers=HEADERS).json()
        assert s["date"] == "2024-02-02"
        assert s["notes"] == "updated"
        assert "pull" in s["tags"]
        assert "push" not in s["tags"]


class TestCascadeDelete:
    def test_delete_session_removes_logs(self, client):
        r = client.post("/api/sessions", headers=HEADERS,
                        json={"date": "2024-04-01", "notes": "", "tags": []})
        sid = r.json()["id"]
        client.post(f"/api/sessions/{sid}/logs", headers=HEADERS,
                    json={"exercise": "Bench", "sets": [{"reps": 5, "weight": 80}]})
        logs_before = client.get(f"/api/sessions/{sid}/logs", headers=HEADERS).json()
        assert len(logs_before) == 1

        client.delete(f"/api/sessions/{sid}", headers=HEADERS)
        # Session is gone
        assert client.get(f"/api/sessions/{sid}", headers=HEADERS).status_code == 404
        # Logs are gone (foreign key cascade)
        logs_after = client.get(f"/api/sessions/{sid}/logs", headers=HEADERS).json()
        assert logs_after == []


class TestTags:
    def test_tags_list(self, client):
        client.post("/api/sessions", headers=HEADERS,
                    json={"date": "2024-01-01", "notes": "", "tags": ["push", "chest"]})
        client.post("/api/sessions", headers=HEADERS,
                    json={"date": "2024-01-02", "notes": "", "tags": ["pull"]})
        tags = client.get("/api/tags", headers=HEADERS).json()
        assert sorted(tags) == ["chest", "pull", "push"]

    def test_tags_deduplicated(self, client):
        client.post("/api/sessions", headers=HEADERS,
                    json={"date": "2024-01-01", "notes": "", "tags": ["push"]})
        client.post("/api/sessions", headers=HEADERS,
                    json={"date": "2024-01-02", "notes": "", "tags": ["push"]})
        tags = client.get("/api/tags", headers=HEADERS).json()
        assert tags.count("push") == 1


class TestProgress:
    def _setup(self, client):
        r = client.post("/api/sessions", headers=HEADERS,
                        json={"date": "2024-01-10", "notes": "", "tags": []})
        sid = r.json()["id"]
        client.post(f"/api/sessions/{sid}/logs", headers=HEADERS,
                    json={"exercise": "Squat", "sets": [
                        {"reps": 5, "weight": 100},
                        {"reps": 5, "weight": 105},
                    ]})
        return sid

    def test_progress_returns_sets(self, client):
        self._setup(client)
        body = client.get("/api/progress/Squat", headers=HEADERS).json()
        assert body["total"] == 2
        assert len(body["data"]) == 2
        assert body["data"][0]["weight"] == 100.0

    def test_progress_case_insensitive(self, client):
        self._setup(client)
        body = client.get("/api/progress/squat", headers=HEADERS).json()
        assert body["total"] == 2

    def test_progress_pagination(self, client):
        self._setup(client)
        body = client.get("/api/progress/Squat?limit=1", headers=HEADERS).json()
        assert body["total"] == 2
        assert len(body["data"]) == 1

    def test_progress_unknown_exercise(self, client):
        body = client.get("/api/progress/Unknown", headers=HEADERS).json()
        assert body["total"] == 0
        assert body["data"] == []
