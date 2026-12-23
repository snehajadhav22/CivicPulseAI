"""
Protected Admin routes for CivicPulse (Phase 3 - Module 12 + Single-Admin Multi-City Scope).
All routes enforce @admin_required, CSRF protection, and backend city scoping.
"""

from flask import Blueprint, Response, flash, g, redirect, render_template, request, session, url_for
from app.extensions import get_db
from app.services.admin_service import (
    ALLOWED_ADMIN_PRIORITIES,
    ALLOWED_ADMIN_STATUSES,
    ALLOWED_CATEGORIES,
    ALLOWED_DEPARTMENTS,
    LIVE_STAFF_OPTIONS,
    build_admin_csv,
    get_admin_activity_logs,
    get_admin_analytics_data,
    get_admin_complaint_by_id,
    get_admin_dashboard_data,
    get_admin_duplicate_suggestions,
    get_admin_map_data,
    get_duplicate_suggestions_for_complaint,
    normalize_admin_city_selection,
    query_admin_complaints,
    review_duplicate_suggestion,
    set_admin_last_selected_city,
    update_admin_complaint,
)
from app.services.auth_service import get_allowed_cities
from app.utils.decorators import admin_required
from app.utils.security import is_safe_redirect_url

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

PREFERRED_CITY_ORDER = ("Mumbai", "Pune", "Nashik")


def _ordered_admin_cities(db) -> list[str]:
    """Return active cities in consistent UI order (Mumbai, Pune, Nashik, then others)."""
    allowed = get_allowed_cities(db)
    ordered = [c for c in PREFERRED_CITY_ORDER if c in allowed]
    extras = sorted(c for c in allowed if c not in PREFERRED_CITY_ORDER)
    return ordered + extras


def _resolve_active_admin_city(db) -> tuple[str, str | None]:
    """
    Resolve the authenticated admin's active city selection ('all' or city name)
    strictly from session / MongoDB user preference.
    Returns (active_label, city_scope_or_none).
    """
    raw_choice = session.get("admin_active_city")
    if not raw_choice and getattr(g, "current_user", None):
        raw_choice = g.current_user.get("last_selected_city")

    validated = normalize_admin_city_selection(db, raw_choice)
    active_city = validated or "all"
    session["admin_active_city"] = active_city
    city_scope = None if active_city == "all" else active_city
    return active_city, city_scope


@admin_bp.context_processor
def inject_admin_city_context():
    """Expose active city scope and available city choices across all admin templates."""
    if not getattr(g, "current_user", None) or g.current_user.get("role") != "admin":
        return {}
    db = get_db()
    active_city, _ = _resolve_active_admin_city(db)
    return {
        "active_admin_city": active_city,
        "admin_city_options": _ordered_admin_cities(db),
    }


@admin_bp.route("/select-city", methods=["POST"])
@admin_required
def select_city():
    """Switch the authenticated admin's workspace city scope and remember it for future logins."""
    db = get_db()
    selected = normalize_admin_city_selection(db, request.form.get("city"))
    if selected is None:
        flash("Invalid city scope selected.", "danger")
        return "Invalid city scope selected.", 400

    session["admin_active_city"] = selected
    set_admin_last_selected_city(db, g.current_user, selected)

    label = "All Cities" if selected == "all" else selected
    flash(f"Admin workspace switched to: {label}.", "success")

    next_target = (request.form.get("next") or "").strip()
    next_path = next_target.split("?", 1)[0]
    if is_safe_redirect_url(next_path) and next_path.startswith("/admin"):
        if next_path.startswith("/admin/complaints/") and selected != "all":
            cid = next_path.rsplit("/", 1)[-1]
            if get_admin_complaint_by_id(db, cid, city_scope=selected) is None:
                return redirect(url_for("admin.complaints"))
        return redirect(next_path)
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    """Render live admin dashboard KPIs and recent queue scoped to active city."""
    db = get_db()
    _, city_scope = _resolve_active_admin_city(db)
    data = get_admin_dashboard_data(db, city_scope=city_scope)
    return render_template(
        "admin/dashboard.html",
        complaints=data["complaints"],
        summary_counts=data["summary_counts"],
        is_demo_preview=False,
    )


@admin_bp.route("/complaints")
@admin_required
def complaints():
    """Search, filter, sort, and paginate live complaints scoped to active city."""
    db = get_db()
    _, city_scope = _resolve_active_admin_city(db)
    result = query_admin_complaints(db, request.args, city_scope=city_scope)
    return render_template(
        "admin/complaints.html",
        complaints=result["complaints"],
        filters=result["filters"],
        pagination=result["pagination"],
        is_demo_preview=False,
    )


