"""End-to-end tests of the real Flask app (auth, RBAC, audit, OpenAPI) on isolated local storage.

The app is imported with MongoDB/Supabase disabled and LLM features off, and the
user store is redirected to a temporary file, so no production data or external
API is touched.
"""
import hashlib
import json
import os

import pytest

ADMIN = "rootadmin"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("app")
    os.environ.update({
        "MONGODB_URI": "", "SUPABASE_URL": "", "SUPABASE_KEY": "",
        "DISABLE_SENTIMENT": "1", "DISABLE_NEWS_AI": "1",
        "ADMIN_USERNAMES": ADMIN, "AUDIT_LOG_FILE": str(tmp / "audit.jsonl"),
        "RATE_LIMIT_ENABLED": "1", "PBKDF2_ITERATIONS": "20000", "RAG_LIVE_NEWS": "0",
    })
    import app as app_module
    db = app_module.db
    assert not db.use_mongodb and not db.use_supabase
    db.users_file = str(tmp / "users.json")
    db.portfolios_file = str(tmp / "portfolios.json")
    db.users, db.portfolios = {}, {}
    app_module.security.rate_limiter.reset()
    app_module.app.config["TESTING"] = True
    yield app_module.app.test_client(), app_module


def register(c, username, password="Secret123"):
    return c.post("/api/auth/register", json={"username": username, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_health_has_security_headers(client):
    c, _ = client
    r = c.get("/api/health")
    assert r.status_code == 200
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers.get("X-Request-ID")


def test_openapi_documents_roles(client):
    c, _ = client
    spec = c.get("/api/openapi.json").get_json()
    ops = {(p, m): op for p, item in spec["paths"].items() for m, op in item.items()}
    assert ops[("/api/backtest/{symbol}", "get")]["x-required-role"] == "analyst"
    assert ops[("/api/set-openai-key", "post")]["x-required-role"] == "admin"
    assert ops[("/api/admin/users/{username}/role", "post")]["x-required-role"] == "admin"
    assert "bearerAuth" in spec["components"]["securitySchemes"]
    assert len(ops) >= 50


def test_weak_password_rejected(client):
    c, _ = client
    r = register(c, "weakuser", "1234")
    assert r.status_code == 400 and r.get_json()["success"] is False


def test_register_gives_viewer_role_and_salted_hash(client):
    c, app_module = client
    r = register(c, "vera")
    body = r.get_json()
    assert r.status_code == 200 and body["role"] == "viewer" and body["session_token"]
    stored = next(u for u in app_module.db.users.values() if u["username"] == "vera")
    assert stored["password_hash"].startswith("pbkdf2_sha256$")
    assert "Secret123" not in json.dumps(app_module.db.users)


def test_rbac_on_real_routes(client):
    c, _ = client
    token = register(c, "vic").get_json()["session_token"]
    assert c.get("/api/backtest/HPG").status_code == 401
    assert c.get("/api/backtest/HPG", headers=bearer(token)).status_code == 403
    assert c.post("/api/set-openai-key", json={"api_key": "sk-x"}).status_code == 401
    assert c.post("/api/set-openai-key", json={"api_key": "sk-x"}, headers=bearer(token)).status_code == 403
    assert c.get("/api/admin/audit-log", headers=bearer(token)).status_code == 403


def test_admin_promotes_user_and_reads_audit(client):
    c, _ = client
    admin_token = register(c, ADMIN).get_json()["session_token"]
    user_token = register(c, "anna").get_json()["session_token"]
    r = c.post("/api/admin/users/anna/role", json={"role": "analyst"}, headers=bearer(admin_token))
    assert r.status_code == 200 and r.get_json()["role"] == "analyst"
    assert c.get("/api/auth/validate", headers=bearer(user_token)).get_json()["role"] == "analyst"
    assert c.post("/api/admin/users/anna/role", json={"role": "root"},
                  headers=bearer(admin_token)).status_code == 400
    users = c.get("/api/admin/users", headers=bearer(admin_token)).get_json()["users"]
    assert all("password_hash" not in u for u in users)
    log = c.get("/api/admin/audit-log?limit=200", headers=bearer(admin_token)).get_json()["entries"]
    actions = {e.get("action") for e in log}
    assert {"register", "set_role:anna:analyst"} <= actions
    assert any(e["decision"].startswith("denied") for e in log)
    dump = json.dumps(log)
    assert "Secret123" not in dump and admin_token not in dump


def test_logout_revokes_session(client):
    c, _ = client
    token = register(c, "lena").get_json()["session_token"]
    assert c.get("/api/auth/validate", headers=bearer(token)).get_json()["valid"] is True
    assert c.post("/api/auth/logout", headers=bearer(token)).status_code == 200
    assert c.get("/api/auth/validate", headers=bearer(token)).get_json()["valid"] is False


def test_legacy_sha256_user_is_upgraded_on_login(client):
    c, app_module = client
    db = app_module.db
    db.users["legacy01"] = {"id": "legacy01", "username": "olduser",
                            "password_hash": hashlib.sha256(b"oldpass99").hexdigest(),
                            "display_name": "Old", "created_at": "", "last_login": ""}
    assert c.post("/api/auth/login", json={"username": "olduser", "password": "wrong"}).status_code == 401
    r = c.post("/api/auth/login", json={"username": "olduser", "password": "oldpass99"})
    assert r.status_code == 200
    assert db.users["legacy01"]["password_hash"].startswith("pbkdf2_sha256$")


def test_login_bruteforce_limited(client):
    c, app_module = client
    app_module.security.rate_limiter.reset()
    codes = [c.post("/api/auth/login", json={"username": "x", "password": "y"}).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    app_module.security.rate_limiter.reset()


def test_invalid_symbol_rejected_before_handler(client):
    c, _ = client
    assert c.get("/api/supertrend/BAD$SYM").status_code == 400


@pytest.fixture
def no_llm(client, monkeypatch):
    """The chatbot must never call the external LLM from the test suite."""
    _, app_module = client
    monkeypatch.setattr(app_module, "CHATGPT_AVAILABLE", False)


def test_chatbot_without_llm_returns_cited_sources(client, no_llm):
    c, app_module = client
    app_module.security.rate_limiter.reset()
    r = c.post("/api/chatbot/ask", json={"message": "Vùng vàng có phải tín hiệu mua không?"})
    body = r.get_json()
    assert r.status_code == 200 and body["fallback"] is True
    assert body["sources"] and body["sources"][0]["id"] == 1
    assert body["sources"][0]["kind"] == "knowledge" and "[1]" in body["reply"]


def test_chatbot_retrieval_respects_roles(client, no_llm):
    c, app_module = client
    app_module.security.rate_limiter.reset()
    q = {"message": "Hướng dẫn analyst đọc khuyến nghị hợp nhất khi mô-đun thiếu dữ liệu"}

    def restricted(resp):
        return [s for s in resp.get_json()["sources"] if "dành cho analyst" in s["title"]]

    assert restricted(c.post("/api/chatbot/ask", json=q)) == []
    viewer = register(c, "rita").get_json()["session_token"]
    assert restricted(c.post("/api/chatbot/ask", json=q, headers=bearer(viewer))) == []
    admin = (register(c, ADMIN).get_json().get("session_token")
             or c.post("/api/auth/login", json={"username": ADMIN, "password": "Secret123"}).get_json()["session_token"])
    assert c.post("/api/admin/users/rita/role", json={"role": "analyst"},
                  headers=bearer(admin)).status_code == 200
    assert restricted(c.post("/api/chatbot/ask", json=q, headers=bearer(viewer)))
    app_module.security.rate_limiter.reset()
