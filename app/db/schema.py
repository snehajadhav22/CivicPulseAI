"""
Module 8: MongoDB Schema Validation, Indexes, City Seeding, and Secure Admin Creation.
All GeoJSON complaint locations store coordinates strictly in [longitude, latitude] order.
"""

import re
from datetime import datetime, timezone
from pymongo import ASCENDING, DESCENDING, GEOSPHERE
from pymongo.database import Database
from pymongo.errors import CollectionInvalid
from werkzeug.security import generate_password_hash

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

SUPPORTED_LANGUAGES = ["en", "hi", "mr"]
COMPLAINT_STATUSES = ["Submitted", "Under Review", "In Progress", "Resolved", "Rejected"]
LOCATION_SOURCES = ["gps", "map_pin", "manual"]
ACTIVITY_ACTIONS = [
    "Status Update",
    "Assignment",
    "Escalation",
    "Resolution",
    "Duplicate Review",
]
DUPLICATE_REVIEW_STATUSES = ["Pending", "Confirmed Duplicate", "Not Duplicate"]

COLLECTION_VALIDATORS = {
    "users": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "full_name",
                "email",
                "password_hash",
                "role",
                "city",
                "is_active",
                "created_at",
                "updated_at",
            ],
            "properties": {
                "full_name": {"bsonType": "string", "minLength": 2, "maxLength": 80},
                "email": {"bsonType": "string", "minLength": 5, "maxLength": 254},
                "password_hash": {"bsonType": "string", "minLength": 20},
                "role": {"enum": ["citizen", "admin"]},
                "city": {"bsonType": "string", "minLength": 2, "maxLength": 60},
                "is_active": {"bsonType": "bool"},
                "created_at": {"bsonType": "date"},
                "updated_at": {"bsonType": "date"},
            },
        }
    },
    "complaints": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "complaint_code",
                "user_id",
                "language",
                "description",
                "city",
                "locality",
                "location",
                "status",
                "created_at",
                "updated_at",
            ],
            "properties": {
                "complaint_code": {"bsonType": "string", "minLength": 5, "maxLength": 40},
                "user_id": {"bsonType": "objectId"},
                "language": {"enum": SUPPORTED_LANGUAGES},
                "description": {"bsonType": "string", "minLength": 15, "maxLength": 1000},
                "city": {"bsonType": "string", "minLength": 2, "maxLength": 60},
                "locality": {"bsonType": "string", "minLength": 2, "maxLength": 100},
                "address_note": {"bsonType": ["string", "null"], "maxLength": 200},
                "location": {
                    "bsonType": "object",
                    "required": ["type", "coordinates"],
                    "properties": {
                        "type": {"enum": ["Point"]},
                        "coordinates": {
                            "bsonType": "array",
                            "minItems": 2,
                            "maxItems": 2,
                            "items": [
                                {"bsonType": ["double", "int"], "minimum": -180, "maximum": 180},
                                {"bsonType": ["double", "int"], "minimum": -90, "maximum": 90},
                            ],
                        },
                    },
                },
                "location_source": {"enum": LOCATION_SOURCES + [None]},
                "location_captured_at": {"bsonType": ["date", "null"]},
                "image_path": {"bsonType": ["string", "null"]},
                "input_mode": {"enum": ["text", "voice"]},
                "predicted_category": {"bsonType": ["string", "null"]},
                "final_category": {"bsonType": "string"},
                "predicted_priority": {"bsonType": ["string", "null"]},
                "final_priority": {"bsonType": "string"},
                "assigned_department": {"bsonType": "string"},
                "assigned_staff": {"bsonType": "string"},
                "is_overdue": {"bsonType": "bool"},
                "is_escalated": {"bsonType": "bool"},
                "status": {"enum": COMPLAINT_STATUSES},
                "status_history": {"bsonType": "array"},
                "assignment_history": {"bsonType": "array"},
                "duplicate_of": {"bsonType": ["objectId", "null"]},
                "created_at": {"bsonType": "date"},
                "updated_at": {"bsonType": "date"},
            },
        }
    },
    "admin_activity_logs": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "complaint_id",
                "complaint_code",
                "action_type",
                "actor_id",
                "actor_name",
                "details",
                "timestamp",
            ],
            "properties": {
                "complaint_id": {"bsonType": "objectId"},
                "complaint_code": {"bsonType": "string", "minLength": 5, "maxLength": 40},
                "action_type": {"enum": ACTIVITY_ACTIONS},
                "actor_id": {"bsonType": "objectId"},
                "actor_name": {"bsonType": "string", "minLength": 2, "maxLength": 80},
                "details": {"bsonType": "string", "minLength": 3, "maxLength": 500},
                "timestamp": {"bsonType": "date"},
            },
        }
    },
    "duplicate_suggestions": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "new_complaint_id",
                "existing_complaint_id",
                "text_similarity",
                "distance_meters",
                "time_diff_hours",
                "review_status",
                "created_at",
            ],
            "properties": {
                "new_complaint_id": {"bsonType": "objectId"},
                "existing_complaint_id": {"bsonType": "objectId"},
                "text_similarity": {"bsonType": ["double", "int"], "minimum": 0, "maximum": 1},
                "distance_meters": {"bsonType": ["double", "int"], "minimum": 0},
                "time_diff_hours": {"bsonType": ["double", "int"], "minimum": 0},
                "review_status": {"enum": DUPLICATE_REVIEW_STATUSES},
                "reviewed_by": {"bsonType": ["objectId", "null"]},
                "reviewed_at": {"bsonType": ["date", "null"]},
                "created_at": {"bsonType": "date"},
            },
        }
    },
    "cities": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["name", "state", "center", "bounds", "is_active", "created_at"],
            "properties": {
                "name": {"bsonType": "string", "minLength": 2, "maxLength": 60},
                "state": {"bsonType": "string", "minLength": 2, "maxLength": 60},
                "center": {"bsonType": "object"},
                "bounds": {"bsonType": "object"},
                "localities": {"bsonType": "array"},
                "is_active": {"bsonType": "bool"},
                "created_at": {"bsonType": "date"},
            },
        }
    },
}

