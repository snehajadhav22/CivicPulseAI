"""
Authentication business logic for CivicPulse (Phase 3 - Module 9).
Handles citizen registration (always role='citizen') and credential verification.
"""

import re
from datetime import datetime, timezone
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError
from app.utils.security import hash_password, verify_password

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FALLBACK_CITIES = frozenset({"Mumbai", "Pune", "Nashik"})


def get_allowed_cities(db: Database) -> set[str]:
    """Fetch active city names from MongoDB, falling back to core scope if empty."""
    cursor = db.cities.find({"is_active": True}, {"name": 1})
    cities = {doc["name"] for doc in cursor if isinstance(doc.get("name"), str)}
    return cities or set(FALLBACK_CITIES)


def sanitize_user(user_doc: dict) -> dict:
    """Return a safe session/view dictionary that never includes password_hash."""
    return {
        "id": str(user_doc["_id"]),
        "full_name": user_doc["full_name"],
        "email": user_doc["email"],
        "role": user_doc["role"],
        "city": user_doc["city"],
        "last_selected_city": user_doc.get("last_selected_city"),
    }


def register_citizen(
    db: Database,
    full_name: str | None,
    email: str | None,
    city: str | None,
    password: str | None,
    confirm_password: str | None,
) -> tuple[dict | None, list[str]]:
    """
    Validate registration inputs and persist a new citizen account in MongoDB.
    Role is unconditionally forced to 'citizen' server-side.
    """
    clean_name = (full_name or "").strip()
    clean_email = (email or "").strip().lower()
    clean_city = (city or "").strip()
    raw_password = password or ""
    raw_confirm = confirm_password or ""

    errors: list[str] = []
    if len(clean_name) < 2 or len(clean_name) > 80:
        errors.append("Full name must be between 2 and 80 characters.")
    if len(clean_email) < 5 or len(clean_email) > 254 or not EMAIL_REGEX.match(clean_email):
        errors.append("Please enter a valid email address.")

    allowed_cities = get_allowed_cities(db)
    if clean_city not in allowed_cities:
        sorted_cities = ", ".join(sorted(allowed_cities))
        errors.append(f"Please select a valid city ({sorted_cities}).")

    if (
        len(raw_password) < 8
        or not re.search(r"[A-Za-z]", raw_password)
        or not re.search(r"\d", raw_password)
    ):
        errors.append(
            "Password must be at least 8 characters and include at least one letter and one number."
        )
    if raw_password != raw_confirm:
        errors.append("Passwords do not match.")

    if errors:
        return None, errors

    now = datetime.now(timezone.utc)
    user_doc = {
        "full_name": clean_name,
        "email": clean_email,
        "password_hash": hash_password(raw_password),
        "role": "citizen",
        "city": clean_city,
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }

    try:
        result = db.users.insert_one(user_doc)
    except DuplicateKeyError:
        return None, ["An account with that email address already exists."]

    user_doc["_id"] = result.inserted_id
    return sanitize_user(user_doc), []


def authenticate_user(db: Database, email: str | None, password: str | None) -> dict | None:
    """Authenticate an active user by email and password against MongoDB."""
    clean_email = (email or "").strip().lower()
    raw_password = password or ""
    if not clean_email or not raw_password:
        return None

    user_doc = db.users.find_one({"email": clean_email})
    if not user_doc or user_doc.get("is_active") is not True:
        return None

    if not verify_password(user_doc.get("password_hash", ""), raw_password):
        return None

    return sanitize_user(user_doc)
