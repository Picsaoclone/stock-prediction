"""
Security layer for the Flask API.

Provides, in one place:
  * salted PBKDF2-HMAC-SHA256 password hashing (with transparent upgrade of
    legacy unsalted SHA-256 hashes on the next successful login);
  * role-based access control (viewer < analyst < admin) via decorators;
  * an in-memory sliding-window rate limiter keyed by client and route bucket;
  * a JSON-lines audit log (identity, action, decision, status, latency) that
    never stores secrets, passwords, tokens or request bodies;
  * security response headers, request IDs and optional HTTPS enforcement;
  * validation of the ``<symbol>`` path parameter.

Everything is configured through environment variables so that no secret or
policy value has to live in source code:

  ADMIN_USERNAMES      comma-separated usernames that are always admin
  DEFAULT_USER_ROLE    role given to new accounts (default: viewer)
  RATE_LIMIT_ENABLED   0/1 (default 1)
  RATE_LIMIT_<BUCKET>  "<requests>/<seconds>", e.g. RATE_LIMIT_AUTH=10/60
  AUDIT_LOG_FILE       path of the JSON-lines audit log
  AUDIT_ALL_REQUESTS   0/1 - also log successful read-only requests
  FORCE_HTTPS          0/1 - redirect http -> https (honours X-Forwarded-Proto)
  SESSION_TTL_HOURS    lifetime of in-memory sessions (default 24)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from functools import wraps
from logging.handlers import RotatingFileHandler
from typing import Callable, Dict, Optional, Tuple

# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

PBKDF2_ALGORITHM = "pbkdf2_sha256"
PBKDF2_ITERATIONS = int(os.environ.get("PBKDF2_ITERATIONS", "600000"))  # OWASP Password Storage Cheat Sheet
_LEGACY_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

MIN_PASSWORD_LENGTH = 8


def hash_password(password: str, *, iterations: int = None, salt: str = None) -> str:
    """Return ``pbkdf2_sha256$<iterations>$<salt>$<hex digest>``."""
    if not isinstance(password, str) or not password:
        raise ValueError("password must be a non-empty string")
    iterations = int(iterations or PBKDF2_ITERATIONS)
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"{PBKDF2_ALGORITHM}${iterations}${salt}${digest.hex()}"


def is_legacy_hash(stored: str) -> bool:
    return bool(stored) and bool(_LEGACY_SHA256_RE.match(stored))


def verify_password(password: str, stored: str) -> Tuple[bool, bool]:
    """Check ``password`` against ``stored``.

    Returns ``(ok, needs_upgrade)``. ``needs_upgrade`` is True when the stored
    value is a legacy unsalted SHA-256 hash (or uses fewer iterations than the
    current policy) and should be replaced by ``hash_password(password)``.
    """
    if not stored or not isinstance(password, str):
        return False, False

    if is_legacy_hash(stored):
        candidate = hashlib.sha256(password.encode("utf-8")).hexdigest()
        ok = hmac.compare_digest(candidate, stored)
        return ok, ok

    try:
        algorithm, iterations_s, salt, digest_hex = stored.split("$", 3)
        iterations = int(iterations_s)
    except ValueError:
        return False, False
    if algorithm != PBKDF2_ALGORITHM:
        return False, False

    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    ok = hmac.compare_digest(candidate.hex(), digest_hex)
    return ok, ok and iterations < PBKDF2_ITERATIONS


def validate_new_password(password: str) -> Optional[str]:
    """Return an error message, or None if the password meets the policy."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        return f"Mật khẩu phải có ít nhất {MIN_PASSWORD_LENGTH} ký tự"
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Mật khẩu phải có cả chữ và số"
    return None


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------

ROLE_VIEWER = "viewer"
ROLE_ANALYST = "analyst"
ROLE_ADMIN = "admin"
ROLE_LEVELS = {ROLE_VIEWER: 1, ROLE_ANALYST: 2, ROLE_ADMIN: 3}
VALID_ROLES = tuple(ROLE_LEVELS)


def default_role() -> str:
    role = os.environ.get("DEFAULT_USER_ROLE", ROLE_VIEWER).strip().lower()
    return role if role in ROLE_LEVELS else ROLE_VIEWER


def admin_usernames() -> set:
    raw = os.environ.get("ADMIN_USERNAMES", "")
    return {u.strip().lower() for u in raw.split(",") if u.strip()}


def effective_role(user: Optional[dict]) -> Optional[str]:
    """Role of a user record; ADMIN_USERNAMES always wins (bootstrap admin)."""
    if not user:
        return None
    username = str(user.get("username", "")).lower()
    if username and username in admin_usernames():
        return ROLE_ADMIN
    role = str(user.get("role") or "").lower()
    return role if role in ROLE_LEVELS else default_role()


def role_allows(role: Optional[str], minimum: str) -> bool:
    return ROLE_LEVELS.get(role or "", 0) >= ROLE_LEVELS[minimum]


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

