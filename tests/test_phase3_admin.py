"""
Phase 3 - Module 12 automated tests:
Admin Dashboard, Search/Filter/Sort/Pagination, Detail & Status Updates,
Status History preservation, Option A Department/Staff Assignment, Escalation,
Activity Logs, Admin Map, Google Maps Navigation, Live Analytics, Duplicates Review,
and Sanitized CSV Export. Strictly isolated to 'civicpulse_test_db'.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from bson import ObjectId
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
def admin_env(test_app, test_db):
    assert test_db.name == "civicpulse_test_db"
    return {"app": test_app, "db": test_db}


def _register_and_login_citizen(app, db, name, email, city="Pune"):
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
    user_doc = db.users.find_one({"email": email})
    login_csrf = _extract_csrf_token(c.get("/login").get_data(as_text=True))
    c.post("/login", data={"csrf_token": login_csrf, "email": email, "password": "Password123"})
    return c, user_doc


def _submit_citizen_complaint(client, payload):
    csrf = _extract_csrf_token(client.get("/citizen/submit").get_data(as_text=True))
    resp = client.post("/citizen/submit", data={"csrf_token": csrf, **payload}, follow_redirects=False)
    assert resp.status_code == 302
    return resp.headers["Location"]


def _login_admin(app, db, name="Municipal Commissioner", email="adm@civicpulse.local"):
    admin_info = create_admin_user(db, name, email, "AdminPass123", "Mumbai")
    c = app.test_client()
    csrf = _extract_csrf_token(c.get("/login").get_data(as_text=True))
    resp = c.post(
        "/login",
        data={"csrf_token": csrf, "email": email, "password": "AdminPass123"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/admin/dashboard")
    return c, admin_info


def test_admin_rbac_and_csrf_enforced_on_all_endpoints(admin_env):
    app = admin_env["app"]
    db = admin_env["db"]

    anon = app.test_client()
    for path in [
        "/admin/dashboard",
        "/admin/complaints",
        f"/admin/complaints/{ObjectId()}",
        "/admin/duplicates",
        "/admin/analytics",
        "/admin/map",
        "/admin/activity-log",
    ]:
        assert anon.get(path).status_code == 302

    citizen_client, _ = _register_and_login_citizen(app, db, "Citizen One", "c1@example.com")
    for path in [
        "/admin/dashboard",
        "/admin/complaints",
        f"/admin/complaints/{ObjectId()}",
        "/admin/duplicates",
        "/admin/analytics",
        "/admin/map",
        "/admin/activity-log",
    ]:
        assert citizen_client.get(path).status_code == 403

    admin_client, _ = _login_admin(app, db)
    assert admin_client.post("/admin/export-csv", data={"source": "complaints"}).status_code == 400
    assert admin_client.post("/admin/duplicates", data={"pair_id": "x", "decision": "Not Duplicate"}).status_code == 400


def test_admin_dashboard_search_filters_sorting_and_pagination(admin_env):
    app = admin_env["app"]
    db = admin_env["db"]

    c1, _ = _register_and_login_citizen(app, db, "Aarav One", "a1@example.com", "Pune")
    c2, _ = _register_and_login_citizen(app, db, "Meera Two", "m2@example.com", "Mumbai")

    _submit_citizen_complaint(
        c1,
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Kothrud",
            "description": "Large pothole near Karve Statue causing traffic congestion.",
            "latitude": "18.5074",
            "longitude": "73.8077",
        },
    )
    _submit_citizen_complaint(
        c1,
        {
            "language": "mr",
            "category": "Streetlights",
            "city": "Nashik",
            "locality": "Panchavati",
            "description": "मुख्य चौकाजवळचा पथदिवा गेल्या तीन दिवसांपासून बंद आहे.",
            "latitude": "20.0085",
            "longitude": "73.7922",
        },
    )
    _submit_citizen_complaint(
        c2,
        {
            "language": "hi",
            "category": "Water Supply and Leakage",
            "city": "Mumbai",
            "locality": "Dadar East",
            "description": "मुख्य सड़क पर पानी की पाइपलाइन से लगातार पानी बह रहा है।",
            "latitude": "19.0178",
            "longitude": "72.8478",
        },
    )
    _submit_citizen_complaint(
        c2,
        {
            "language": "en",
            "category": "Drainage",
            "city": "Mumbai",
            "locality": "Bandra",
            "description": "Stormwater drain blocked near Bandra station entrance.",
            "latitude": "19.0596",
            "longitude": "72.8295",
        },
    )

    # Mark one complaint overdue directly in test DB (preserving existing schema field)
    db.complaints.update_one({"locality": "Bandra"}, {"$set": {"is_overdue": True}})

    admin_client, _ = _login_admin(app, db)
    dash_html = admin_client.get("/admin/dashboard").get_data(as_text=True)
    assert "DEMO PREVIEW" not in dash_html
    assert "Admin PortalPreview" not in dash_html
    assert "a1@example.com" not in dash_html
    assert "password_hash" not in dash_html

    kpis = re.findall(r'<div class="h2 fw-bold[^"]*">(\d+)</div>', dash_html)
    # 4 total, 4 Submitted, 0 Under Review, 0 In Progress, 0 Resolved, 0 High Priority
    assert kpis == ["4", "4", "0", "0", "0", "0"]

    # Server pagination: per_page=3 => page 1 has 3 rows, page 2 has 1 row
    p1_html = admin_client.get("/admin/complaints?per_page=3&page=1").get_data(as_text=True)
    p2_html = admin_client.get("/admin/complaints?per_page=3&page=2").get_data(as_text=True)
    assert "Showing 3 of 4 matching (4 total)" in p1_html
    assert "Showing 1 of 4 matching (4 total)" in p2_html
    assert "Page 1 of 2" in p1_html
    assert "Page 2 of 2" in p2_html

    # City + overdue filters
    mumbai_html = admin_client.get("/admin/complaints?city=Mumbai").get_data(as_text=True)
    assert "Showing 2 of 2 matching (4 total)" in mumbai_html
    overdue_html = admin_client.get("/admin/complaints?overdue=1").get_data(as_text=True)
    assert "Showing 1 of 1 matching (4 total)" in overdue_html
    assert "Bandra" in overdue_html

    # Safe search query (regex metacharacters must not crash)
    search_html = admin_client.get("/admin/complaints?q=Karve.*[").get_data(as_text=True)
    assert "Showing 0 of 0 matching (4 total)" in search_html
    karve_html = admin_client.get("/admin/complaints?q=Karve").get_data(as_text=True)
    assert "Showing 1 of 1 matching (4 total)" in karve_html


def test_admin_detail_status_history_option_a_assignment_escalation_and_audit_log(admin_env):
    app = admin_env["app"]
    db = admin_env["db"]

    citizen_client, _ = _register_and_login_citizen(app, db, "Citizen Track", "track@example.com", "Pune")
    _submit_citizen_complaint(
        citizen_client,
        {
            "language": "en",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Kothrud",
            "description": "Severe pothole near Kothrud bus depot causing skids.",
            "latitude": "18.507400",
            "longitude": "73.807700",
            "location_source": "gps",
        },
    )
    doc = db.complaints.find_one({"locality": "Kothrud"})
    cid = str(doc["_id"])

    admin_client, admin_info = _login_admin(app, db, name="Chief Engineer Pune", email="chief@civicpulse.local")
    detail_resp = admin_client.get(f"/admin/complaints/{cid}")
    assert detail_resp.status_code == 200
    detail_html = detail_resp.get_data(as_text=True)
    assert doc["complaint_code"] in detail_html
    assert "https://www.google.com/maps/dir/?api=1&amp;destination=18.5074,73.8077&amp;travelmode=driving" in detail_html
    # Live mode must remove (DEMO) labels from staff options
    assert "Junior Engineer B (DEMO)" not in detail_html
    assert "Junior Engineer B" in detail_html

    csrf = _extract_csrf_token(detail_html)

    # Reject invalid status / department / DEMO-only staff name
    bad_post = admin_client.post(
        f"/admin/complaints/{cid}",
        data={
            "csrf_token": csrf,
            "action_type": "update",
            "status": "InventedStatus",
            "assigned_department": "Fake Dept",
            "assigned_staff": "Junior Engineer B (DEMO)",
        },
    )
    assert bad_post.status_code == 400

    # Update status + assign department & staff (include spoofed actor fields that must be ignored)
    upd_resp = admin_client.post(
        f"/admin/complaints/{cid}",
        data={
            "csrf_token": csrf,
            "action_type": "update",
            "status": "Under Review",
            "assigned_department": "Roads & Traffic Engineering",
            "assigned_staff": "Junior Engineer B",
            "remarks": "Field inspection scheduled.",
            "actor_name": "Spoofed Actor",
            "actor_id": str(ObjectId()),
        },
        follow_redirects=False,
    )
    assert upd_resp.status_code == 302
    assert upd_resp.headers["Location"].endswith(f"/admin/complaints/{cid}")

    updated = db.complaints.find_one({"_id": doc["_id"]})
    assert updated["status"] == "Under Review"
    assert updated["assigned_department"] == "Roads & Traffic Engineering"
    assert updated["assigned_staff"] == "Junior Engineer B"
    assert len(updated["status_history"]) == 2
    assert updated["status_history"][0]["status"] == "Submitted"
    assert updated["status_history"][1]["status"] == "Under Review"
    assert updated["status_history"][1]["updated_by"] == "Chief Engineer Pune"
    assert len(updated["assignment_history"]) == 1

    # Safeguard #3: submitting same status with escalate should NOT duplicate status_history entry
    esc_resp = admin_client.post(
        f"/admin/complaints/{cid}",
        data={
            "csrf_token": csrf,
            "action_type": "escalate",
            "status": "Under Review",
            "assigned_department": "Roads & Traffic Engineering",
            "assigned_staff": "Junior Engineer B",
            "remarks": "Escalated for urgent crew dispatch.",
        },
        follow_redirects=False,
    )
    assert esc_resp.status_code == 302
    after_esc = db.complaints.find_one({"_id": doc["_id"]})
    assert after_esc["is_escalated"] is True
    assert len(after_esc["status_history"]) == 2
    assert len(after_esc["assignment_history"]) == 1

    # Verify Resolution logs 'Resolution' action
    admin_client.post(
        f"/admin/complaints/{cid}",
        data={
            "csrf_token": csrf,
            "action_type": "update",
            "status": "Resolved",
            "assigned_department": "Roads & Traffic Engineering",
            "assigned_staff": "Junior Engineer B",
            "remarks": "Pothole repaired with asphalt.",
        },
    )

    logs = list(db.admin_activity_logs.find({"complaint_id": doc["_id"]}).sort([("timestamp", 1), ("_id", 1)]))
    action_types = [entry["action_type"] for entry in logs]
    assert action_types == ["Status Update", "Assignment", "Escalation", "Resolution"]
    assert all(str(entry["actor_id"]) == admin_info["id"] for entry in logs)
    assert all(entry["actor_name"] == "Chief Engineer Pune" for entry in logs)

    log_html = admin_client.get("/admin/activity-log").get_data(as_text=True)
    assert "Chief Engineer Pune" in log_html
    assert f"/admin/complaints/{cid}" in log_html
    assert "DEMO Audit Records" not in log_html

    # Invalid / nonexistent IDs return 404
    assert admin_client.get("/admin/complaints/not-valid-id").status_code == 404
    assert admin_client.get(f"/admin/complaints/{ObjectId()}").status_code == 404


def test_admin_map_analytics_csv_export_and_duplicates_review(admin_env):
    app = admin_env["app"]
    db = admin_env["db"]

    c1, _ = _register_and_login_citizen(app, db, "Citizen Map", "mapc@example.com", "Pune")
    _submit_citizen_complaint(
        c1,
        {
            "language": "en",
            "category": "Drainage",
            "city": "Pune",
            "locality": "=Baner Road",
            "description": "Blocked stormwater drain overflowing onto Baner main street.",
            "latitude": "18.559000",
            "longitude": "73.786800",
            "location_source": "map_pin",
        },
    )
    _submit_citizen_complaint(
        c1,
        {
            "language": "en",
            "category": "Drainage",
            "city": "Pune",
            "locality": "Baner",
            "description": "Stormwater drain blocked near Baner highway junction.",
            "latitude": "18.559200",
            "longitude": "73.787000",
            "location_source": "map_pin",
        },
    )
    docs = list(db.complaints.find().sort("created_at", 1))

    admin_client, admin_info = _login_admin(app, db)

    # 1. Live Admin Map
    map_html = admin_client.get("/admin/map").get_data(as_text=True)
    map_match = re.search(
        r'<script type="application/json" id="adminMapData">(.*?)</script>',
        map_html,
        re.DOTALL,
    )
    assert map_match is not None
    map_items = json.loads(map_match.group(1))
    assert len(map_items) == 2
    assert map_items[0]["is_demo"] is False
    assert "/admin/complaints/" in map_items[0]["detail_url"]
    # GeoJSON [longitude, latitude]
    assert map_items[1]["location"]["coordinates"] == [73.7868, 18.559]

    # 2. Live Analytics
    ana_html = admin_client.get("/admin/analytics").get_data(as_text=True)
    ana_match = re.search(
        r'<script type="application/json" id="adminAnalyticsData">(.*?)</script>',
        ana_html,
        re.DOTALL,
    )
    assert ana_match is not None
    analytics_payload = json.loads(ana_match.group(1))
    assert analytics_payload["total_records"] == 2
    assert analytics_payload["by_category"] == {"labels": ["Drainage"], "counts": [2]}
    assert analytics_payload["by_city"] == {"labels": ["Pune"], "counts": [2]}

    # 3. Sanitized CSV Export (no citizen email/user_id, neutralizes formula prefixes)
    comp_html = admin_client.get("/admin/complaints").get_data(as_text=True)
    csv_csrf = _extract_csrf_token(comp_html)
    csv_resp = admin_client.post(
        "/admin/export-csv",
        data={"csrf_token": csv_csrf, "source": "complaints", "city": "Pune"},
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.content_type
    csv_text = csv_resp.get_data(as_text=True)
    assert docs[0]["complaint_code"] in csv_text
    assert "'=Baner Road" in csv_text
    assert "mapc@example.com" not in csv_text
    assert str(docs[0]["user_id"]) not in csv_text

    # 4. Duplicate Review Queue (empty state in Mumbai scope, plus live Step 4 auto-detected Pune pair)
    admin_client.post("/admin/select-city", data={"csrf_token": csv_csrf, "city": "Mumbai"})
    empty_dup = admin_client.get("/admin/duplicates").get_data(as_text=True)
    assert "No duplicate complaint suggestions have been generated yet" in empty_dup
    admin_client.post("/admin/select-city", data={"csrf_token": csv_csrf, "city": "all"})

    auto_pair = db.duplicate_suggestions.find_one(
        {"new_complaint_id": docs[1]["_id"], "existing_complaint_id": docs[0]["_id"]}
    )
    assert auto_pair is not None
    pair_id = auto_pair["_id"]

    dup_html = admin_client.get("/admin/duplicates").get_data(as_text=True)
    assert docs[0]["complaint_code"] in dup_html
    assert docs[1]["complaint_code"] in dup_html
    dup_csrf = _extract_csrf_token(dup_html)

    review_resp = admin_client.post(
        "/admin/duplicates",
        data={
            "csrf_token": dup_csrf,
            "pair_id": str(pair_id),
            "decision": "Not Duplicate",
        },
        follow_redirects=False,
    )
    assert review_resp.status_code == 302
    updated_pair = db.duplicate_suggestions.find_one({"_id": pair_id})
    assert updated_pair["review_status"] == "Not Duplicate"
    assert str(updated_pair["reviewed_by"]) == admin_info["id"]
    assert db.complaints.find_one({"_id": docs[1]["_id"]})["duplicate_of"] is None
