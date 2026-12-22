"""Unit tests for security.py: hashing, password policy, roles, rate limiter, audit log."""
import hashlib
import json

import pytest

import security
from security import (AuditLogger, RateLimiter, bucket_for_path, effective_role, hash_password,
                      is_legacy_hash, role_allows, validate_new_password, verify_password)


# --- password hashing -------------------------------------------------------

def test_hash_format_and_unique_salt():
    h1 = hash_password("Secret123", iterations=1000)
    h2 = hash_password("Secret123", iterations=1000)
    assert h1.startswith("pbkdf2_sha256$1000$")
    assert h1 != h2, "each hash must use a fresh random salt"
    assert len(h1.split("$")) == 4


def test_verify_correct_and_wrong_password():
    h = hash_password("Secret123", iterations=1000)
    assert verify_password("Secret123", h)[0] is True
    assert verify_password("secret123", h)[0] is False
    assert verify_password("", h)[0] is False


def test_tampered_hash_is_rejected():
    h = hash_password("Secret123", iterations=1000)
    algo, it, salt, digest = h.split("$")
    tampered = "$".join([algo, it, salt, ("0" if digest[0] != "0" else "1") + digest[1:]])
    assert verify_password("Secret123", tampered) == (False, False)
    assert verify_password("Secret123", "md5$1$x$y") == (False, False)
    assert verify_password("Secret123", "garbage") == (False, False)


def test_legacy_sha256_hash_verifies_and_requests_upgrade():
    legacy = hashlib.sha256(b"1234").hexdigest()
    assert is_legacy_hash(legacy)
    assert verify_password("1234", legacy) == (True, True)
    assert verify_password("12345", legacy) == (False, False)


def test_low_iteration_hash_requests_upgrade(monkeypatch):
    h = hash_password("Secret123", iterations=1000)
    monkeypatch.setattr(security, "PBKDF2_ITERATIONS", 5000)
    assert verify_password("Secret123", h) == (True, True)


@pytest.mark.parametrize("pw,ok", [("short1", False), ("onlyletters", False), ("12345678", False),
                                   ("Secret123", True), ("abcdefg8", True)])
def test_password_policy(pw, ok):
    assert (validate_new_password(pw) is None) is ok


# --- roles --------------------------------------------------------------------

def test_role_hierarchy():
    assert role_allows("admin", "analyst")
    assert role_allows("analyst", "analyst")
    assert not role_allows("viewer", "analyst")
    assert not role_allows(None, "viewer")


def test_effective_role_defaults_and_bootstrap_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAMES", "boss, ops")
    monkeypatch.delenv("DEFAULT_USER_ROLE", raising=False)
    assert effective_role({"username": "boss", "role": "viewer"}) == "admin"
    assert effective_role({"username": "alice"}) == "viewer"
    assert effective_role({"username": "bob", "role": "analyst"}) == "analyst"
    assert effective_role({"username": "eve", "role": "superuser"}) == "viewer"
    assert effective_role(None) is None


# --- rate limiter ---------------------------------------------------------------

def test_rate_limiter_sliding_window():
    now = [0.0]
    rl = RateLimiter(limits={"auth": (3, 60)}, clock=lambda: now[0])
    assert [rl.check("ip:1", "auth")[0] for _ in range(3)] == [True, True, True]
    allowed, remaining, retry = rl.check("ip:1", "auth")
    assert allowed is False and remaining == 0 and 1 <= retry <= 61
    assert rl.check("ip:2", "auth")[0] is True, "limits are per client"
    now[0] = 61.0
    assert rl.check("ip:1", "auth")[0] is True, "window slides"


def test_rate_limit_env_override(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_HEAVY", "2/30")
    assert RateLimiter().limits["heavy"] == (2, 30)
    monkeypatch.setenv("RATE_LIMIT_HEAVY", "nonsense")
    assert RateLimiter().limits["heavy"] == security.DEFAULT_RATE_LIMITS["heavy"]


@pytest.mark.parametrize("path,bucket", [
    ("/api/auth/login", "auth"), ("/api/backtest/HPG", "heavy"), ("/api/chatbot/ask", "ai"),
    ("/api/admin/users", "admin"), ("/api/set-openai-key", "admin"), ("/api/analyze/VCB", "default"),
    ("/", None), ("/static/app.js", None)])
def test_bucket_mapping(path, bucket):
    assert bucket_for_path(path) == bucket


# --- audit log ------------------------------------------------------------------

def test_audit_log_scrubs_secrets_and_tails(tmp_path):
    log = AuditLogger(path=str(tmp_path / "audit.jsonl"))
    params = AuditLogger.scrub_params({"symbol": "VCB", "api_key": "sk-123", "session_token": "t", "password": "x"})
    assert params == {"symbol": "VCB", "api_key": "[redacted]", "session_token": "[redacted]", "password": "[redacted]"}
    for i in range(5):
        log.record(action=f"a{i}", params=params)
    tail = log.tail(3)
    assert [e["action"] for e in tail] == ["a2", "a3", "a4"]
    raw = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "sk-123" not in raw
    assert all("ts" in json.loads(line) for line in raw.splitlines())
    log.close()
