"""
Environment-based Flask and MongoDB configuration for CivicPulse.
Secrets (SECRET_KEY, MONGO_URI) are loaded from environment / .env and never hardcoded.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class BaseConfig:
    """Shared defaults across all environments."""

    SECRET_KEY = os.getenv("SECRET_KEY", "")
    MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
    MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "civicpulse_db")

    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "app/static/uploads")
    MAX_IMAGE_BYTES = int(os.getenv("MAX_IMAGE_BYTES", 5 * 1024 * 1024))
    # Allow reasonable multipart form overhead above the strict 5 MB image limit
    MAX_CONTENT_LENGTH = max(
        int(os.getenv("MAX_CONTENT_LENGTH", 6 * 1024 * 1024)),
        MAX_IMAGE_BYTES + 1024 * 1024,
    )

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    DEBUG = True


class TestingConfig(BaseConfig):
    """Isolated automated test configuration (never touches civicpulse_db)."""

    TESTING = True
    MONGO_URI = os.getenv("TEST_MONGO_URI", "mongodb://localhost:27017/")
    MONGO_DB_NAME = "civicpulse_test_db"
    SECRET_KEY = "civicpulse-isolated-test-secret-key"


class ProductionConfig(BaseConfig):
    """Hardened production configuration."""

    DEBUG = False
    SESSION_COOKIE_SECURE = True


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config(env_name: str | None = None):
    """Return the configuration class for the given environment name."""
    key = (env_name or os.getenv("FLASK_ENV", "development")).strip().lower()
    return CONFIG_MAP.get(key, DevelopmentConfig)
