"""
CivicPulse Flask Application Factory.
Phase 3 - Modules 8–10: Initializes MongoDB, global CSRF protection, upload directory, and core blueprints.
"""

import os
from flask import Flask, flash, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge
from config import get_config
from app.extensions import init_mongo
from app.utils.security import init_csrf


def create_app(env_name: str | None = None) -> Flask:
    """Create and configure the CivicPulse Flask application instance."""
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    cfg_class = get_config(env_name)
    app.config.from_object(cfg_class)

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY is missing. Set SECRET_KEY in .env before starting CivicPulse."
        )

    upload_folder = app.config.get("UPLOAD_FOLDER")
    if upload_folder:
        os.makedirs(upload_folder, exist_ok=True)

    init_mongo(app)
    init_csrf(app)

    from app.routes import admin_bp, auth_bp, citizen_bp, main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(citizen_bp)
    app.register_blueprint(admin_bp)

    @app.errorhandler(RequestEntityTooLarge)
    def handle_request_too_large(_error):
        from flask import session

        flash(
            "Submitted upload is too large. Complaint images must not exceed 5 MB.",
            "danger",
        )
        if (
            request.path.startswith("/citizen/submit")
            and session.get("user_id")
            and session.get("role") == "citizen"
        ):
            return (
                render_template("citizen/submit_complaint.html", is_demo_preview=False),
                413,
            )
        return "Uploaded payload exceeds the maximum allowed size (5 MB image limit).", 413

    return app
