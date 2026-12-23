"""
Security helpers for CivicPulse:
- Password hashing & verification (Werkzeug)
- Session-backed CSRF protection for all state-changing requests
- Safe local redirect validation
"""

import secrets
from urllib.parse import urlparse
from flask import Flask, abort, request, session
from werkzeug.security import check_password_hash, generate_password_hash

CSRF_SESSION_KEY = "_csrf_token"
STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def hash_password(password: str) -> str:
    """Hash a plaintext password using Werkzeug's salted PBKDF2/scrypt hashing."""
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a plaintext password against its stored hash."""
    if not password_hash or not password:
        return False
    return check_password_hash(password_hash, password)


def generate_csrf_token() -> str:
    """Return the active session CSRF token, creating one if absent."""
    token = session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def validate_csrf_token(submitted_token: str | None) -> bool:
    """Verify the submitted CSRF token against the session token in constant time."""
    expected_token = session.get(CSRF_SESSION_KEY)
    if (
        not expected_token
        or not submitted_token
        or not isinstance(expected_token, str)
        or not isinstance(submitted_token, str)
    ):
        return False
    return secrets.compare_digest(expected_token, submitted_token)


def init_csrf(app: Flask) -> None:
    """Register global CSRF token injection and request validation hooks."""

    @app.context_processor
    def inject_csrf_token():
        return {"csrf_token": generate_csrf_token}

    @app.before_request
    def enforce_csrf():
        if request.method not in STATE_CHANGING_METHODS:
            return None

        view_func = app.view_functions.get(request.endpoint or "")
        if view_func and getattr(view_func, "_csrf_exempt", False):
            return None

        submitted_token = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
        if not validate_csrf_token(submitted_token):
            abort(
                400,
                description="Security token is missing or invalid. Please refresh the page and try again.",
            )
        return None


def is_safe_redirect_url(target: str | None) -> bool:
    """Allow only relative in-app paths so post-login redirects cannot open-redirect."""
    if not target or not isinstance(target, str):
        return False
    if not target.startswith("/") or target.startswith("//"):
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc
