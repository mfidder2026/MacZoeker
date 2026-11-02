"""Unit-tests voor de inlog op de instellingen en wat er publiek zichtbaar is (zonder MongoDB)."""
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "maczoeker_unittest")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402

PASSWORD = "test-wachtwoord"
ADDRESS = "geheim@example.com"
PROTECTED = [("get", "/api/settings"), ("put", "/api/settings"), ("post", "/api/email/test")]


class _Cursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, *_args):
        return self

    async def to_list(self, _limit):
        return self.docs


class _Coll:
    def __init__(self, *docs):
        self.docs = list(docs)

    def _matches(self, doc, query):
        for key, want in query.items():
            if isinstance(want, dict):
                if doc.get(key) not in want["$in"]:
                    return False
            elif doc.get(key) != want:
                return False
        return True

    def _select(self, query, projection):
        hidden = {k for k, v in (projection or {}).items() if v == 0}
        return [{k: v for k, v in d.items() if k not in hidden}
                for d in self.docs if self._matches(d, query)]

    async def find_one(self, query, projection=None, sort=None):
        found = self._select(query, projection)
        return found[0] if found else None

    def find(self, query, projection=None):
        return _Cursor(self._select(query, projection))

    async def update_one(self, *_args, **_kwargs):
        return None


class _DB:
    def __init__(self):
        self.settings = _Coll({"id": "global", "recipient_email": ADDRESS,
                               "smtp_host": "smtp.example.com", "smtp_password": "smtp-geheim"})
        self.scan_runs = _Coll({"id": "run-1", "status": "voltooid", "started_at": "2026-11-01T08:00:00+00:00",
                                "stats": {}, "log": [], "mail_sent": True,
                                "mail_reason": f"Verzonden naar {ADDRESS}."})
        self.email_reports = _Coll({"id": "rep-1", "run_id": "run-1", "subject": "Rapport", "html": "<p>x</p>",
                                    "created_at": "2026-11-01T08:00:00+00:00", "recipient": ADDRESS, "sent": True,
                                    "send_reason": f"Verzonden naar {ADDRESS}."})
        self.listings = _Coll()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    monkeypatch.setattr(server, "db", _DB())
    server._login_failures.clear()
    return TestClient(server.app)  # zonder 'with' → geen startup-hooks/MongoDB


def _auth(client):
    token = client.post("/api/auth/login", json={"password": PASSWORD}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("method,path", PROTECTED)
def test_protected_routes_refuse_anonymous(client, method, path):
    assert client.request(method, path, json={}).status_code == 401


@pytest.mark.parametrize("method,path", PROTECTED)
def test_protected_routes_closed_without_admin_password(client, monkeypatch, method, path):
    headers = _auth(client)
    monkeypatch.delenv("ADMIN_PASSWORD")
    assert client.request(method, path, json={}, headers=headers).status_code == 503


def test_login_unavailable_without_admin_password(client, monkeypatch):
    monkeypatch.delenv("ADMIN_PASSWORD")
    assert client.post("/api/auth/login", json={"password": ""}).status_code == 503


def test_login_and_read_settings_with_masked_password(client):
    r = client.get("/api/settings", headers=_auth(client))
    assert r.status_code == 200
    assert r.json()["recipient_email"] == ADDRESS
    assert r.json()["smtp_password"] == ""
    assert r.json()["smtp_password_set"] is True


def test_wrong_password_rejected(client):
    assert client.post("/api/auth/login", json={"password": "fout"}).status_code == 401


def test_login_rate_limited_even_for_correct_password(client):
    for _ in range(server.LOGIN_MAX_FAILURES):
        assert client.post("/api/auth/login", json={"password": "fout"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": "fout"}).status_code == 429
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 429


@pytest.mark.parametrize("header", [
    "Bearer ",
    "Bearer onzin",
    "Bearer 99999999999.vervalst",
    "Bearer 99999999999.",
    "Basic test-wachtwoord",
    f"Bearer {PASSWORD}",
])
def test_invalid_tokens_rejected(client, header):
    assert client.get("/api/settings", headers={"Authorization": header}).status_code == 401


def test_tampered_expiry_rejected(client):
    token = _auth(client)["Authorization"].removeprefix("Bearer ")
    _, signature = token.split(".")
    forged = {"Authorization": f"Bearer 99999999999.{signature}"}
    assert client.get("/api/settings", headers=forged).status_code == 401


def test_expired_token_rejected(client, monkeypatch):
    monkeypatch.setattr(server, "SESSION_TTL_SECONDS", -1)
    assert client.get("/api/settings", headers=_auth(client)).status_code == 401


def test_changing_password_ends_sessions(client, monkeypatch):
    headers = _auth(client)
    monkeypatch.setenv("ADMIN_PASSWORD", "nieuw-wachtwoord")
    assert client.get("/api/settings", headers=headers).status_code == 401


@pytest.mark.parametrize("path", [
    "/api/latest", "/api/scan/runs", "/api/scan/current", "/api/scan/runs/run-1",
    "/api/reports/latest", "/api/reports/rep-1", "/api/reference-prices",
])
def test_public_routes_open_and_without_address(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert ADDRESS not in r.text
    assert "smtp-geheim" not in r.text


def test_public_run_keeps_mail_status(client):
    assert client.get("/api/scan/runs").json()[0]["mail_sent"] is True


def test_cors_allows_authorization_header(client):
    r = client.options("/api/settings", headers={"Origin": "http://localhost:3000",
                                                 "Access-Control-Request-Method": "GET",
                                                 "Access-Control-Request-Headers": "authorization"})
    assert r.status_code == 200
