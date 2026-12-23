"""Authentication routes for CivicPulse (Register, Login, Logout)."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from app.extensions import get_db
from app.services.auth_service import authenticate_user, get_allowed_cities, register_citizen
from app.utils.decorators import _load_active_session_user
from app.utils.security import generate_csrf_token, is_safe_redirect_url

auth_bp = Blueprint("auth", __name__)


def _dashboard_url_for_role(role: str | None) -> str:
    """Return the home dashboard URL matching the user's server-verified role."""
    if role == "admin":
        return url_for("admin.dashboard")
    return url_for("citizen.dashboard")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Handle citizen registration against MongoDB."""
    existing_user = _load_active_session_user()
    if existing_user:
        return redirect(_dashboard_url_for_role(existing_user.get("role")))

    if request.method == "POST":
        full_name = request.form.get("full_name")
        email = request.form.get("email")
        city = request.form.get("city")
        password = request.form.get("password")
        confirm_password = request.form.get("confirm_password")

        _, errors = register_citizen(
            get_db(),
            full_name=full_name,
            email=email,
            city=city,
            password=password,
            confirm_password=confirm_password,
        )
        if errors:
            for err in errors:
                flash(err, "danger")
            safe_form = {
                "full_name": (full_name or "").strip(),
                "email": (email or "").strip().lower(),
                "city": (city or "").strip(),
            }
            return render_template("auth/register.html", form_data=safe_form), 400

        flash("Registration successful! Please log in with your email and password.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate a citizen or admin and initialize a secure session."""
    existing_user = _load_active_session_user()
    if existing_user:
        return redirect(_dashboard_url_for_role(existing_user.get("role")))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        next_target = request.form.get("next") or request.args.get("next")

        if not email or not password:
            flash("Please enter both your email address and password.", "danger")
            return render_template("auth/login.html", email=email, next_url=next_target), 400

        user = authenticate_user(get_db(), email=email, password=password)
        if not user:
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", email=email, next_url=next_target), 401

        # Reset session contents before assigning authenticated keys to prevent fixation
        session.clear()
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        session["full_name"] = user["full_name"]
        session["city"] = user["city"]
        if user["role"] == "admin":
            allowed_cities = get_allowed_cities(get_db())
            remembered = user.get("last_selected_city")
            session["admin_active_city"] = (
                remembered if remembered in allowed_cities or remembered == "all" else "all"
            )
        generate_csrf_token()

        flash(f"Welcome back, {user['full_name']}!", "success")
        if is_safe_redirect_url(next_target):
            return redirect(next_target)
        return redirect(_dashboard_url_for_role(user["role"]))

    next_target = request.args.get("next")
    return render_template("auth/login.html", next_url=next_target)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Clear the authenticated user session via CSRF-protected POST request."""
    session.clear()
    generate_csrf_token()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("auth.login"))
