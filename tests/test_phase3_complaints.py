"""
Phase 3 - Module 10 automated tests:
Citizen complaint submission backend, GeoJSON [longitude, latitude] storage,
multilingual support (EN/HI/MR), location metadata validation, strict 5 MB image
security checks, atomic complaint_code generation, and placeholder scope safety.
Strictly isolated to 'civicpulse_test_db' and pytest tmp_path upload directory.
"""

import io
import re
from datetime import timezone
from pathlib import Path
from bson import ObjectId
import pytest
from pymongo.errors import PyMongoError
from app.db.schema import create_admin_user

CSRF_INPUT_REGEX = re.compile(
    r'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"',
    re.IGNORECASE,
)

# Minimal valid image headers/payloads for magic-byte verification
VALID_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc`\x00\x00\x00\x02\x00\x01\xe2!\xbc3"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)
VALID_JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
VALID_WEBP_BYTES = b"RIFF\x1a\x00\x00\x00WEBPVP8 \x0e\x00\x00\x00\x10\x00\x00\x9d\x01\x2a\x01\x00\x01\x00"


def _extract_csrf_token(html_text: str) -> str:
    match = CSRF_INPUT_REGEX.search(html_text)
    assert match is not None, "Expected hidden csrf_token input in HTML response."
    return match.group(1)


@pytest.fixture()
def isolated_env(test_app, test_db, tmp_path, monkeypatch):
    """Provide test client with civicpulse_test_db and an isolated upload directory."""
    assert test_db.name == "civicpulse_test_db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setitem(test_app.config, "UPLOAD_FOLDER", str(upload_dir))
    return {
        "app": test_app,
        "client": test_app.test_client(),
        "db": test_db,
        "upload_dir": upload_dir,
    }


def _register_and_login_citizen(client, db, email="citizen1@example.com", city="Pune"):
    reg_csrf = _extract_csrf_token(client.get("/register").get_data(as_text=True))
    client.post(
        "/register",
        data={
            "csrf_token": reg_csrf,
            "full_name": "Aarav Kulkarni",
            "email": email,
            "city": city,
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    user_doc = db.users.find_one({"email": email})
    assert user_doc is not None

    login_csrf = _extract_csrf_token(client.get("/login").get_data(as_text=True))
    resp = client.post(
        "/login",
        data={
            "csrf_token": login_csrf,
            "email": email,
            "password": "Password123",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    submit_page = client.get("/citizen/submit")
    assert submit_page.status_code == 200
    submit_html = submit_page.get_data(as_text=True)
    assert 'id="voiceDictationPanel"' in submit_html
    assert 'id="complaintMap"' in submit_html
    return user_doc, _extract_csrf_token(submit_html)


def test_submit_route_requires_citizen_role_and_csrf(isolated_env):
    client = isolated_env["client"]
    db = isolated_env["db"]

    # Unauthenticated GET and POST redirect to login
    assert client.get("/citizen/submit").status_code == 302

    # Admin user receives 403 Forbidden
    create_admin_user(db, "Admin User", "admin.sub@civicpulse.local", "AdminPass123", "Mumbai")
    login_csrf = _extract_csrf_token(client.get("/login").get_data(as_text=True))
    client.post(
        "/login",
        data={"csrf_token": login_csrf, "email": "admin.sub@civicpulse.local", "password": "AdminPass123"},
    )
    assert client.get("/citizen/submit").status_code == 403

    # Fresh citizen client without CSRF token receives 400
    citizen_client = isolated_env["app"].test_client()
    _register_and_login_citizen(citizen_client, db, email="nocsrf@example.com")
    bad_post = citizen_client.post(
        "/citizen/submit",
        data={
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Kothrud",
            "description": "Large pothole near Karve Statue causing severe traffic jam.",
            "latitude": "18.5074",
            "longitude": "73.8077",
        },
    )
    assert bad_post.status_code == 400
    assert db.complaints.count_documents({}) == 0


def test_multilingual_submissions_persist_geojson_and_ignore_spoofed_fields(isolated_env):
    client = isolated_env["client"]
    db = isolated_env["db"]
    user_doc, csrf = _register_and_login_citizen(client, db, email="multi@example.com", city="Pune")
    spoofed_user_id = str(ObjectId())

    submissions = [
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Kothrud",
            "address_note": "Near Karve Statue",
            "description": "Deep pothole near bus stop causing frequent two-wheeler skids.",
            "latitude": "18.507400",
            "longitude": "73.807700",
            "location_source": "gps",
            "location_captured_at": "2026-12-16T15:10:00Z",
            "input_mode": "text",
            "user_id": spoofed_user_id,
            "role": "admin",
            "status": "Resolved",
        },
        {
            "language": "hi",
            "category": "Garbage and Sanitation",
            "city": "Mumbai",
            "locality": "Andheri West",
            "address_note": "लिंक रोड के पास",
            "description": "मुख्य सड़क के पास तीन दिनों से कचरा जमा है और बहुत बदबू आ रही है।",
            "latitude": "19.136400",
            "longitude": "72.829600",
            "location_source": "map_pin",
            "location_captured_at": "2026-12-16T15:12:30+05:30",
            "input_mode": "text",
        },
        {
            "language": "mr",
            "category": "Streetlights",
            "city": "Nashik",
            "locality": "Panchavati",
            "address_note": "",
            "description": "मुख्य चौकाजवळचा पथदिवा गेल्या तीन दिवसांपासून पूर्णपणे बंद आहे.",
            "latitude": "20.008500",
            "longitude": "73.792200",
            "location_source": "manual",
            "location_captured_at": "",
            "input_mode": "voice",
        },
    ]

    created_codes = []
    for idx, payload in enumerate(submissions, start=1):
        resp = client.post(
            "/citizen/submit",
            data={"csrf_token": csrf, **payload},
            follow_redirects=False,
        )
        assert resp.status_code == 302
        location_header = resp.headers["Location"]
        assert "/citizen/complaints/" in location_header

        # Module 11 renders the owning citizen's verified detail page
        detail_resp = client.get(location_header)
        assert detail_resp.status_code == 200
        detail_html = detail_resp.get_data(as_text=True)
        assert payload["description"] in detail_html
        assert payload["locality"] in detail_html

    docs = list(db.complaints.find().sort("created_at", 1))
    assert len(docs) == 3

    for idx, (doc, payload) in enumerate(zip(docs, submissions), start=1):
        assert doc["user_id"] == user_doc["_id"]
        assert doc["language"] == payload["language"]
        assert doc["final_category"] == payload["category"]
        assert doc["city"] == payload["city"]
        assert doc["locality"] == payload["locality"]
        # Strict GeoJSON [longitude, latitude]
        assert doc["location"]["type"] == "Point"
        assert doc["location"]["coordinates"] == [
            round(float(payload["longitude"]), 6),
            round(float(payload["latitude"]), 6),
        ]
        assert doc["location_source"] == payload["location_source"]
        assert doc["input_mode"] == payload["input_mode"]
        assert doc["status"] == "Submitted"
        assert len(doc["status_history"]) == 1
        assert doc["status_history"][0]["status"] == "Submitted"
        # Phase 4 Step 5 populates ML predictions as advisory suggestions only,
        # while always preserving citizen-selected final_category and 'Pending' priority
        assert doc["citizen_category"] == payload["category"]
        assert doc["final_category"] == payload["category"]
        assert doc["predicted_category"] in {
            "Garbage and Sanitation",
            "Roads and Potholes",
            "Water Supply and Leakage",
            "Streetlights",
            "Drainage",
        }
        assert doc["predicted_priority"] in {"Low", "Medium", "High"}
        assert doc["final_priority"] == "Pending"
        created_codes.append(doc["complaint_code"])

    assert docs[0]["location_captured_at"].replace(tzinfo=timezone.utc).hour == 15
    assert docs[1]["location_captured_at"].replace(tzinfo=timezone.utc).hour == 9
    assert docs[2]["location_captured_at"] is None
    assert len(set(created_codes)) == 3
    assert created_codes[0].endswith("-00001")
    assert created_codes[1].endswith("-00002")
    assert created_codes[2].endswith("-00003")


def test_validation_rejects_bad_inputs_and_invalid_captured_timestamp(isolated_env):
    client = isolated_env["client"]
    db = isolated_env["db"]
    _, csrf = _register_and_login_citizen(client, db, email="val@example.com")

    base = {
        "csrf_token": csrf,
        "language": "en",
        "category": "Drainage",
        "city": "Pune",
        "locality": "Shivajinagar",
        "address_note": "Near FC Road",
        "description": "Blocked stormwater drain overflowing near the main intersection.",
        "latitude": "18.5289",
        "longitude": "73.8474",
        "location_source": "gps",
        "location_captured_at": "2026-12-16T10:00:00Z",
    }

    # Correction #2: invalid location_captured_at must be rejected explicitly
    bad_ts = client.post("/citizen/submit", data={**base, "location_captured_at": "not-a-timestamp"})
    assert bad_ts.status_code == 400
    assert b"Invalid location capture timestamp" in bad_ts.data

    bad_calendar_ts = client.post("/citizen/submit", data={**base, "location_captured_at": "2026-02-31T10:00:00Z"})
    assert bad_calendar_ts.status_code == 400

    # Other field validations
    bad_cases = [
        {"language": "fr"},
        {"category": "Fake Category"},
        {"city": "Nagpur"},
        {"locality": "A"},
        {"description": "Too short"},
        {"latitude": "95.0", "longitude": "73.8"},
        {"latitude": "abc", "longitude": "73.8"},
        {"latitude": "nan", "longitude": "73.8"},
    ]
    for override in bad_cases:
        resp = client.post("/citizen/submit", data={**base, **override})
        assert resp.status_code == 400, f"Expected 400 for override {override}"

    assert db.complaints.count_documents({}) == 0


def test_image_upload_valid_near_5mb_and_security_rejections(isolated_env):
    client = isolated_env["client"]
    db = isolated_env["db"]
    upload_dir = isolated_env["upload_dir"]
    _, csrf = _register_and_login_citizen(client, db, email="img@example.com")

    base_fields = {
        "csrf_token": csrf,
        "language": "en",
        "category": "Water Supply and Leakage",
        "city": "Mumbai",
        "locality": "Dadar East",
        "description": "Continuous clean water pipeline leakage flooding the footpath.",
        "latitude": "19.0178",
        "longitude": "72.8478",
        "location_source": "map_pin",
    }

    # 1. Valid image just under 5 MB WITH multipart form fields succeeds (Correction #1)
    near_5mb_jpeg = VALID_JPEG_BYTES + (b"\x00" * (5 * 1024 * 1024 - len(VALID_JPEG_BYTES) - 64))
    ok_resp = client.post(
        "/citizen/submit",
        data={
            **base_fields,
            "complaint_image": (io.BytesIO(near_5mb_jpeg), "leakage_photo.jpg"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert ok_resp.status_code == 302
    saved_doc = db.complaints.find_one({"locality": "Dadar East"})
    assert saved_doc is not None
    assert saved_doc["image_path"] is not None
    assert saved_doc["image_path"].startswith("uploads/")
    assert "leakage_photo" not in saved_doc["image_path"]
    stored_files = list(upload_dir.iterdir())
    assert len(stored_files) == 1
    assert stored_files[0].suffix == ".jpg"

    # 2. Valid PNG and WEBP also accepted
    for fname, payload in [("pipe.png", VALID_PNG_BYTES), ("road.webp", VALID_WEBP_BYTES)]:
        resp = client.post(
            "/citizen/submit",
            data={**base_fields, "complaint_image": (io.BytesIO(payload), fname)},
            content_type="multipart/form-data",
        )
        assert resp.status_code == 302
    assert db.complaints.count_documents({}) == 3

    # 3. Image > 5 MB must be rejected cleanly (Correction #1)
    over_5mb = VALID_PNG_BYTES + (b"\x00" * (5 * 1024 * 1024))
    too_big_resp = client.post(
        "/citizen/submit",
        data={**base_fields, "complaint_image": (io.BytesIO(over_5mb), "huge.png")},
        content_type="multipart/form-data",
    )
    assert too_big_resp.status_code in (400, 413)
    assert b"5 MB" in too_big_resp.data

    # 4. Suspicious path-traversal filenames explicitly rejected (Correction #3)
    # Note: HTTP Content-Disposition quoted-string unescapes '\\' -> '\' in Werkzeug multipart parser
    for evil_name in ["../../evil.png", "nested/evil.jpg", r"nested\\evil.png"]:
        trav_resp = client.post(
            "/citizen/submit",
            data={**base_fields, "complaint_image": (io.BytesIO(VALID_PNG_BYTES), evil_name)},
            content_type="multipart/form-data",
        )
        assert trav_resp.status_code == 400
        assert b"Path traversal" in trav_resp.data

    # 5. Disguised non-image file and mismatched magic bytes rejected
    fake_jpg = client.post(
        "/citizen/submit",
        data={**base_fields, "complaint_image": (io.BytesIO(b"<script>alert(1)</script>"), "xss.jpg")},
        content_type="multipart/form-data",
    )
    assert fake_jpg.status_code == 400

    mismatched = client.post(
        "/citizen/submit",
        data={**base_fields, "complaint_image": (io.BytesIO(VALID_PNG_BYTES), "actually_png.jpg")},
        content_type="multipart/form-data",
    )
    assert mismatched.status_code == 400

    # No invalid files written and no extra DB records inserted
    assert db.complaints.count_documents({}) == 3
    assert len(list(upload_dir.iterdir())) == 3


def test_orphan_uploaded_image_deleted_when_mongodb_insert_fails(isolated_env, monkeypatch):
    client = isolated_env["client"]
    db = isolated_env["db"]
    upload_dir = isolated_env["upload_dir"]
    _, csrf = _register_and_login_citizen(client, db, email="orphan@example.com")

    def boom(*_args, **_kwargs):
        raise PyMongoError("Simulated insert failure")

    monkeypatch.setattr("app.services.complaint_service.generate_complaint_code", boom)

    resp = client.post(
        "/citizen/submit",
        data={
            "csrf_token": csrf,
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Baner",
            "description": "Road surface damaged badly near Baner highway exit ramp.",
            "latitude": "18.5590",
            "longitude": "73.7868",
            "complaint_image": (io.BytesIO(VALID_PNG_BYTES), "evidence.png"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    assert db.complaints.count_documents({}) == 0
    assert list(upload_dir.iterdir()) == []
