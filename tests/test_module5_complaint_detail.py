"""
Automated tests for Phase 2 – Module 5 (Complaint Detail Page)
and regression checks for existing Phase 2 preview routes.
"""

import sys
from pathlib import Path
from flask import render_template

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "scripts"))

from preview_frontend import preview_app  # noqa: E402


def _client():
    preview_app.config["TESTING"] = True
    return preview_app.test_client()


def test_valid_demo_complaint_with_image_and_timeline():
    client = _client()
    resp = client.get("/citizen/complaint/demo-01")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "DEMO PREVIEW" in html
    assert "CP-2026-DEMO-01" in html
    assert "Roads and Potholes" in html
    assert "Pune" in html and "Kothrud" in html
    assert "2026-12-10" in html
    assert "High" in html
    assert "In Progress" in html
    assert "Assigned to Ward Road Maintenance Engineer" in html
    assert 'id="detailMap"' in html
    assert "complaint_detail_map.js" in html
    assert "demo_complaint_sample.svg" in html
    assert "/citizen/dashboard" in html


def test_valid_hindi_demo_complaint_without_image():
    client = _client()
    resp = client.get("/citizen/complaint/demo-02")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "CP-2026-DEMO-02" in html
    assert "मुख्य पाइपलाइन से सुबह से लगातार पानी लीक हो रहा है" in html
    assert "No photo was attached to this complaint." in html


def test_valid_marathi_demo_complaint_resolved_timeline():
    client = _client()
    resp = client.get("/citizen/complaint/demo-03")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "CP-2026-DEMO-03" in html
    assert "मुख्य चौकातील तीन पथदिवे" in html
    assert "Resolved" in html


def test_invalid_complaint_id_returns_404():
    client = _client()
    resp = client.get("/citizen/complaint/invalid-id-999")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 404
    assert "Complaint Not Found" in html
    assert "invalid-id-999" in html
    assert "/citizen/dashboard" in html


def test_missing_or_invalid_coordinates_render_gracefully():
    with preview_app.test_request_context("/citizen/complaint/test"):
        missing_coords_complaint = {
            "id": "demo-missing",
            "complaint_code": "CP-2026-DEMO-MISSING",
            "category": "Drainage",
            "city": "Pune",
            "locality": "Baner",
            "language": "en",
            "description": "Blocked drain without coordinates.",
            "submitted_date": "2026-12-13",
            "priority": "Low",
            "status": "Submitted",
            "latitude": None,
            "longitude": None,
            "image_url": None,
            "status_history": [],
            "is_demo": True,
        }
        html = render_template(
            "citizen/complaint_detail.html",
            complaint=missing_coords_complaint,
            is_demo_preview=True,
        )
        assert "Coordinates not provided" in html
        assert 'data-lat=""' in html
        assert 'data-lon=""' in html


def test_module5_static_assets_and_existing_routes():
    client = _client()
    routes = [
        "/",
        "/login",
        "/register",
        "/citizen/dashboard",
        "/citizen/dashboard?view=empty",
        "/citizen/submit",
        "/static/css/style.css",
        "/static/js/complaint_detail_map.js",
        "/static/img/demo_complaint_sample.svg",
    ]
    for path in routes:
        resp = client.get(path)
        assert resp.status_code == 200, f"Unexpected status {resp.status_code} for {path}"
