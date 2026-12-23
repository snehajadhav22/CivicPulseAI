"""
Phase 3 - Module 11 automated tests:
Real citizen dashboard connected to MongoDB, KPI counts computed from actual statuses,
empty state, ownership-verified complaint detail & status timeline, multilingual support,
and strict cross-citizen isolation (IDOR prevention).
Strictly isolated to 'civicpulse_test_db'.
"""

import io
import json
import re
from datetime import datetime, timezone
from bson import ObjectId
import pytest
from app.db.schema import create_admin_user

CSRF_INPUT_REGEX = re.compile(
    r'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"',
    re.IGNORECASE,
)

VALID_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc`\x00\x00\x00\x02\x00\x01\xe2!\xbc3"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _extract_csrf_token(html_text: str) -> str:
    match = CSRF_INPUT_REGEX.search(html_text)
    assert match is not None, "Expected hidden csrf_token input in HTML response."
    return match.group(1)


@pytest.fixture()
def isolated_env(test_app, test_db, tmp_path, monkeypatch):
    assert test_db.name == "civicpulse_test_db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setitem(test_app.config, "UPLOAD_FOLDER", str(upload_dir))
    return {"app": test_app, "db": test_db, "upload_dir": upload_dir}


def _create_logged_in_citizen(app, db, full_name, email, city="Pune"):
    client = app.test_client()
    reg_csrf = _extract_csrf_token(client.get("/register").get_data(as_text=True))
    reg_resp = client.post(
        "/register",
        data={
            "csrf_token": reg_csrf,
            "full_name": full_name,
            "email": email,
            "city": city,
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=False,
    )
    assert reg_resp.status_code == 302
    user_doc = db.users.find_one({"email": email})
    assert user_doc is not None

    login_csrf = _extract_csrf_token(client.get("/login").get_data(as_text=True))
    login_resp = client.post(
        "/login",
        data={"csrf_token": login_csrf, "email": email, "password": "Password123"},
        follow_redirects=False,
    )
    assert login_resp.status_code == 302
    return client, user_doc


def _submit_complaint(client, payload, image_tuple=None):
    submit_html = client.get("/citizen/submit").get_data(as_text=True)
    csrf = _extract_csrf_token(submit_html)
    data = {"csrf_token": csrf, **payload}
    if image_tuple is not None:
        data["complaint_image"] = image_tuple
    resp = client.post(
        "/citizen/submit",
        data=data,
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    return resp.headers["Location"]


def test_dashboard_and_detail_require_citizen_role(isolated_env):
    app = isolated_env["app"]
    db = isolated_env["db"]
    anon = app.test_client()

    assert anon.get("/citizen/dashboard").status_code == 302
    assert anon.get(f"/citizen/complaints/{ObjectId()}").status_code == 302

    create_admin_user(db, "Civic Admin", "admin.track@civicpulse.local", "AdminPass123", "Mumbai")
    login_csrf = _extract_csrf_token(anon.get("/login").get_data(as_text=True))
    anon.post(
        "/login",
        data={"csrf_token": login_csrf, "email": "admin.track@civicpulse.local", "password": "AdminPass123"},
    )
    assert anon.get("/citizen/dashboard").status_code == 403
    assert anon.get(f"/citizen/complaints/{ObjectId()}").status_code == 403


def test_new_citizen_dashboard_shows_zero_stats_and_empty_state(isolated_env):
    client, _ = _create_logged_in_citizen(
        isolated_env["app"],
        isolated_env["db"],
        full_name="Sneha Jadhav",
        email="empty.citizen@example.com",
        city="Pune",
    )

    resp = client.get("/citizen/dashboard")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "Welcome back, Sneha Jadhav" in html
    assert "No complaints submitted yet" in html
    assert "Submit Your First Complaint" in html
    assert "DEMO PREVIEW" not in html
    assert "password_hash" not in html

    match = re.search(
        r'<script type="application/json" id="citizenVoiceStatusData">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None
    assert json.loads(match.group(1)) == []


def test_citizen_dashboard_real_counts_multilingual_list_and_detail_timeline(isolated_env):
    app = isolated_env["app"]
    db = isolated_env["db"]
    client, citizen_doc = _create_logged_in_citizen(
        app, db, full_name="Aarav Kulkarni", email="aarav.track@example.com", city="Pune"
    )

    loc1 = _submit_complaint(
        client,
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Kothrud",
            "address_note": "Near Karve Statue",
            "description": "Deep pothole on main road near Kothrud bus stop causing vehicle damage.",
            "latitude": "18.507400",
            "longitude": "73.807700",
            "location_source": "gps",
            "location_captured_at": "2026-12-21T06:00:00Z",
        },
        image_tuple=(io.BytesIO(VALID_PNG_BYTES), "pothole.png"),
    )
    _submit_complaint(
        client,
        {
            "language": "hi",
            "category": "Water Supply and Leakage",
            "city": "Mumbai",
            "locality": "Dadar East",
            "description": "मुख्य सड़क पर सुबह से पानी की पाइपलाइन से लगातार पानी बह रहा है।",
            "latitude": "19.017800",
            "longitude": "72.847800",
            "location_source": "map_pin",
        },
    )
    _submit_complaint(
        client,
        {
            "language": "mr",
            "category": "Streetlights",
            "city": "Nashik",
            "locality": "Panchavati",
            "description": "मुख्य चौकातील पथदिवे तीन दिवसांपासून बंद असल्यामुळे अंधार पसरला आहे.",
            "latitude": "20.008500",
            "longitude": "73.792200",
            "location_source": "manual",
        },
    )

    # Simulate existing MongoDB status lifecycle transitions directly in test DB
    docs = list(db.complaints.find({"user_id": citizen_doc["_id"]}).sort("created_at", 1))
    assert len(docs) == 3

    now = datetime.now(timezone.utc)
    db.complaints.update_one(
        {"_id": docs[0]["_id"]},
        {
            "$set": {"status": "In Progress"},
            "$push": {
                "status_history": {
                    "status": "In Progress",
                    "remarks": "Road repair team inspecting Kothrud site.",
                    "updated_by": "admin",
                    "timestamp": now,
                }
            },
        },
    )
    db.complaints.update_one(
        {"_id": docs[1]["_id"]},
        {
            "$set": {"status": "Resolved"},
            "$push": {
                "status_history": {
                    "status": "Resolved",
                    "remarks": "Pipeline joint sealed and verified.",
                    "updated_by": "admin",
                    "timestamp": now,
                }
            },
        },
    )

    dash_resp = client.get("/citizen/dashboard")
    assert dash_resp.status_code == 200
    dash_html = dash_resp.get_data(as_text=True)

    # Real KPI counts: Total=3, Submitted=1, In Progress=1, Resolved=1
    stat_numbers = re.findall(r'<div class="display-6 fw-bold mb-0">(\d+)</div>', dash_html)
    assert stat_numbers == ["3", "1", "1", "1"]
    assert "Showing 3 of 3 complaints" in dash_html
    assert "DEMO PREVIEW" not in dash_html

    for doc in docs:
        assert doc["complaint_code"] in dash_html
    assert "Roads and Potholes" in dash_html
    assert "Deep pothole on main road" in dash_html
    assert "मुख्य सड़क पर सुबह से" in dash_html
    assert "मुख्य चौकातील पथदिवे" in dash_html
    assert "Pune" in dash_html and "Mumbai" in dash_html and "Nashik" in dash_html

    # Authorized Voice Status Data contains only real citizen records (is_demo: false)
    match = re.search(
        r'<script type="application/json" id="citizenVoiceStatusData">(.*?)</script>',
        dash_html,
        re.DOTALL,
    )
    voice_records = json.loads(match.group(1))
    assert len(voice_records) == 3
    assert all(rec["is_demo"] is False for rec in voice_records)

    # Citizen opens detail page for their own complaint
    detail_resp = client.get(loc1)
    assert detail_resp.status_code == 200
    detail_html = detail_resp.get_data(as_text=True)
    assert docs[0]["complaint_code"] in detail_html
    assert "Deep pothole on main road near Kothrud bus stop causing vehicle damage." in detail_html
    assert "Road repair team inspecting Kothrud site." in detail_html
    assert 'data-lat="18.5074"' in detail_html
    assert 'data-lon="73.8077"' in detail_html
    assert "2026-12-21 06:00 UTC" in detail_html
    assert docs[0]["image_path"] in detail_html


def test_cross_citizen_isolation_prevents_viewing_other_citizens_complaints(isolated_env):
    app = isolated_env["app"]
    db = isolated_env["db"]

    citizen_a, _ = _create_logged_in_citizen(
        app, db, full_name="Citizen Alpha", email="alpha@example.com", city="Mumbai"
    )
    detail_url_a = _submit_complaint(
        citizen_a,
        {
            "language": "en",
            "category": "Drainage",
            "city": "Mumbai",
            "locality": "Bandra",
            "description": "Private lane drainage chamber overflowing near school gate.",
            "latitude": "19.059600",
            "longitude": "72.829500",
            "location_source": "map_pin",
        },
    )

    citizen_b, _ = _create_logged_in_citizen(
        app, db, full_name="Citizen Beta", email="beta@example.com", city="Pune"
    )

    # Citizen B's dashboard must not show Citizen A's complaint or count it
    b_dash = citizen_b.get("/citizen/dashboard").get_data(as_text=True)
    assert "No complaints submitted yet" in b_dash
    assert "Private lane drainage chamber" not in b_dash
    assert "Bandra" not in b_dash

    # Citizen B attempting to visit Citizen A's detail URL directly receives 404
    forbidden_detail = citizen_b.get(detail_url_a)
    assert forbidden_detail.status_code == 404
    forbidden_html = forbidden_detail.get_data(as_text=True)
    assert "Complaint Not Found" in forbidden_html
    assert "Private lane drainage chamber" not in forbidden_html

    # Malformed or nonexistent IDs return 404 gracefully
    assert citizen_b.get("/citizen/complaints/not-a-valid-id").status_code == 404
    assert citizen_b.get(f"/citizen/complaints/{ObjectId()}").status_code == 404