# Default policies: (max requests, window seconds)
DEFAULT_RATE_LIMITS: Dict[str, Tuple[int, int]] = {
    "auth": (10, 60),       # login / register: brute-force protection
    "admin": (30, 60),
    "ai": (20, 60),         # chatbot, sentiment, news impact, ML (external LLM cost)
    "heavy": (6, 60),       # backtests, market-wide recommendations
    "default": (120, 60),
}

# First matching prefix wins.
RATE_LIMIT_BUCKETS = (
    ("/api/auth/", "auth"),
    ("/api/admin/", "admin"),
    ("/api/set-openai-key", "admin"),
    ("/api/backtest/", "heavy"),
    ("/api/recommendations/", "heavy"),
    ("/api/chatbot/", "ai"),
    ("/api/sentiment/", "ai"),
    ("/api/news-impact/", "ai"),
    ("/api/ml-predict/", "ai"),
    ("/api/full-analysis/", "ai"),
    ("/api/stock/", "default"),
    ("/api/", "default"),
)


def bucket_for_path(path: str) -> Optional[str]:
    for prefix, bucket in RATE_LIMIT_BUCKETS:
        if path.startswith(prefix):
            return bucket
    return None  # static files and the HTML shell are not limited


def _parse_limit(raw: str, fallback: Tuple[int, int]) -> Tuple[int, int]:
    try:
        count, seconds = raw.split("/")
        return max(1, int(count)), max(1, int(seconds))
    except (ValueError, AttributeError):
        return fallback


class RateLimiter:
    """Thread-safe sliding-window limiter (per process).

    For multi-instance deployments the same interface can be backed by Redis;
    the in-memory version is sufficient for the single-worker internal setup.
    """

    def __init__(self, limits: Dict[str, Tuple[int, int]] = None, clock: Callable[[], float] = time.monotonic):
        self.limits = dict(DEFAULT_RATE_LIMITS)
        for bucket, fallback in DEFAULT_RATE_LIMITS.items():
            env = os.environ.get(f"RATE_LIMIT_{bucket.upper()}")
            if env:
                self.limits[bucket] = _parse_limit(env, fallback)
        if limits:
            self.limits.update(limits)
        self._clock = clock
        self._hits: Dict[Tuple[str, str], deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, client_key: str, bucket: str) -> Tuple[bool, int, int]:
        """Register a hit. Returns ``(allowed, remaining, retry_after_seconds)``."""
        max_requests, window = self.limits.get(bucket, self.limits["default"])
        now = self._clock()
        key = (client_key, bucket)
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= window:
                hits.popleft()
            if len(hits) >= max_requests:
                retry_after = int(window - (now - hits[0])) + 1
                return False, 0, max(retry_after, 1)
            hits.append(now)
            return True, max_requests - len(hits), 0

    def reset(self):
        with self._lock:
            self._hits.clear()


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

_SENSITIVE_PARAM_RE = re.compile(r"(pass|token|key|secret|auth|session)", re.IGNORECASE)


class AuditLogger:
    """Append-only JSON-lines audit trail with size-based rotation."""

    def __init__(self, path: str = None, max_bytes: int = 5 * 1024 * 1024, backups: int = 5):
        default_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "audit.jsonl")
        self.path = path or os.environ.get("AUDIT_LOG_FILE", default_path)
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self._logger = logging.getLogger(f"audit.{id(self)}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        handler = RotatingFileHandler(self.path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        self._logger.addHandler(handler)
        self._handler = handler
        self._lock = threading.Lock()

    @staticmethod
    def scrub_params(params: dict) -> dict:
        return {k: ("[redacted]" if _SENSITIVE_PARAM_RE.search(k) else str(v)[:64]) for k, v in (params or {}).items()}

    def record(self, **event):
        event.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        line = json.dumps(event, ensure_ascii=False, default=str)
        with self._lock:
            self._logger.info(line)
            self._handler.flush()

    def tail(self, limit: int = 100) -> list:
        if not os.path.exists(self.path):
            return []
        with open(self.path, "r", encoding="utf-8") as f:
            lines = f.readlines()[-max(1, min(limit, 1000)):]
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def close(self):
        self._logger.removeHandler(self._handler)
        self._handler.close()


# ---------------------------------------------------------------------------
# Flask integration
# ---------------------------------------------------------------------------

SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,10}$")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def _env_flag(name: str, default: str = "0") -> bool:
    return str(os.environ.get(name, default)).strip().lower() in {"1", "true", "yes", "on"}


def bearer_token(request) -> str:
    header = request.headers.get("Authorization", "") or ""
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return header.strip()


