from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _client(tmp_path, password):
    return TestClient(create_app(Settings(SQLITE_PATH=str(tmp_path / "r.db"), OFFICER_PASSWORD=password)))


def test_reports_locked_until_officer_signs_in(tmp_path):
    client = _client(tmp_path, "a-long-test-password")
    assert client.get("/api/reports").status_code == 401
    assert client.post("/api/reports/reset").status_code == 401
    assert client.post("/api/officer/login", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/officer/login", json={"password": "a-long-test-password"}).status_code == 200
    assert client.get("/api/reports").status_code == 200
    client.post("/api/officer/logout")
    assert client.get("/api/reports").status_code == 401
    assert client.get("/officer").status_code == 200


def test_no_password_stays_locked(tmp_path):
    client = _client(tmp_path, "")
    assert client.post("/api/officer/login", json={"password": ""}).status_code == 503
    assert client.get("/api/reports").status_code == 401


def test_short_password_explains_itself(tmp_path):
    client = _client(tmp_path, "officer1")
    resp = client.post("/api/officer/login", json={"password": "officer1"})
    assert resp.status_code == 503
    assert "too short" in resp.json()["error"]["message"]


def test_stray_spaces_in_password_are_ignored(tmp_path):
    client = _client(tmp_path, " officer1234 ")
    assert client.post("/api/officer/login", json={"password": "officer1234 "}).status_code == 200
