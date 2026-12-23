"""
Automated tests for Phase 2 – Module 6B (Admin UI Extensions):
Analytics, Duplicate Alerts, Activity Log, Escalation, Staff Assignment,
Pagination, and Preview-Only CSV Export.
"""

import json
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "scripts"))

from preview_frontend import DEMO_ADMIN_COMPLAINTS, preview_app  # noqa: E402


def _client():
    preview_app.config["TESTING"] = True
    return preview_app.test_client()


def test_admin_analytics_dynamic_charts_and_preview_csv():
    client = _client()
    resp = client.get("/admin/analytics")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "DEMO PREVIEW" in html
    assert "Export CSV (Preview Only" in html
    for canvas_id in ["categoryChart", "cityChart", "departmentChart", "monthlyChart"]:
        assert f'id="{canvas_id}"' in html

    match = re.search(
        r'<script type="application/json" id="adminAnalyticsData">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None
    payload = json.loads(match.group(1))
    assert payload["total_records"] == len(DEMO_ADMIN_COMPLAINTS)
    assert payload["overdue_count"] == 2
    assert sum(payload["by_category"]["counts"]) == len(DEMO_ADMIN_COMPLAINTS)
    assert sum(payload["by_city"]["counts"]) == len(DEMO_ADMIN_COMPLAINTS)
    assert sum(payload["by_department"]["counts"]) == len(DEMO_ADMIN_COMPLAINTS)
    assert sum(payload["by_month"]["counts"]) == len(DEMO_ADMIN_COMPLAINTS)


def test_admin_duplicates_suggestions_and_preview_review():
    client = _client()
    resp = client.get("/admin/duplicates")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "DEMO PREVIEW" in html
    assert "never automatically merges complaints" in html
    assert "DUP-DEMO-01" in html
    assert "DUP-DEMO-02" in html
    assert "Different Location" in html

    resp_post = client.post(
        "/admin/duplicates",
        data={"pair_id": "DUP-DEMO-02", "decision": "Not Duplicate"},
        follow_redirects=True,
    )
    assert resp_post.status_code == 200
    assert b"Complaints are never auto-merged" in resp_post.data

    resp_bad = client.post(
        "/admin/duplicates",
        data={"pair_id": "DUP-DEMO-01", "decision": "InvalidDecision"},
    )
    assert resp_bad.status_code == 400


def test_admin_activity_log_renders_demo_audit_records():
    client = _client()
    resp = client.get("/admin/activity-log")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "DEMO PREVIEW" in html
    assert "DEMO Audit Records Only" in html
    for action in ["Assignment", "Escalation", "Status Update", "Resolution"]:
        assert action in html
    assert "/admin/complaint/demo-01" in html


def test_admin_complaints_pagination_and_overdue_controls():
    client = _client()
    resp = client.get("/admin/complaints")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert 'id="adminOverdueFilter"' in html
    assert 'id="adminPageSize"' in html
    assert 'id="adminPaginationNav"' in html
    assert 'data-overdue="true"' in html
    assert "Overdue" in html
    assert "Escalated" in html
    assert "Export CSV (Preview Only)" in html


def test_admin_export_csv_is_preview_only_no_fake_download():
    client = _client()
    resp = client.post("/admin/export-csv", data={"source": "analytics"})
    assert resp.status_code == 302
    assert "text/csv" not in resp.content_type

    followed = client.post("/admin/export-csv", data={"source": "complaints"}, follow_redirects=True)
    assert followed.status_code == 200
    assert b"CSV export is preview-only in Phase 2" in followed.data


def test_admin_detail_staff_assignment_history_and_escalation_preview():
    client = _client()
    resp = client.get("/admin/complaint/demo-01")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert 'id="adminStaffSelect"' in html
    assert "Assignment History" in html
    assert "Junior Engineer B (DEMO)" in html
    assert "Overdue SLA" in html
    assert "Escalate to Senior Officer (Preview)" in html

    orig_staff = DEMO_ADMIN_COMPLAINTS[0]["assigned_staff"]
    resp_esc = client.post(
        "/admin/complaint/demo-01",
        data={
            "action_type": "escalate",
            "status": "In Progress",
            "assigned_department": "Roads & Traffic Engineering",
            "assigned_staff": "Ward Inspector A (DEMO)",
            "remarks": "Escalation preview check",
        },
        follow_redirects=True,
    )
    assert resp_esc.status_code == 200
    assert b"Preview escalation validated" in resp_esc.data
    assert DEMO_ADMIN_COMPLAINTS[0]["assigned_staff"] == orig_staff


def test_admin_analytics_js_loads():
    client = _client()
    resp = client.get("/static/js/admin_analytics.js")
    assert resp.status_code == 200


def test_admin_google_maps_navigation_valid_coordinates():
    client = _client()
    resp = client.get("/admin/complaint/demo-01")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert 'id="navigateComplaintBtn"' in html
    assert "Navigate to Complaint" in html
    assert "https://www.google.com/maps/dir/?api=1&amp;destination=18.5074,73.8077&amp;travelmode=driving" in html
    assert 'target="_blank"' in html
    assert 'id="detailMap"' in html
    assert "admin_navigation.js" in html

    js_resp = client.get("/static/js/admin_navigation.js")
    assert js_resp.status_code == 200
    assert b"buildGoogleMapsDirectionsUrl" in js_resp.data


def test_admin_google_maps_navigation_disabled_for_missing_or_invalid_coords():
    from flask import render_template

    with preview_app.test_request_context("/admin/complaint/test"):
        for bad_location in [None, {"type": "Point", "coordinates": []}, {"type": "Point", "coordinates": [999, 999]}, {"type": "Point", "coordinates": ["bad", "bad"]}]:
            bad_complaint = {
                "id": "demo-bad-coords",
                "complaint_code": "CP-2026-DEMO-BAD",
                "category": "Drainage",
                "city": "Pune",
                "locality": "Baner",
                "language": "en",
                "description": "Drainage complaint with bad/missing coords.",
                "submitted_date": "2026-12-13",
                "priority": "Medium",
                "status": "Submitted",
                "assigned_department": "Stormwater Drainage",
                "assigned_staff": "Unassigned",
                "location": bad_location,
                "status_history": [],
                "assignment_history": [],
                "is_demo": True,
            }
            html = render_template(
                "admin/complaint_detail.html",
                complaint=bad_complaint,
                is_demo_preview=True,
            )
            assert 'id="navigateComplaintBtn"' in html
            assert "disabled" in html.split('id="navigateComplaintBtn"')[1].split(">")[0] or "disabled" in html.split('id="navigateComplaintBtn"')[0].split("<button")[-1]
            assert "Navigation unavailable: complaint coordinates are missing or invalid." in html
            assert "https://www.google.com/maps/dir/" not in html

