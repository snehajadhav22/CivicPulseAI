"""
Authentication and Role-Based Access Control (RBAC) decorators for CivicPulse.
"""

import functools
from bson import ObjectId
from bson.errors import InvalidId
from flask import abort, flash, g, redirect, request, session, url_for
from app.extensions import get_db


def _load_active_session_user() -> dict | None:
    """Load the active MongoDB user corresponding to the current Flask session."""
    user_id = session.get("user_id")
    if not user_id:
        return None

    try:
        oid = ObjectId(user_id)
    except (InvalidId, TypeError):
        return None

    db = get_db()
    return db.users.find_one(
        {"_id": oid, "is_active": True},
        {"password_hash": 0},
    )


def login_required(view_func):
    """Require an authenticated, active user session; otherwise redirect to login."""

    @functools.wraps(view_func)
    def wrapped(*args, **kwargs):
        user = _load_active_session_user()
        if not user:
            session.pop("user_id", None)
            session.pop("role", None)
            session.pop("full_name", None)
            session.pop("city", None)
            flash("Please log in to continue.", "warning")
            next_target = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_target))

        g.current_user = user
        return view_func(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles: str):
    """Require the authenticated user to hold one of the permitted roles."""

    def decorator(view_func):
        @functools.wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            user = getattr(g, "current_user", None) or {}
            role = user.get("role")
            if role not in allowed_roles:
                abort(403, description="You do not have permission to access this resource.")
            return view_func(*args, **kwargs)

        return wrapped

    return decorator


citizen_required = role_required("citizen")
admin_required = role_required("admin")
