"""
Shared MongoDB connection management via PyMongo.
"""

from flask import current_app
from pymongo import MongoClient
from pymongo.database import Database

mongo_client: MongoClient | None = None
mongo_db: Database | None = None


def init_mongo(app) -> Database:
    """Initialize a PyMongo client and attach the configured database to the app."""
    global mongo_client, mongo_db

    mongo_uri = (app.config.get("MONGO_URI") or "").strip()
    db_name = (app.config.get("MONGO_DB_NAME") or "").strip()

    if not mongo_uri:
        raise RuntimeError("MONGO_URI is not configured.")
    if not db_name:
        raise RuntimeError("MONGO_DB_NAME is not configured.")

    if app.config.get("TESTING") and db_name != "civicpulse_test_db":
        raise RuntimeError(
            f"Safety block: Testing mode must use 'civicpulse_test_db', got '{db_name}'."
        )

    mongo_client = MongoClient(mongo_uri, serverSelectionTimeoutMS=8000)
    mongo_db = mongo_client[db_name]
    app.extensions["mongo_client"] = mongo_client
    app.extensions["mongo_db"] = mongo_db
    return mongo_db


def get_db() -> Database:
    """Return the active PyMongo Database instance for the current Flask app."""
    if current_app and "mongo_db" in current_app.extensions:
        return current_app.extensions["mongo_db"]
    if mongo_db is not None:
        return mongo_db
    raise RuntimeError("MongoDB has not been initialized. Call init_mongo(app) first.")


def close_mongo() -> None:
    """Close the active MongoClient connection cleanly."""
    global mongo_client, mongo_db
    if mongo_client is not None:
        mongo_client.close()
    mongo_client = None
    mongo_db = None