@admin_bp.route("/complaints/<complaint_id>", methods=["GET", "POST"])
@admin_required
def complaint_detail(complaint_id: str):
    """Inspect a complaint and perform validated status, assignment, or escalation updates."""
    db = get_db()
    _, city_scope = _resolve_active_admin_city(db)
    complaint = get_admin_complaint_by_id(db, complaint_id, city_scope=city_scope)
    if complaint is None:
        return (
            render_template(
                "admin/complaint_detail.html",
                complaint=None,
                requested_id=complaint_id,
                is_demo_preview=False,
            ),
            404,
        )

    related_duplicates = get_duplicate_suggestions_for_complaint(
        db, complaint_id, city_scope=city_scope
    )

    if request.method == "POST":
        success, errors, message = update_admin_complaint(
            db=db,
            complaint_id=complaint_id,
            admin_user=g.current_user,
            form_data=request.form,
            city_scope=city_scope,
        )
        if not success:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "admin/complaint_detail.html",
                    complaint=complaint,
                    departments=ALLOWED_DEPARTMENTS,
                    staff_options=LIVE_STAFF_OPTIONS,
                    statuses=ALLOWED_ADMIN_STATUSES,
                    allowed_categories=ALLOWED_CATEGORIES,
                    allowed_priorities=ALLOWED_ADMIN_PRIORITIES,
                    duplicate_suggestions=related_duplicates,
                    is_demo_preview=False,
                ),
                400,
            )

        flash(message, "success")
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint_id))

    return render_template(
        "admin/complaint_detail.html",
        complaint=complaint,
        departments=ALLOWED_DEPARTMENTS,
        staff_options=LIVE_STAFF_OPTIONS,
        statuses=ALLOWED_ADMIN_STATUSES,
        allowed_categories=ALLOWED_CATEGORIES,
        allowed_priorities=ALLOWED_ADMIN_PRIORITIES,
        duplicate_suggestions=related_duplicates,
        is_demo_preview=False,
    )


@admin_bp.route("/duplicates", methods=["GET", "POST"])
@admin_required
def duplicates():
    """Display flagged duplicate suggestions and record human-in-the-loop review decisions."""
    db = get_db()
    _, city_scope = _resolve_active_admin_city(db)
    if request.method == "POST":
        pair_id = (request.form.get("pair_id") or "").strip()
        decision = (request.form.get("decision") or "").strip()
        success, message = review_duplicate_suggestion(
            db=db,
            pair_id=pair_id,
            decision=decision,
            admin_user=g.current_user,
            city_scope=city_scope,
        )
        if not success:
            flash(message, "danger")
            return (
                render_template(
                    "admin/duplicates.html",
                    duplicate_pairs=get_admin_duplicate_suggestions(db, city_scope=city_scope),
                    is_demo_preview=False,
                ),
                400,
            )
        flash(message, "success")
        return redirect(url_for("admin.duplicates"))

    return render_template(
        "admin/duplicates.html",
        duplicate_pairs=get_admin_duplicate_suggestions(db, city_scope=city_scope),
        is_demo_preview=False,
    )


@admin_bp.route("/analytics")
@admin_required
def analytics():
    """Render live Chart.js analytics computed from MongoDB complaints in active city scope."""
    db = get_db()
    _, city_scope = _resolve_active_admin_city(db)
    analytics_data = get_admin_analytics_data(db, city_scope=city_scope)
    return render_template(
        "admin/analytics.html",
        analytics_data=analytics_data,
        is_demo_preview=False,
    )


@admin_bp.route("/map")
@admin_required
def map_view():
    """Render interactive Leaflet map of reported problem sites in active city scope."""
    db = get_db()
    _, city_scope = _resolve_active_admin_city(db)
    map_complaints = get_admin_map_data(db, city_scope=city_scope)
    return render_template(
        "admin/map.html",
        map_complaints=map_complaints,
        is_demo_preview=False,
    )


@admin_bp.route("/activity-log")
@admin_required
def activity_log():
    """Render persistent administrative audit records scoped to active city complaints."""
    db = get_db()
    _, city_scope = _resolve_active_admin_city(db)
    logs = get_admin_activity_logs(db, city_scope=city_scope)
    return render_template(
        "admin/activity_log.html",
        activity_logs=logs,
        is_demo_preview=False,
    )


@admin_bp.route("/export-csv", methods=["POST"])
@admin_required
def export_csv():
    """Export sanitized, non-PII complaint records from MongoDB within active city scope."""
    db = get_db()
    _, city_scope = _resolve_active_admin_city(db)
    csv_text = build_admin_csv(db, request.form, city_scope=city_scope)
    suffix = city_scope.lower() if city_scope else "all_cities"
    return Response(
        csv_text,
        status=200,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="civicpulse_complaints_{suffix}.csv"'
        },
    )
