"""
Phase 4 - Steps 4 & 5 comprehensive tests (isolated to 'civicpulse_test_db'):
- Conservative duplicate complaint detection (same-city, <= 500 m, <= 72 h, TF-IDF cosine)
- Cross-city, >500 m distance, >72 h time window, missing coords, invalid inputs, repeat prevention
- Human-in-the-loop duplicate review without auto-merging
- Flask ML integration (cached model loading, EN/HI/MR predictions, failure fallback,
  citizen final_category preservation, Pending final_priority preservation, existing records untouched)
- Citizen/Admin RBAC, cross-citizen isolation, cross-city admin filtering, and CSRF protection.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from bson import ObjectId
import pytest

from app.db.schema import create_admin_user
from app.services.duplicate_service import detect_and_store_duplicate_suggestions
from app.services.ml_service import predict_complaint_suggestions
from ml_pipeline.duplicate_detector import (
    compute_text_similarity,
    find_duplicate_candidates,
)
from ml_pipeline.preprocessing import ALLOWED_PRIORITIES, CORE_CATEGORIES

CSRF_INPUT_REGEX = re.compile(
    r'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"',
    re.IGNORECASE,
)


def _extract_csrf_token(html_text: str) -> str:
    match = CSRF_INPUT_REGEX.search(html_text)
    assert match is not None, "Expected hidden csrf_token input in HTML response."
    return match.group(1)


@pytest.fixture()
def phase4_env(test_app, test_db, tmp_path, monkeypatch):
    assert test_db.name == "civicpulse_test_db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setitem(test_app.config, "UPLOAD_FOLDER", str(upload_dir))
    return {"app": test_app, "db": test_db, "upload_dir": upload_dir}


def _register_and_login_citizen(app, db, name, email, city="Pune"):
    client = app.test_client()
    reg_csrf = _extract_csrf_token(client.get("/register").get_data(as_text=True))
    client.post(
        "/register",
        data={
            "csrf_token": reg_csrf,
            "full_name": name,
            "email": email,
            "city": city,
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    user_doc = db.users.find_one({"email": email})
    login_csrf = _extract_csrf_token(client.get("/login").get_data(as_text=True))
    client.post("/login", data={"csrf_token": login_csrf, "email": email, "password": "Password123"})
    return client, user_doc


def _login_admin(app, db, email="admin.p4@civicpulse.local"):
    admin_info = create_admin_user(db, "Commissioner P4", email, "AdminPass123", "Mumbai")
    client = app.test_client()
    csrf = _extract_csrf_token(client.get("/login").get_data(as_text=True))
    resp = client.post(
        "/login",
        data={"csrf_token": csrf, "email": email, "password": "AdminPass123"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    return client, admin_info


def _submit_complaint(client, payload):
    csrf = _extract_csrf_token(client.get("/citizen/submit").get_data(as_text=True))
    resp = client.post("/citizen/submit", data={"csrf_token": csrf, **payload}, follow_redirects=False)
    assert resp.status_code == 302
    return resp.headers["Location"]


# ---------------------------------------------------------------------------
# PART F.1: Duplicate Detection Unit & End-to-End Tests
# ---------------------------------------------------------------------------

def test_duplicate_detector_respects_city_distance_time_missing_and_invalid_inputs():
    now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    new_doc = {
        "_id": ObjectId(),
        "complaint_code": "CP-2026-09001",
        "city": "Pune",
        "language": "en",
        "description": "Deep pothole near Karve Statue causing traffic jam and vehicle skids.",
        "location": {"type": "Point", "coordinates": [73.8077, 18.5074]},
        "created_at": now,
    }

    same_nearby = {
        "_id": ObjectId(),
        "complaint_code": "CP-2026-09000",
        "city": "Pune",
        "language": "en",
        "description": "Large pothole near Karve Statue junction causing traffic slowdown and skids.",
        # ~120 meters north
        "location": {"type": "Point", "coordinates": [73.8077, 18.5085]},
        "created_at": now - timedelta(hours=4),
    }
    diff_city_same_text = {
        **same_nearby,
        "_id": ObjectId(),
        "complaint_code": "CP-2026-09002",
        "city": "Mumbai",
    }
    too_far_same_city = {
        **same_nearby,
        "_id": ObjectId(),
        "complaint_code": "CP-2026-09003",
        # ~2.5 km east
        "location": {"type": "Point", "coordinates": [73.8320, 18.5074]},
    }
    outside_time_window = {
        **same_nearby,
        "_id": ObjectId(),
        "complaint_code": "CP-2026-09004",
        "created_at": now - timedelta(hours=80),
    }
    missing_coords = {
        **same_nearby,
        "_id": ObjectId(),
        "complaint_code": "CP-2026-09005",
        "location": None,
    }
    invalid_data = {
        "_id": ObjectId(),
        "city": "Pune",
        "description": "",
        "location": {"type": "Point", "coordinates": ["bad", None]},
        "created_at": "not-a-date",
    }

    matches = find_duplicate_candidates(
        new_complaint=new_doc,
        candidate_complaints=[
            same_nearby,
            diff_city_same_text,
            too_far_same_city,
            outside_time_window,
            missing_coords,
            invalid_data,
        ],
    )
    assert len(matches) == 1
    assert matches[0]["existing_complaint_code"] == "CP-2026-09000"
    assert matches[0]["distance_meters"] <= 500.0
    assert matches[0]["time_diff_hours"] <= 72.0
    assert matches[0]["text_similarity"] >= 0.45

    # Missing coordinates or empty description on new complaint yields [] safely
    assert find_duplicate_candidates({**new_doc, "location": None}, [same_nearby]) == []
    assert find_duplicate_candidates({**new_doc, "description": ""}, [same_nearby]) == []
    assert compute_text_similarity("", "en", "valid complaint text", "en") == 0.0


def test_duplicate_suggestion_persistence_repeat_prevention_and_human_review(phase4_env):
    app, db = phase4_env["app"], phase4_env["db"]

    c1, _ = _register_and_login_citizen(app, db, "Citizen One", "dup1@example.com", "Pune")
    c2, _ = _register_and_login_citizen(app, db, "Citizen Two", "dup2@example.com", "Pune")

    _submit_complaint(
        c1,
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Kothrud",
            "description": "Deep crater-like pothole on Karve Road causing two-wheeler accidents.",
            "latitude": "18.507400",
            "longitude": "73.807700",
            "location_source": "map_pin",
            "input_mode": "text",
        },
    )
    _submit_complaint(
        c2,
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Kothrud",
            "description": "Dangerous deep pothole on Karve Road causing two-wheeler skids and accidents.",
            # ~100 meters away
            "latitude": "18.508300",
            "longitude": "73.807700",
            "location_source": "gps",
            "input_mode": "text",
        },
    )

    suggestions = list(db.duplicate_suggestions.find())
    assert len(suggestions) == 1
    pair = suggestions[0]
    assert pair["review_status"] == "Pending"
    assert pair["distance_meters"] <= 500.0
    assert pair["time_diff_hours"] <= 72.0
    assert 0.45 <= pair["text_similarity"] <= 1.0

    # Repeat invocation must NOT insert duplicate suggestion records (in either direction)
    docs = list(db.complaints.find().sort("created_at", 1))
    assert detect_and_store_duplicate_suggestions(db, docs[1]) == []
    assert detect_and_store_duplicate_suggestions(db, docs[0]) == []
    assert db.duplicate_suggestions.count_documents({}) == 1

    # Admin inspects complaint detail & duplicates queue, then confirms duplicate without merging
    admin_client, _ = _login_admin(app, db)
    detail_html = admin_client.get(f"/admin/complaints/{docs[1]['_id']}").get_data(as_text=True)
    assert docs[0]["complaint_code"] in detail_html
    assert "Possible Duplicate Suggestions" in detail_html

    dup_html = admin_client.get("/admin/duplicates").get_data(as_text=True)
    assert docs[0]["complaint_code"] in dup_html
    assert docs[1]["complaint_code"] in dup_html
    dup_csrf = _extract_csrf_token(dup_html)

    review_resp = admin_client.post(
        "/admin/duplicates",
        data={
            "csrf_token": dup_csrf,
            "pair_id": str(pair["_id"]),
            "decision": "Confirmed Duplicate",
        },
        follow_redirects=False,
    )
    assert review_resp.status_code == 302
    assert db.duplicate_suggestions.find_one({"_id": pair["_id"]})["review_status"] == "Confirmed Duplicate"
    # Both complaints remain independent (no auto-merge, deletion, or auto-rejection)
    assert db.complaints.count_documents({}) == 2
    for d in db.complaints.find():
        assert d["status"] == "Submitted"
        assert d["duplicate_of"] is None


# ---------------------------------------------------------------------------
# PART F.2: ML Integration, Preservation & Graceful Failure Tests
# ---------------------------------------------------------------------------

def test_ml_integration_multilingual_preserves_citizen_category_priority_and_existing_records(
    phase4_env, tmp_path
):
    app, db = phase4_env["app"], phase4_env["db"]
    client, user_doc = _register_and_login_citizen(app, db, "Meera Joshi", "ml@example.com", "Nashik")

    # Insert a pre-existing legacy complaint with null ML fields; confirm it is NEVER bulk-mutated
    legacy_id = db.complaints.insert_one(
        {
            "complaint_code": "CP-2026-00099",
            "user_id": user_doc["_id"],
            "language": "en",
            "description": "Legacy water supply complaint inserted before ML integration.",
            "city": "Nashik",
            "locality": "Panchavati",
            "address_note": None,
            "location": {"type": "Point", "coordinates": [73.7922, 20.0085]},
            "location_source": "manual",
            "location_captured_at": None,
            "image_path": None,
            "input_mode": "text",
            "predicted_category": None,
            "final_category": "Water Supply and Leakage",
            "predicted_priority": None,
            "final_priority": "Pending",
            "assigned_department": "Unassigned",
            "assigned_staff": "Unassigned",
            "is_overdue": False,
            "is_escalated": False,
            "status": "Submitted",
            "status_history": [
                {
                    "status": "Submitted",
                    "remarks": "Complaint submitted by citizen.",
                    "updated_by": "citizen",
                    "timestamp": datetime.now(timezone.utc),
                }
            ],
            "assignment_history": [],
            "duplicate_of": None,
            "created_at": datetime.now(timezone.utc) - timedelta(days=10),
            "updated_at": datetime.now(timezone.utc) - timedelta(days=10),
        }
    ).inserted_id

    # Citizen selects "Other / Unsure" explicitly across EN/HI/MR; ML must NOT overwrite final_category or final_priority
    for lang, desc in (
        ("en", "Exposed live electric cable sparking on broken streetlight pole at Gangapur Road"),
        ("hi", "अस्पताल के पास सड़ते हुए कचरे का बड़ा ढेर सड़क पर फैल गया है।"),
        ("mr", "मुख्य पिण्याच्या पाण्याची जलवाहिनी फुटल्यामुळे रस्त्यावर पाणी साचले आहे."),
    ):
        loc = _submit_complaint(
            client,
            {
                "language": lang,
                "category": "Other / Unsure",
                "city": "Nashik",
                "locality": "Gangapur Road",
                "description": desc,
                "latitude": "20.011200",
                "longitude": "73.749500",
                "location_source": "manual",
                "input_mode": "text",
            },
        )
        detail_html = client.get(loc).get_data(as_text=True)
        assert "Automated Triage Suggestion (Advisory Only)" in detail_html

    # Confirm legacy complaint remained untouched
    legacy_after = db.complaints.find_one({"_id": legacy_id})
    assert legacy_after["predicted_category"] is None
    assert legacy_after["predicted_priority"] is None

    new_docs = list(db.complaints.find({"_id": {"$ne": legacy_id}}))
    assert len(new_docs) == 3
    for doc in new_docs:
        assert doc["citizen_category"] == "Other / Unsure"
        assert doc["final_category"] == "Other / Unsure"
        assert doc["final_priority"] == "Pending"
        assert doc["predicted_category"] in CORE_CATEGORIES
        assert doc["predicted_priority"] in ALLOWED_PRIORITIES

    # Graceful failure when models dir does not contain artifacts
    missing_res = predict_complaint_suggestions(
        "Large water main burst outside school gate in Nashik",
        language="en",
        models_dir=tmp_path / "nonexistent_models",
    )
    assert missing_res["available"] is False
    assert missing_res["predicted_category"] is None
    assert missing_res["predicted_priority"] is None


def test_citizen_suggestion_endpoint_fallback_and_admin_explicit_approval(phase4_env, monkeypatch):
    app, db = phase4_env["app"], phase4_env["db"]
    client, _ = _register_and_login_citizen(app, db, "Rohan Patil", "suggest@example.com", "Mumbai")
    csrf = _extract_csrf_token(client.get("/citizen/submit").get_data(as_text=True))

    # Empty/short description handled safely
    bad_resp = client.post(
        "/citizen/api/ml-suggest",
        headers={"X-CSRFToken": csrf},
        json={"description": "too short", "language": "en"},
    )
    assert bad_resp.status_code == 400
    assert bad_resp.get_json()["available"] is False

    # Valid multilingual preview works without saving anything
    ok_resp = client.post(
        "/citizen/api/ml-suggest",
        headers={"X-CSRFToken": csrf},
        json={
            "description": "Open uncovered manhole overflowing sewage on pedestrian footpath near Dadar",
            "language": "en",
        },
    )
    assert ok_resp.status_code == 200
    body = ok_resp.get_json()
    assert body["available"] is True
    assert body["predicted_category"] in CORE_CATEGORIES
    assert body["predicted_priority"] in ALLOWED_PRIORITIES
    assert db.complaints.count_documents({}) == 0

    # Submission still succeeds even if predict_complaint_suggestions fails unexpectedly
    monkeypatch.setattr(
        "app.services.complaint_service.predict_complaint_suggestions",
        lambda *_args, **_kwargs: {
            "available": False,
            "predicted_category": None,
            "predicted_priority": None,
        },
    )
    loc = _submit_complaint(
        client,
        {
            "language": "en",
            "category": "Drainage",
            "city": "Mumbai",
            "locality": "Dadar East",
            "description": "Stormwater drain overflowing near Dadar East station road.",
            "latitude": "19.017800",
            "longitude": "72.847800",
            "location_source": "manual",
            "input_mode": "text",
        },
    )
    comp = db.complaints.find_one({})
    assert comp["predicted_category"] is None
    assert comp["final_category"] == "Drainage"
    assert comp["final_priority"] == "Pending"

    # Admin explicitly approves final category & priority in admin workflow
    admin_client, _ = _login_admin(app, db)
    admin_detail_url = f"/admin/complaints/{comp['_id']}"
    adm_html = admin_client.get(admin_detail_url).get_data(as_text=True)
    adm_csrf = _extract_csrf_token(adm_html)
    upd_resp = admin_client.post(
        admin_detail_url,
        data={
            "csrf_token": adm_csrf,
            "action_type": "update",
            "status": "Under Review",
            "assigned_department": "Stormwater Drainage",
            "assigned_staff": "Ward Inspector A",
            "final_category": "Drainage",
            "final_priority": "High",
            "remarks": "Verified field inspection.",
        },
        follow_redirects=False,
    )
    assert upd_resp.status_code == 302
    updated = db.complaints.find_one({"_id": comp["_id"]})
    assert updated["final_category"] == "Drainage"
    assert updated["final_priority"] == "High"
    assert updated["citizen_category"] == "Drainage"


# ---------------------------------------------------------------------------
# PART F.3: Security, RBAC, Isolation, Cross-City Scoping & CSRF Tests
# ---------------------------------------------------------------------------

def test_phase4_security_rbac_csrf_cross_citizen_and_cross_city_isolation(phase4_env):
    app, db = phase4_env["app"], phase4_env["db"]

    c_mum, _ = _register_and_login_citizen(app, db, "Mum Citizen", "cmum@example.com", "Mumbai")
    c_pun, _ = _register_and_login_citizen(app, db, "Pun Citizen", "cpun@example.com", "Pune")

    # Submit a Pune duplicate pair + Mumbai complaint
    loc_p1 = _submit_complaint(
        c_pun,
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Baner",
            "description": "Huge pothole on Baner main road creating danger for riders.",
            "latitude": "18.559000",
            "longitude": "73.786800",
            "location_source": "manual",
            "input_mode": "text",
        },
    )
    _submit_complaint(
        c_pun,
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Baner",
            "description": "Large dangerous pothole on Baner main road troubling two-wheeler riders.",
            "latitude": "18.559400",
            "longitude": "73.786900",
            "location_source": "manual",
            "input_mode": "text",
        },
    )

    pune_id = loc_p1.rsplit("/", 1)[-1]
    # Cross-citizen isolation: Mumbai citizen cannot view Pune citizen's complaint detail
    assert c_mum.get(f"/citizen/complaints/{pune_id}").status_code == 404

    # RBAC & CSRF on /citizen/api/ml-suggest
    anon = app.test_client()
    assert anon.post("/citizen/api/ml-suggest", json={"description": "valid long description here"}).status_code == 400
    assert anon.get("/admin/duplicates").status_code == 302
    assert c_mum.post("/admin/duplicates", data={"pair_id": "x", "decision": "Not Duplicate"}).status_code == 400
    assert c_mum.get("/admin/duplicates").status_code == 403

    # With valid CSRF token but missing permission: admin cannot use citizen ML suggest, citizen cannot use admin review
    admin_client, _ = _login_admin(app, db)
    adm_csrf = _extract_csrf_token(admin_client.get("/admin/dashboard").get_data(as_text=True))
    assert admin_client.post(
        "/citizen/api/ml-suggest",
        headers={"X-CSRFToken": adm_csrf},
        json={"description": "Exposed cable on main road junction causing danger"},
    ).status_code == 403

    mum_csrf = _extract_csrf_token(c_mum.get("/citizen/submit").get_data(as_text=True))
    assert c_mum.post(
        "/citizen/api/ml-suggest",
        data={"description": "Valid description with no CSRF header or form field"},
    ).status_code == 400
    assert c_mum.post(
        "/admin/duplicates",
        data={"csrf_token": mum_csrf, "pair_id": str(ObjectId()), "decision": "Not Duplicate"},
    ).status_code == 403

    # Admin city isolation: switch admin to Mumbai -> Pune duplicate suggestion is hidden and blocked
    pune_pair = db.duplicate_suggestions.find_one({})
    assert pune_pair is not None
    admin_client.post("/admin/select-city", data={"csrf_token": adm_csrf, "city": "Mumbai"})

    mum_dups_html = admin_client.get("/admin/duplicates").get_data(as_text=True)
    assert "cpun@example.com" not in mum_dups_html
    assert "Baner" not in mum_dups_html

    blocked_review = admin_client.post(
        "/admin/duplicates",
        data={
            "csrf_token": adm_csrf,
            "pair_id": str(pune_pair["_id"]),
            "decision": "Confirmed Duplicate",
        },
    )
    assert blocked_review.status_code == 400
    assert db.duplicate_suggestions.find_one({"_id": pune_pair["_id"]})["review_status"] == "Pending"
