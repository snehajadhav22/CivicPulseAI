"""
Module 8 Automated Tests:
MongoDB schema validation, GeoJSON [longitude, latitude] & 2dsphere index,
isolated civicpulse_test_db enforcement, city seeding, and secure admin creation.
"""

from datetime import datetime, timezone
from bson import ObjectId
import pytest
from pymongo.errors import DuplicateKeyError, WriteError
from werkzeug.security import check_password_hash

from app.db.schema import (
    COLLECTION_VALIDATORS,
    create_admin_user,
    ensure_collections_and_indexes,
    seed_default_cities,
)
from app.extensions import init_mongo
from config import TestingConfig


def test_testing_config_uses_isolated_database_only():
    assert TestingConfig.TESTING is True
    assert TestingConfig.MONGO_DB_NAME == "civicpulse_test_db"

    class UnsafeTestApp:
        config = {"MONGO_URI": "mongodb://localhost:27017/", "MONGO_DB_NAME": "civicpulse_db", "TESTING": True}
        extensions = {}

    with pytest.raises(RuntimeError, match="civicpulse_test_db"):
        init_mongo(UnsafeTestApp())


def test_collections_validators_and_indexes_exist(test_db):
    assert test_db.name == "civicpulse_test_db"
    collections = set(test_db.list_collection_names())
    for required_coll in COLLECTION_VALIDATORS:
        assert required_coll in collections

    user_indexes = test_db.users.index_information()
    assert "idx_users_email_unique" in user_indexes
    assert user_indexes["idx_users_email_unique"]["unique"] is True

    complaint_indexes = test_db.complaints.index_information()
    assert "idx_complaints_code_unique" in complaint_indexes
    assert complaint_indexes["idx_complaints_code_unique"]["unique"] is True
    assert "idx_complaints_user_recent" in complaint_indexes
    assert "idx_complaints_admin_filters" in complaint_indexes
    assert "idx_complaints_location_2dsphere" in complaint_indexes
    assert complaint_indexes["idx_complaints_location_2dsphere"]["key"] == [("location", "2dsphere")]

    activity_indexes = test_db.admin_activity_logs.index_information()
    assert "idx_activity_recent" in activity_indexes
    assert "idx_activity_by_complaint" in activity_indexes

    city_indexes = test_db.cities.index_information()
    assert "idx_cities_name_unique" in city_indexes

    # Idempotency check
    info = ensure_collections_and_indexes(test_db)
    assert "complaints" in info["collections"]


def test_default_cities_seeded_idempotently(test_db):
    names = {doc["name"] for doc in test_db.cities.find({}, {"name": 1})}
    assert names == {"Mumbai", "Pune", "Nashik"}
    # Running again must not create duplicates
    inserted_again = seed_default_cities(test_db)
    assert inserted_again == 0
    assert test_db.cities.count_documents({}) == 3


def test_geojson_storage_and_2dsphere_near_query(test_db):
    now = datetime.now(timezone.utc)
    user_id = ObjectId()

    # Store [longitude, latitude] for Pune (Kothrud)
    doc = {
        "complaint_code": "CP-2026-TEST-001",
        "user_id": user_id,
        "language": "en",
        "description": "Large pothole near Karve Statue causing traffic congestion.",
        "city": "Pune",
        "locality": "Kothrud",
        "address_note": "Near Bus Stop",
        "location": {"type": "Point", "coordinates": [73.8077, 18.5074]},
        "location_source": "map_pin",
        "location_captured_at": now,
        "image_path": None,
        "input_mode": "text",
        "predicted_category": None,
        "final_category": "Pending Classification",
        "predicted_priority": None,
        "final_priority": "Pending Review",
        "assigned_department": "Unassigned",
        "assigned_staff": "Unassigned",
        "is_overdue": False,
        "is_escalated": False,
        "status": "Submitted",
        "status_history": [],
        "assignment_history": [],
        "duplicate_of": None,
        "created_at": now,
        "updated_at": now,
    }
    test_db.complaints.insert_one(doc)

    # Query within 2000 meters using 2dsphere index
    nearby = list(
        test_db.complaints.find(
            {
                "location": {
                    "$nearSphere": {
                        "$geometry": {"type": "Point", "coordinates": [73.8080, 18.5075]},
                        "$maxDistance": 2000,
                    }
                }
            }
        )
    )
    assert len(nearby) == 1
    assert nearby[0]["complaint_code"] == "CP-2026-TEST-001"
    assert nearby[0]["location"]["coordinates"] == [73.8077, 18.5074]


def test_schema_validation_rejects_invalid_documents(test_db):
    now = datetime.now(timezone.utc)

    # Invalid role in users
    with pytest.raises(WriteError):
        test_db.users.insert_one(
            {
                "full_name": "Invalid Role User",
                "email": "badrole@example.com",
                "password_hash": "pbkdf2:sha256:600000$abcdefghijklmnop",
                "role": "superadmin",
                "city": "Pune",
                "is_active": True,
                "created_at": now,
                "updated_at": now,
            }
        )

    # Invalid out-of-range GeoJSON coordinates in complaints
    with pytest.raises(WriteError):
        test_db.complaints.insert_one(
            {
                "complaint_code": "CP-2026-BAD-GEO",
                "user_id": ObjectId(),
                "language": "en",
                "description": "Valid length description for invalid coordinates test.",
                "city": "Pune",
                "locality": "Baner",
                "location": {"type": "Point", "coordinates": [999.0, 18.5]},
                "status": "Submitted",
                "created_at": now,
                "updated_at": now,
            }
        )

    # Invalid language code
    with pytest.raises(WriteError):
        test_db.complaints.insert_one(
            {
                "complaint_code": "CP-2026-BAD-LANG",
                "user_id": ObjectId(),
                "language": "fr",
                "description": "Valid length description for invalid language test.",
                "city": "Pune",
                "locality": "Baner",
                "location": {"type": "Point", "coordinates": [73.8, 18.5]},
                "status": "Submitted",
                "created_at": now,
                "updated_at": now,
            }
        )


def test_create_admin_user_hashes_password_and_rejects_duplicates(test_db):
    raw_pw = "AdminSecure2026"
    created = create_admin_user(
        test_db,
        full_name="Civic Admin",
        email="Admin.Test@Example.com",
        password=raw_pw,
        city="Mumbai",
    )
    assert created["email"] == "admin.test@example.com"
    assert created["role"] == "admin"

    stored = test_db.users.find_one({"email": "admin.test@example.com"})
    assert stored is not None
    assert stored["password_hash"] != raw_pw
    assert check_password_hash(stored["password_hash"], raw_pw) is True

    # Weak password rejected
    with pytest.raises(ValueError, match="at least 8 characters"):
        create_admin_user(test_db, "Admin Two", "two@example.com", "weak", "Pune")

    # Duplicate email rejected
    with pytest.raises(ValueError, match="already exists"):
        create_admin_user(test_db, "Duplicate Admin", "admin.test@example.com", raw_pw, "Mumbai")

    # Direct duplicate insert also blocked by unique index
    now = datetime.now(timezone.utc)
    with pytest.raises(DuplicateKeyError):
        test_db.users.insert_one(
            {
                "full_name": "Dup Direct",
                "email": "admin.test@example.com",
                "password_hash": stored["password_hash"],
                "role": "admin",
                "city": "Mumbai",
                "is_active": True,
                "created_at": now,
                "updated_at": now,
            }
        )
