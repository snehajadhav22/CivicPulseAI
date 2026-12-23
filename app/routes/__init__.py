"""Flask blueprint registration package for CivicPulse."""

from app.routes.admin import admin_bp
from app.routes.auth import auth_bp
from app.routes.citizen import citizen_bp
from app.routes.main import main_bp

__all__ = ["main_bp", "auth_bp", "citizen_bp", "admin_bp"]
