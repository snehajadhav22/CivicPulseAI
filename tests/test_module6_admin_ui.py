"""
Automated tests for Phase 2 – Module 6 (Admin UI Pages)
and regression checks across Phase 2 modules.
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


def test_admin_dashboard_dynamic_counts_and_demo_disclaimer():
    client = _client()
    resp = client.get("/admin/dashboard")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "DEMO PREVIEW" in html
    assert "not</strong> protected by real admin authentication yet" in html
    assert "Municipal Administrator Dashboard" in html

    # Verify KPI counts match DEMO_ADMIN_COMPLAINTS (5 total, 2 Submitted, 1 Under Review, 1 In Progress, 1 Resolved, 2 High)
    kpi_numbers = re.findall(r'<div class="h2 fw-bold[^"]*">(\d+)</div>', html)
    assert kpi_numbers == ["5", "2", "1", "1", "1", "2"]
    assert "/admin/complaint/demo-01" in html


def test_admin_complaints_filters_and_responsive_views():
    client = _client()
    resp = client.get("/admin/complaints")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "DEMO PREVIEW" in html
    assert 'id="adminSearchInput"' in html
    assert 'id="adminCityFilter"' in html
    assert 'id="adminCategoryFilter"' in html
    assert 'id="adminPriorityFilter"' in html
    assert 'id="adminStatusFilter"' in html
    assert 'id="adminMobileList"' in html
    assert "CP-2026-DEMO-05" in html
    assert "admin_complaints.js" in html


def test_admin_complaint_detail_geojson_and_conditional_metadata():
    client = _client()

    # demo-01 has location_source and location_captured_at
    resp1 = client.get("/admin/complaint/demo-01")
    html1 = resp1.data.decode("utf-8")
    assert resp1.status_code == 200
    assert "DEMO PREVIEW" in html1
    assert 'data-lat="18.5074"' in html1
    assert 'data-lon="73.8077"' in html1
    assert "Capture Method:" in html1
    assert "map_pin" in html1
    assert "2026-12-10 09:14 UTC" in html1
    assert "not the citizen's live location" in html1
    assert "Solid Waste &amp; Sanitation" in html1

    # demo-04 has location_source=None and location_captured_at=None (must not be invented)
    resp4 = client.get("/admin/complaint/demo-04")
    html4 = resp4.data.decode("utf-8")
    assert resp4.status_code == 200
    assert "Capture Method:" not in html4
    assert "Captured At:" not in html4


def test_admin_complaint_detail_invalid_id_returns_404():
    client = _client()
    resp = client.get("/admin/complaint/invalid-id-999")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 404
    assert "Complaint Not Found" in html
    assert "/admin/complaints" in html


def test_admin_status_and_department_post_is_preview_only():
    client = _client()
    original_status = DEMO_ADMIN_COMPLAINTS[0]["status"]
    original_dept = DEMO_ADMIN_COMPLAINTS[0]["assigned_department"]

    resp_ok = client.post(
        "/admin/complaint/demo-01",
        data={
            "status": "Resolved",
            "assigned_department": "Solid Waste & Sanitation",
            "remarks": "Preview test note",
        },
        follow_redirects=True,
    )
    html_ok = resp_ok.data.decode("utf-8")
    assert resp_ok.status_code == 200
    assert "Demo records are unchanged and nothing is saved to MongoDB yet" in html_ok
    assert DEMO_ADMIN_COMPLAINTS[0]["status"] == original_status
    assert DEMO_ADMIN_COMPLAINTS[0]["assigned_department"] == original_dept

    resp_bad = client.post(
        "/admin/complaint/demo-01",
        data={"status": "FakeStatus", "assigned_department": "FakeDept"},
    )
    assert resp_bad.status_code == 400


def test_admin_map_geojson_order_and_safe_json_serialization():
    client = _client()
    resp = client.get("/admin/map")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "DEMO PREVIEW" in html
    assert 'id="adminComplaintsMap"' in html
    assert "admin_map.js" in html

    match = re.search(
        r'<script type="application/json" id="adminMapData">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None
    payload = json.loads(match.group(1))
    assert len(payload) == len(DEMO_ADMIN_COMPLAINTS)
    # GeoJSON order is [longitude, latitude]
    first_coords = payload[0]["location"]["coordinates"]
    assert first_coords == [73.8077, 18.5074]


def test_admin_coming_soon_tabs_and_static_assets():
    client = _client()
    for path in [
        "/admin/duplicates",
        "/admin/analytics",
        "/static/js/admin_complaints.js",
        "/static/js/admin_map.js",
        "/static/css/style.css",
    ]:
        resp = client.get(path)
        assert resp.status_code == 200, f"Unexpected status {resp.status_code} for {path}"

    dup_html = client.get("/admin/duplicates").data.decode("utf-8")
    ana_html = client.get("/admin/analytics").data.decode("utf-8")
    assert "Duplicate Complaint Review" in dup_html
    assert "Planned in Phase 5 &amp; Phase 6" in dup_html
    assert "Live Analytics &amp; Chart.js Reports" in ana_html
    assert "Planned in Phase 6" in ana_html