DEFAULT_CITIES = [
    {
        "name": "Mumbai",
        "state": "Maharashtra",
        "center": {"lat": 19.0760, "lon": 72.8777},
        "bounds": {"min_lat": 18.88, "max_lat": 19.29, "min_lon": 72.77, "max_lon": 73.00},
        "localities": ["Andheri West", "Dadar East", "Bandra", "Borivali", "Kurla"],
        "is_active": True,
    },
    {
        "name": "Pune",
        "state": "Maharashtra",
        "center": {"lat": 18.5204, "lon": 73.8567},
        "bounds": {"min_lat": 18.40, "max_lat": 18.65, "min_lon": 73.73, "max_lon": 73.99},
        "localities": ["Kothrud", "Shivajinagar", "Baner", "Hadapsar", "Wakad"],
        "is_active": True,
    },
    {
        "name": "Nashik",
        "state": "Maharashtra",
        "center": {"lat": 19.9975, "lon": 73.7898},
        "bounds": {"min_lat": 19.90, "max_lat": 20.10, "min_lon": 73.68, "max_lon": 73.90},
        "localities": ["Panchavati", "College Road", "Gangapur Road", "Nashik Road", "Satpur"],
        "is_active": True,
    },
]


def ensure_collections_and_indexes(db: Database) -> dict:
    """
    Create CivicPulse collections with MongoDB $jsonSchema validation and indexes.
    Safe to run multiple times (idempotent).
    """
    existing = set(db.list_collection_names())
    for name, validator in COLLECTION_VALIDATORS.items():
        if name not in existing:
            try:
                db.create_collection(
                    name,
                    validator=validator,
                    validationLevel="strict",
                    validationAction="error",
                )
            except CollectionInvalid:
                pass
        else:
            db.command(
                {
                    "collMod": name,
                    "validator": validator,
                    "validationLevel": "strict",
                    "validationAction": "error",
                }
            )

    if "counters" not in existing:
        try:
            db.create_collection("counters")
        except CollectionInvalid:
            pass

    db.users.create_index([("email", ASCENDING)], unique=True, name="idx_users_email_unique")
    db.users.create_index([("role", ASCENDING)], name="idx_users_role")

    db.complaints.create_index(
        [("complaint_code", ASCENDING)], unique=True, name="idx_complaints_code_unique"
    )
    db.complaints.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)], name="idx_complaints_user_recent"
    )
    db.complaints.create_index(
        [
            ("city", ASCENDING),
            ("status", ASCENDING),
            ("final_category", ASCENDING),
            ("final_priority", ASCENDING),
        ],
        name="idx_complaints_admin_filters",
    )
    db.complaints.create_index([("location", GEOSPHERE)], name="idx_complaints_location_2dsphere")

    db.admin_activity_logs.create_index([("timestamp", DESCENDING)], name="idx_activity_recent")
    db.admin_activity_logs.create_index(
        [("complaint_id", ASCENDING), ("timestamp", DESCENDING)],
        name="idx_activity_by_complaint",
    )

    db.duplicate_suggestions.create_index(
        [("review_status", ASCENDING), ("created_at", DESCENDING)],
        name="idx_duplicates_review_queue",
    )
    db.duplicate_suggestions.create_index(
        [("new_complaint_id", ASCENDING)], name="idx_duplicates_new_complaint"
    )

    db.cities.create_index([("name", ASCENDING)], unique=True, name="idx_cities_name_unique")

    return {
        "collections": sorted(db.list_collection_names()),
    }


