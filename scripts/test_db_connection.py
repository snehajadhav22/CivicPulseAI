"""
Verify MongoDB connection using settings from the .env file.
Run from project root:
    .venv\\Scripts\\python.exe scripts\\test_db_connection.py
"""

import os
import sys
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import ConfigurationError, OperationFailure, ServerSelectionTimeoutError


def test_connection() -> int:
    """Load .env configuration and ping the configured MongoDB server."""
    load_dotenv()

    mongo_uri = os.getenv("MONGO_URI", "").strip()
    db_name = os.getenv("MONGO_DB_NAME", "civicpulse_db").strip()

    if not mongo_uri or "<username>" in mongo_uri or "<password>" in mongo_uri:
        print(
            "[ERROR] MONGO_URI is missing or still contains placeholder values.\n"
            "Set MONGO_URI=mongodb://localhost:27017/ in .env for local MongoDB."
        )
        return 1

    target_type = "Local MongoDB" if "localhost" in mongo_uri or "127.0.0.1" in mongo_uri else "Remote MongoDB"
    print(f"Attempting to connect to {target_type} (database: '{db_name}')...")

    try:
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
        client.admin.command("ping")
        server_version = client.server_info().get("version", "unknown")
        db = client[db_name]
        collections = db.list_collection_names()
        print(f"[OK] Successfully connected to {target_type}!")
        print(f"     MongoDB Server version: {server_version}")
        print(f"     Target database: {db_name}")
        print(f"     Existing collections: {collections if collections else '(none yet)'}")
        client.close()
        return 0
    except OperationFailure as exc:
        print(
            f"[ERROR] Authentication failed: {exc}\n"
            "Check your database username/password in .env."
        )
        return 1
    except ServerSelectionTimeoutError as exc:
        print(
            f"[ERROR] Could not reach MongoDB within 5 seconds: {exc}\n"
            "If using local MongoDB on Windows, ensure the 'MongoDB' service is running (services.msc)."
        )
        return 1
    except ConfigurationError as exc:
        print(f"[ERROR] Invalid MongoDB URI configuration: {exc}")
        return 1
    except Exception as exc:
        print(f"[ERROR] Unexpected error while connecting: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(test_connection())
