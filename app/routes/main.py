"""Public landing routes for CivicPulse."""

from flask import Blueprint, render_template

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    """Render the CivicPulse landing page."""
    return render_template("index.html")
