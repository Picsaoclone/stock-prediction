"""Integration tests of SecurityManager inside a Flask app (RBAC, 401/403/429, headers, audit)."""
import json

import pytest
from flask import Flask, jsonify

from security import AuditLogger, RateLimiter, SecurityManager

USERS = {
    "tok-viewer": {"id": "u1", "username": "vera", "role": "viewer"},
    "tok-analyst": {"id": "u2", "username": "anna", "role": "analyst"},
    "tok-admin": {"id": "u3", "username": "adam", "role": "admin"},
}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("FORCE_HTTPS", raising=False)
    monkeypatch.delenv("ADMIN_USERNAMES", raising=False)
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "1")
    app = Flask(__name__)
    audit = AuditLogger(path=str(tmp_path / "audit.jsonl"))
    limiter = RateLimiter(limits={"auth": (3, 60), "heavy": (2, 60), "default": (1000, 60)})
    sec = SecurityManager(app, resolve_user=USERS.get, rate_limiter=limiter, audit_logger=audit)

    @app.route("/api/public/<symbol>")
    def public(symbol):
        return jsonify(ok=True, symbol=symbol)

    @app.route("/api/backtest/<symbol>")
    @sec.require_role("analyst")
    def backtest(symbol):
        return jsonify(ok=True)

    @app.route("/api/admin/thing", methods=["POST"])
    @sec.require_role("admin")
    def admin_thing():
        return jsonify(ok=True)

    @app.route("/api/auth/login", methods=["POST"])
    def login():
        return jsonify(ok=False), 401

    yield app.test_client(), audit
    audit.close()


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_rbac_matrix(env):
    client, _ = env
    assert client.get("/api/backtest/HPG").status_code == 401
    assert client.get("/api/backtest/HPG", headers=auth("tok-viewer")).status_code == 403
    assert client.get("/api/backtest/HPG", headers=auth("tok-analyst")).status_code == 200
    assert client.post("/api/admin/thing", headers=auth("tok-analyst")).status_code == 403
    assert client.post("/api/admin/thing", headers=auth("tok-admin")).status_code == 200
    assert client.get("/api/backtest/HPG", headers=auth("tok-forged")).status_code == 401


def test_forbidden_response_names_required_role(env):
    client, _ = env
    body = client.get("/api/backtest/HPG", headers=auth("tok-viewer")).get_json()
    assert body["required_role"] == "analyst" and body["your_role"] == "viewer"


def test_login_bruteforce_is_rate_limited(env):
    client, _ = env
    codes = [client.post("/api/auth/login").status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]
    resp = client.post("/api/auth/login")
    assert resp.status_code == 429 and int(resp.headers["Retry-After"]) >= 1


def test_rate_limit_keys_by_user_not_ip(env):
    client, _ = env
    for _ in range(2):
        assert client.get("/api/backtest/HPG", headers=auth("tok-analyst")).status_code == 200
    assert client.get("/api/backtest/HPG", headers=auth("tok-analyst")).status_code == 429
    assert client.get("/api/backtest/HPG", headers=auth("tok-admin")).status_code == 200


def test_invalid_symbol_rejected(env):
    client, _ = env
    assert client.get("/api/public/VCB").status_code == 200
    assert client.get("/api/public/vcb").status_code == 200
    assert client.get("/api/public/V'%3BDROP").status_code == 400
    assert client.get("/api/public/" + "A" * 20).status_code == 400


def test_security_headers_and_request_id(env):
    client, _ = env
    resp = client.get("/api/public/VCB", headers={"X-Request-ID": "abc123"})
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["X-Request-ID"] == "abc123"
    assert "Strict-Transport-Security" not in resp.headers
    https = client.get("/api/public/VCB", headers={"X-Forwarded-Proto": "https"})
    assert "max-age" in https.headers["Strict-Transport-Security"]


def test_force_https_redirect(env, monkeypatch):
    client, _ = env
    monkeypatch.setenv("FORCE_HTTPS", "1")
    resp = client.get("/api/public/VCB")
    assert resp.status_code == 301 and resp.headers["Location"].startswith("https://")


def test_audit_records_denials_without_secrets(env):
    client, audit = env
    client.get("/api/backtest/HPG?token=SECRET", headers=auth("tok-viewer"))
    client.post("/api/admin/thing", headers=auth("tok-admin"))
    entries = audit.tail(10)
    denied = [e for e in entries if e["path"] == "/api/backtest/HPG"][0]
    assert denied["decision"] == "denied:role<analyst"
    assert denied["status"] == 403 and denied["user_id"] == "u1" and denied["role"] == "viewer"
    assert denied["params"] == {"token": "[redacted]"}
    admin = [e for e in entries if e["path"] == "/api/admin/thing"][0]
    assert admin["decision"] == "allowed" and admin["status"] == 200
    assert "SECRET" not in json.dumps(entries)
    assert "tok-" not in json.dumps(entries), "bearer tokens must never be logged"