def client_ip(request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


class SecurityManager:
    """Wires RBAC, rate limiting, audit logging and headers into a Flask app.

    ``resolve_user(token) -> dict | None`` must return the user record
    (with at least ``id`` and ``username``; optional ``role``) for a session token.
    """

    def __init__(self, app=None, resolve_user: Callable[[str], Optional[dict]] = None,
                 rate_limiter: RateLimiter = None, audit_logger: AuditLogger = None):
        self.resolve_user = resolve_user or (lambda token: None)
        self.rate_limiter = rate_limiter or RateLimiter()
        self.audit = audit_logger or AuditLogger()
        if app is not None:
            self.init_app(app)

    # -- identity -----------------------------------------------------------
    def current_identity(self):
        from flask import g, request
        if getattr(g, "_identity_resolved", False):
            return g.user
        g._identity_resolved = True
        token = bearer_token(request)
        user = None
        if token:
            try:
                user = self.resolve_user(token)
            except Exception:
                user = None
        g.user = user
        g.user_id = (user or {}).get("id")
        g.role = effective_role(user)
        return user

    # -- decorators ---------------------------------------------------------
    def require_role(self, minimum: str = ROLE_VIEWER):
        if minimum not in ROLE_LEVELS:
            raise ValueError(f"unknown role {minimum}")

        def decorator(fn):
            @wraps(fn)
            def wrapper(*args, **kwargs):
                from flask import g, jsonify
                user = self.current_identity()
                if not user:
                    g.audit_decision = "denied:unauthenticated"
                    return jsonify({"success": False, "error": "authentication_required",
                                    "message": "Vui lòng đăng nhập để sử dụng chức năng này"}), 401
                if not role_allows(g.role, minimum):
                    g.audit_decision = f"denied:role<{minimum}"
                    return jsonify({"success": False, "error": "forbidden",
                                    "message": f"Chức năng này yêu cầu quyền {minimum}",
                                    "required_role": minimum, "your_role": g.role}), 403
                g.audit_decision = "allowed"
                return fn(*args, **kwargs)
            wrapper.required_role = minimum
            return wrapper
        return decorator

    def require_auth(self, fn):
        return self.require_role(ROLE_VIEWER)(fn)

    # -- hooks --------------------------------------------------------------
    def init_app(self, app):
        app.extensions = getattr(app, "extensions", {})
        app.extensions["security"] = self
        app.before_request(self._before_request)
        app.after_request(self._after_request)

    def _before_request(self):
        from flask import g, jsonify, redirect, request
        g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        g.request_started = time.perf_counter()
        g.audit_decision = None

        if _env_flag("FORCE_HTTPS") and not request.is_secure \
                and request.headers.get("X-Forwarded-Proto", "http") != "https":
            return redirect(request.url.replace("http://", "https://", 1), code=301)

        symbol = (request.view_args or {}).get("symbol")
        if symbol is not None and not SYMBOL_RE.match(str(symbol).upper()):
            g.audit_decision = "rejected:invalid_symbol"
            return jsonify({"success": False, "error": "invalid_symbol",
                            "message": "Mã chứng khoán không hợp lệ"}), 400

        if _env_flag("RATE_LIMIT_ENABLED", "1"):
            bucket = bucket_for_path(request.path)
            if bucket:
                user = self.current_identity()
                key = f"user:{user['id']}" if user else f"ip:{client_ip(request)}"
                allowed, remaining, retry_after = self.rate_limiter.check(key, bucket)
                g.rate_limit = (bucket, remaining)
                if not allowed:
                    g.audit_decision = f"rate_limited:{bucket}"
                    resp = jsonify({"success": False, "error": "rate_limited",
                                    "message": "Quá nhiều yêu cầu, vui lòng thử lại sau",
                                    "retry_after": retry_after})
                    resp.status_code = 429
                    resp.headers["Retry-After"] = str(retry_after)
                    return resp
        return None

    def _should_audit(self, request, response, decision) -> bool:
        if decision and decision != "allowed":
            return True
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            return True
        if request.path.startswith(("/api/admin/", "/api/auth/", "/api/backtest/")):
            return True
        if response.status_code in (401, 403, 429) or response.status_code >= 500:
            return True
        return _env_flag("AUDIT_ALL_REQUESTS") and request.path.startswith("/api/")

    def _after_request(self, response):
        from flask import g, request
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.is_secure or request.headers.get("X-Forwarded-Proto") == "https" or _env_flag("FORCE_HTTPS"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        request_id = getattr(g, "request_id", None)
        if request_id:
            response.headers["X-Request-ID"] = request_id
        rate = getattr(g, "rate_limit", None)
        if rate:
            response.headers["X-RateLimit-Bucket"] = rate[0]
            response.headers["X-RateLimit-Remaining"] = str(rate[1])

        decision = getattr(g, "audit_decision", None)
        try:
            if self._should_audit(request, response, decision):
                started = getattr(g, "request_started", None)
                self.audit.record(
                    request_id=request_id,
                    user_id=getattr(g, "user_id", None),
                    role=getattr(g, "role", None),
                    ip=client_ip(request),
                    method=request.method,
                    path=request.path,
                    endpoint=request.endpoint,
                    params=AuditLogger.scrub_params(request.args.to_dict()),
                    status=response.status_code,
                    decision=decision or ("allowed" if response.status_code < 400 else "error"),
                    action=getattr(g, "audit_action", None),
                    latency_ms=round((time.perf_counter() - started) * 1000, 1) if started else None,
                )
        except Exception as e:  # auditing must never break a response
            print(f"⚠️ [audit] write failed: {e}")
        return response