def seed_default_cities(db: Database) -> int:
    """Insert or update the initial research cities (Mumbai, Pune, Nashik) idempotently."""
    now = datetime.now(timezone.utc)
    upserted = 0
    for city in DEFAULT_CITIES:
        result = db.cities.update_one(
            {"name": city["name"]},
            {
                "$set": {
                    "state": city["state"],
                    "center": city["center"],
                    "bounds": city["bounds"],
                    "localities": city["localities"],
                    "is_active": city["is_active"],
                },
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
        )
        if result.upserted_id is not None:
            upserted += 1
    return upserted


def create_admin_user(
    db: Database,
    full_name: str,
    email: str,
    password: str,
    city: str = "Mumbai",
) -> dict:
    """
    Securely create an admin user from environment variables or interactive CLI input.
    Never hardcodes default passwords and always stores a Werkzeug password hash.
    """
    clean_name = (full_name or "").strip()
    clean_email = (email or "").strip().lower()
    clean_city = (city or "Mumbai").strip()

    if len(clean_name) < 2 or len(clean_name) > 80:
        raise ValueError("Admin full name must be between 2 and 80 characters.")
    if not EMAIL_REGEX.match(clean_email):
        raise ValueError("A valid admin email address is required.")
    if (
        not password
        or len(password) < 8
        or not re.search(r"[A-Za-z]", password)
        or not re.search(r"\d", password)
    ):
        raise ValueError(
            "Admin password must be at least 8 characters and include a letter and a number."
        )

    existing = db.users.find_one({"email": clean_email})
    if existing:
        raise ValueError(f"A user with email '{clean_email}' already exists.")

    now = datetime.now(timezone.utc)
    doc = {
        "full_name": clean_name,
        "email": clean_email,
        "password_hash": generate_password_hash(password),
        "role": "admin",
        "city": clean_city,
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    res = db.users.insert_one(doc)
    return {
        "id": str(res.inserted_id),
        "email": clean_email,
        "role": "admin",
        "city": clean_city,
    }
