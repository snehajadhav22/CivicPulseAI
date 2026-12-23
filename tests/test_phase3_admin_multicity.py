"""
Phase 3 - Single Admin, Multi-City Dashboard automated tests:
Verifies one admin account managing All Cities, Mumbai, Pune, and Nashik separately,
with strict backend enforcement across dashboard, complaints, detail GET/POST, map,
analytics, duplicate review (both complaints must match city), activity logs, CSV export,
navigation persistence, and remember-last-city across login/logout.
Strictly isolated to 'civicpulse_test_db'.
"""

import json
import re
from datetime import datetime, timezone
import pytest
from app.db.schema import create_admin_user

CSRF_INPUT_REGEX = re.compile(
    r'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"',
    re.IGNORECASE,
)


def _extract_csrf_token(html_text: str) -> str:
    match = CSRF_INPUT_REGEX.search(html_text)
    assert match is not None, "Expected hidden csrf_token input in HTML response."
    return match.group(1)


@pytest.fixture()
def multicity_env(test_app, test_db):
    assert test_db.name == "civicpulse_test_db"
    return {"app": test_app, "db": test_db}


def _register_and_login_citizen(app, db, name, email, city):
    c = app.test_client()
    reg_csrf = _extract_csrf_token(c.get("/register").get_data(as_text=True))
    c.post(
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
    login_csrf = _extract_csrf_token(c.get("/login").get_data(as_text=True))
    c.post("/login", data={"csrf_token": login_csrf, "email": email, "password": "Password123"})
    return c


def _submit_complaint(client, payload):
    csrf = _extract_csrf_token(client.get("/citizen/submit").get_data(as_text=True))
    resp = client.post("/citizen/submit", data={"csrf_token": csrf, **payload}, follow_redirects=False)
    assert resp.status_code == 302
    return resp.headers["Location"]


def _login_single_admin(app, email="single.admin@civicpulse.local", password="AdminPassword123"):
    c = app.test_client()
    csrf = _extract_csrf_token(c.get("/login").get_data(as_text=True))
    resp = c.post(
        "/login",
        data={"csrf_token": csrf, "email": email, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/admin/dashboard")
    return c


def test_select_city_rbac_csrf_and_validation(multicity_env):
    app = multicity_env["app"]
    db = multicity_env["db"]
    create_admin_user(db, "Single Admin", "single.admin@civicpulse.local", "AdminPassword123", "Mumbai")

    # Citizen cannot call select-city (403)
    citizen = _register_and_login_citizen(app, db, "Citizen Viewer", "cv@example.com", "Pune")
    c_csrf = _extract_csrf_token(citizen.get("/citizen/dashboard").get_data(as_text=True))
    assert citizen.post("/admin/select-city", data={"csrf_token": c_csrf, "city": "Pune"}).status_code == 403

    # Admin missing CSRF -> 400; invalid city -> 400
    admin = _login_single_admin(app)
    assert admin.post("/admin/select-city", data={"city": "Pune"}).status_code == 400
    a_csrf = _extract_csrf_token(admin.get("/admin/dashboard").get_data(as_text=True))
    assert admin.post("/admin/select-city", data={"csrf_token": a_csrf, "city": "Nagpur"}).status_code == 400


def test_single_admin_multicity_isolation_persistence_and_all_cities(multicity_env):
    app = multicity_env["app"]
    db = multicity_env["db"]

    # Create ONE admin account with home city='Mumbai' (must never be overwritten)
    admin_info = create_admin_user(
        db, "Master Admin", "single.admin@civicpulse.local", "AdminPassword123", "Mumbai"
    )
    assert db.users.count_documents({"role": "admin"}) == 1

    # Seed complaints across Mumbai, Pune, and Nashik
    c_mum = _register_and_login_citizen(app, db, "Mumbai Citizen", "mum@example.com", "Mumbai")
    c_pun = _register_and_login_citizen(app, db, "Pune Citizen", "pun@example.com", "Pune")
    c_nsk = _register_and_login_citizen(app, db, "Nashik Citizen", "nsk@example.com", "Nashik")

    _submit_complaint(
        c_mum,
        {
            "language": "en",
            "category": "Water Supply and Leakage",
            "city": "Mumbai",
            "locality": "Dadar West",
            "description": "Mumbai main water pipeline leak near railway bridge.",
            "latitude": "19.0178",
            "longitude": "72.8478",
        },
    )
    _submit_complaint(
        c_pun,
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Kothrud",
            "description": "Pune Kothrud road pothole blocking bus lane.",
            "latitude": "18.5074",
            "longitude": "73.8077",
        },
    )
    _submit_complaint(
        c_pun,
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Karve Nagar",
            "description": "Second Pune pothole near Karve Nagar bus stand.",
            "latitude": "18.4900",
            "longitude": "73.8200",
        },
    )
    _submit_complaint(
        c_nsk,
        {
            "language": "mr",
            "category": "Streetlights",
            "city": "Nashik",
            "locality": "Panchavati",
            "description": "नाशिक पंचवटी चौकातील पथदिवे बंद आहेत.",
            "latitude": "20.0085",
            "longitude": "73.7922",
        },
    )

    mum_doc = db.complaints.find_one({"city": "Mumbai"})
    pun_docs = list(db.complaints.find({"city": "Pune"}).sort("created_at", 1))
    nsk_doc = db.complaints.find_one({"city": "Nashik"})

    # Add same-city (Pune+Pune) and cross-city (Pune+Mumbai) duplicate suggestions
    now = datetime.now(timezone.utc)
    pune_pair_id = db.duplicate_suggestions.insert_one(
        {
            "new_complaint_id": pun_docs[1]["_id"],
            "existing_complaint_id": pun_docs[0]["_id"],
            "text_similarity": 0.88,
            "distance_meters": 220.0,
            "time_diff_hours": 1.0,
            "review_status": "Pending",
            "reviewed_by": None,
            "reviewed_at": None,
            "created_at": now,
        }
    ).inserted_id
    cross_pair_id = db.duplicate_suggestions.insert_one(
        {
            "new_complaint_id": pun_docs[0]["_id"],
            "existing_complaint_id": mum_doc["_id"],
            "text_similarity": 0.72,
            "distance_meters": 120000.0,
            "time_diff_hours": 2.0,
            "review_status": "Pending",
            "reviewed_by": None,
            "reviewed_at": None,
            "created_at": now,
        }
    ).inserted_id

    # First-time login must default to All Cities
    admin = _login_single_admin(app)
    dash_all = admin.get("/admin/dashboard").get_data(as_text=True)
    assert "Active Scope: All Cities" in dash_all
    kpis_all = re.findall(r'<div class="h2 fw-bold[^"]*">(\d+)</div>', dash_all)
    assert kpis_all == ["4", "4", "0", "0", "0", "0"]

    # Create activity logs in Mumbai and Pune while in All Cities
    csrf = _extract_csrf_token(dash_all)
    assert (
        admin.post(
            f"/admin/complaints/{mum_doc['_id']}",
            data={
                "csrf_token": csrf,
                "action_type": "update",
                "status": "Under Review",
                "assigned_department": "Water Supply & Sewerage",
                "assigned_staff": "Field Supervisor C",
                "remarks": "Mumbai pipeline inspection assigned.",
            },
        ).status_code
        == 302
    )
    assert (
        admin.post(
            f"/admin/complaints/{pun_docs[0]['_id']}",
            data={
                "csrf_token": csrf,
                "action_type": "update",
                "status": "In Progress",
                "assigned_department": "Roads & Traffic Engineering",
                "assigned_staff": "Junior Engineer B",
                "remarks": "Pune road repair crew dispatched.",
            },
        ).status_code
        == 302
    )

    # Switch single admin workspace to Pune
    switch_resp = admin.post(
        "/admin/select-city",
        data={"csrf_token": csrf, "city": "Pune", "next": "/admin/dashboard"},
        follow_redirects=False,
    )
    assert switch_resp.status_code == 302
    assert switch_resp.headers["Location"].endswith("/admin/dashboard")

    # Verify Pune scope across ALL admin pages
    dash_pune = admin.get("/admin/dashboard").get_data(as_text=True)
    assert "Active Scope: Pune" in dash_pune
    assert "Dadar West" not in dash_pune
    assert "Panchavati" not in dash_pune
    assert "Kothrud" in dash_pune
    kpis_pune = re.findall(r'<div class="h2 fw-bold[^"]*">(\d+)</div>', dash_pune)
    # 2 Pune total: 1 Submitted, 0 Under Review, 1 In Progress, 0 Resolved, 0 High
    assert kpis_pune == ["2", "1", "0", "1", "0", "0"]

    # Tampering ?city=Mumbai on /admin/complaints must NOT bypass Pune scope
    comp_pune = admin.get("/admin/complaints?city=Mumbai").get_data(as_text=True)
    assert "Showing 2 of 2 matching (2 total)" in comp_pune
    assert "Dadar West" not in comp_pune
    assert "Kothrud" in comp_pune and "Karve Nagar" in comp_pune

    # Cross-city detail GET and POST must be blocked securely while scoped to Pune
    assert admin.get(f"/admin/complaints/{mum_doc['_id']}").status_code == 404
    assert admin.get(f"/admin/complaints/{nsk_doc['_id']}").status_code == 404
    cross_post = admin.post(
        f"/admin/complaints/{mum_doc['_id']}",
        data={
            "csrf_token": csrf,
            "action_type": "update",
            "status": "Resolved",
            "assigned_department": "Water Supply & Sewerage",
            "assigned_staff": "Unassigned",
        },
    )
    assert cross_post.status_code == 404
    assert db.complaints.find_one({"_id": mum_doc["_id"]})["status"] == "Under Review"

    # Pune Map JSON contains ONLY Pune pins and centers on Pune
    map_pune = admin.get("/admin/map").get_data(as_text=True)
    assert 'data-active-city="Pune"' in map_pune
    map_items = json.loads(
        re.search(r'<script type="application/json" id="adminMapData">(.*?)</script>', map_pune, re.DOTALL).group(1)
    )
    assert len(map_items) == 2
    assert {item["city"] for item in map_items} == {"Pune"}

    # Pune Analytics contains ONLY Pune
    ana_pune = admin.get("/admin/analytics").get_data(as_text=True)
    ana_json = json.loads(
        re.search(r'<script type="application/json" id="adminAnalyticsData">(.*?)</script>', ana_pune, re.DOTALL).group(1)
    )
    assert ana_json["total_records"] == 2
    assert ana_json["by_city"] == {"labels": ["Pune"], "counts": [2]}

    # Activity Log shows ONLY Pune logs, never Mumbai logs
    logs_pune = admin.get("/admin/activity-log").get_data(as_text=True)
    assert pun_docs[0]["complaint_code"] in logs_pune
    assert mum_doc["complaint_code"] not in logs_pune
    assert "Mumbai pipeline inspection" not in logs_pune

    # Duplicate Review shows ONLY same-city Pune+Pune pair; cross-city Pune+Mumbai hidden & blocked on POST
    dup_pune = admin.get("/admin/duplicates").get_data(as_text=True)
    assert pun_docs[1]["complaint_code"] in dup_pune
    assert mum_doc["complaint_code"] not in dup_pune
    cross_dup_post = admin.post(
        "/admin/duplicates",
        data={"csrf_token": csrf, "pair_id": str(cross_pair_id), "decision": "Not Duplicate"},
    )
    assert cross_dup_post.status_code == 400
    assert db.duplicate_suggestions.find_one({"_id": cross_pair_id})["review_status"] == "Pending"
    assert (
        admin.post(
            "/admin/duplicates",
            data={"csrf_token": csrf, "pair_id": str(pune_pair_id), "decision": "Not Duplicate"},
            follow_redirects=False,
        ).status_code
        == 302
    )
    assert db.duplicate_suggestions.find_one({"_id": pune_pair_id})["review_status"] == "Not Duplicate"

    # CSV Export ignores forged city=Mumbai and exports ONLY Pune records
    csv_resp = admin.post("/admin/export-csv", data={"csrf_token": csrf, "city": "Mumbai"})
    assert csv_resp.status_code == 200
    csv_text = csv_resp.get_data(as_text=True)
    assert "Kothrud" in csv_text
    assert "Dadar West" not in csv_text
    assert "Panchavati" not in csv_text

    # Logout and re-login with the SAME single admin -> remembers Pune automatically without touching user['city']
    admin.post("/logout", data={"csrf_token": csrf})
    admin_relogin = _login_single_admin(app)
    dash_after_relogin = admin_relogin.get("/admin/dashboard").get_data(as_text=True)
    assert "Active Scope: Pune" in dash_after_relogin
    relogin_kpis = re.findall(r'<div class="h2 fw-bold[^"]*">(\d+)</div>', dash_after_relogin)
    assert relogin_kpis == ["2", "1", "0", "1", "0", "0"]

    stored_admin = db.users.find_one({"email": "single.admin@civicpulse.local"})
    assert stored_admin["city"] == "Mumbai"
    assert stored_admin["last_selected_city"] == "Pune"
    assert str(stored_admin["_id"]) == admin_info["id"]
    assert db.users.count_documents({"role": "admin"}) == 1

    # Switch to Nashik -> only Nashik data; verify switching away from another city's detail redirects safely
    relogin_csrf = _extract_csrf_token(dash_after_relogin)
    detail_redirect = admin_relogin.post(
        "/admin/select-city",
        data={
            "csrf_token": relogin_csrf,
            "city": "Nashik",
            "next": f"/admin/complaints/{pun_docs[0]['_id']}",
        },
        follow_redirects=False,
    )
    assert detail_redirect.status_code == 302
    assert detail_redirect.headers["Location"].endswith("/admin/complaints")

    nashik_dash = admin_relogin.get("/admin/dashboard").get_data(as_text=True)
    assert "Active Scope: Nashik" in nashik_dash
    assert re.findall(r'<div class="h2 fw-bold[^"]*">(\d+)</div>', nashik_dash) == ["1", "1", "0", "0", "0", "0"]

    # Switch back to All Cities -> 4 total: 2 Submitted (Pune #2 + Nashik), 1 Under Review (Mumbai), 1 In Progress (Pune #1)
    admin_relogin.post("/admin/select-city", data={"csrf_token": relogin_csrf, "city": "all"})
    all_again_dash = admin_relogin.get("/admin/dashboard").get_data(as_text=True)
    assert "Active Scope: All Cities" in all_again_dash
    assert re.findall(r'<div class="h2 fw-bold[^"]*">(\d+)</div>', all_again_dash) == ["4", "2", "1", "1", "0", "0"]
