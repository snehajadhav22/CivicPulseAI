"""
Protected Citizen routes for CivicPulse.
Module 9 establishes role-protected endpoints; Module 10 connects complaint submission;
Module 11 implements citizen dashboard queries and ownership-verified complaint detail views.
"""

from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, url_for
from app.extensions import get_db
from app.services.auth_service import get_allowed_cities
from app.services.complaint_service import (
    ALLOWED_CATEGORIES,
    ALLOWED_LANGUAGES,
    DEFAULT_MAX_IMAGE_BYTES,
    create_complaint,
    get_citizen_complaint_by_id,
    get_citizen_complaints,
    lookup_citizen_complaint_for_voice,
)
from app.services.ml_service import predict_complaint_suggestions
from app.utils.decorators import citizen_required

citizen_bp = Blueprint("citizen", __name__, url_prefix="/citizen")


@citizen_bp.route("/dashboard")
@citizen_required
def dashboard():
    """Render the logged-in citizen's real dashboard backed by MongoDB."""
    db = get_db()
    complaints, summary_counts = get_citizen_complaints(db, g.current_user["_id"])
    return render_template(
        "citizen/dashboard.html",
        citizen_name=g.current_user["full_name"],
        citizen_city=g.current_user["city"],
        complaints=complaints,
        summary_counts=summary_counts,
        is_demo_preview=False,
    )


@citizen_bp.route("/submit", methods=["GET", "POST"])
@citizen_required
def submit_complaint():
    """Handle real citizen complaint submission into MongoDB (Phase 3 - Module 10)."""
    db = get_db()
    cities = sorted(get_allowed_cities(db))

    if request.method == "POST":
        upload_folder = current_app.config.get("UPLOAD_FOLDER", "app/static/uploads")
        max_image_bytes = int(current_app.config.get("MAX_IMAGE_BYTES", DEFAULT_MAX_IMAGE_BYTES))

        created, errors, safe_form = create_complaint(
            db=db,
            user_doc=g.current_user,
            form_data=request.form,
            files=request.files,
            upload_folder=upload_folder,
            max_image_bytes=max_image_bytes,
        )
        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "citizen/submit_complaint.html",
                    form_data=safe_form,
                    categories=ALLOWED_CATEGORIES,
                    cities=cities,
                    is_demo_preview=False,
                ),
                400,
            )

        flash(
            f"Complaint {created['complaint_code']} submitted successfully! "
            "Your complaint has been saved with status 'Submitted'.",
            "success",
        )
        return redirect(url_for("citizen.complaint_detail", complaint_id=created["id"]))

    default_city = g.current_user.get("city") if g.current_user.get("city") in cities else "Pune"
    initial_form = {
        "language": "en",
        "city": default_city,
        "location_source": "manual",
        "location_captured_at": "",
        "input_mode": "text",
    }
    return render_template(
        "citizen/submit_complaint.html",
        form_data=initial_form,
        categories=ALLOWED_CATEGORIES,
        cities=cities,
        is_demo_preview=False,
    )


@citizen_bp.route("/complaints/<complaint_id>")
@citizen_required
def complaint_detail(complaint_id: str):
    """Render an ownership-verified complaint detail page from MongoDB."""
    db = get_db()
    complaint = get_citizen_complaint_by_id(
        db=db,
        complaint_id=complaint_id,
        user_id=g.current_user["_id"],
    )
    if complaint is None:
        return (
            render_template(
                "citizen/complaint_detail.html",
                complaint=None,
                requested_id=complaint_id,
                is_demo_preview=False,
            ),
            404,
        )

    return render_template(
        "citizen/complaint_detail.html",
        complaint=complaint,
        is_demo_preview=False,
    )


@citizen_bp.route("/api/voice-status", methods=["GET"])
@citizen_required
def voice_status_lookup():
    """
    Ownership-verified JSON endpoint for citizen Voice Complaint Status Check.
    Looks up only complaints belonging to g.current_user['_id'].
    """
    raw_query = (request.args.get("q") or "").strip()
    lang = (request.args.get("lang") or "en").strip().lower()

    if not raw_query:
        return jsonify({"error": "Please speak or type a Complaint ID to check its status."}), 400
    if len(raw_query) > 80:
        return jsonify({"error": "Complaint query is too long (maximum 80 characters)."}), 400
    if lang not in ALLOWED_LANGUAGES:
        return jsonify({"error": "Unsupported voice status language."}), 400

    result = lookup_citizen_complaint_for_voice(
        db=get_db(),
        user_id=g.current_user["_id"],
        raw_query=raw_query,
        lang=lang,
    )
    return jsonify(result), 200


@citizen_bp.route("/api/ml-suggest", methods=["POST"])
@citizen_required
def ml_suggest():
    """
    Informational, suggestion-only baseline ML prediction endpoint for the complaint form.
    Never modifies the citizen's selected category or saves anything to MongoDB.
    """
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form

    description = (payload.get("description") or "").strip()
    language = (payload.get("language") or "en").strip().lower()
    if language not in ALLOWED_LANGUAGES:
        language = None

    if len(description) < 15:
        return (
            jsonify(
                {
                    "available": False,
                    "predicted_category": None,
                    "predicted_priority": None,
                    "error": "Enter at least 15 characters in the description to preview a suggestion.",
                }
            ),
            400,
        )

    prediction = predict_complaint_suggestions(description, language=language)
    prediction["advisory_only"] = True
    return jsonify(prediction), 200
