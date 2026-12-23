"""
Phase 3 - Module 13 automated tests:
Voice Backend Preparation — authenticated ownership-verified voice status API,
spoken complaint code matching, localized EN/HI/MR speech text, safe Devanagari
whitespace normalization, input_mode persistence/display, and JS live-error safeguards.
Strictly isolated to 'civicpulse_test_db'.
"""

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
def voice_env(test_app, test_db):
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
    login_csrf = _extract_csrf_token(c.get("/login").get_data(as_text=True))
    c.post("/login", data={"csrf_token": login_csrf, "email": email, "password": "Password123"})
    return c, db.users.find_one({"email": email})


def test_voice_status_api_requires_citizen_and_validates_inputs(voice_env):
    app = voice_env["app"]
    db = voice_env["db"]

    anon = app.test_client()
    assert anon.get("/citizen/api/voice-status?q=CP-2026-00001").status_code == 302

    create_admin_user(db, "Voice Admin", "vadmin@civicpulse.local", "AdminPass123", "Mumbai")
    adm = app.test_client()
    adm_csrf = _extract_csrf_token(adm.get("/login").get_data(as_text=True))
    adm.post("/login", data={"csrf_token": adm_csrf, "email": "vadmin@civicpulse.local", "password": "AdminPass123"})
    assert adm.get("/citizen/api/voice-status?q=CP-2026-00001").status_code == 403

    citizen, _ = _register_and_login_citizen(app, db, "Voice User", "vuser@example.com")
    assert citizen.get("/citizen/api/voice-status?q=").status_code == 400
    assert citizen.get("/citizen/api/voice-status?q=" + ("x" * 85)).status_code == 400
    assert citizen.get("/citizen/api/voice-status?q=CP-2026-00001&lang=fr").status_code == 400

    empty_res = citizen.get("/citizen/api/voice-status?q=CP-2026-00001&lang=en")
    assert empty_res.status_code == 200
    payload = empty_res.get_json()
    assert payload["found"] is False
    assert payload["total_owned"] == 0


def test_voice_dictation_whitespace_normalization_input_mode_and_multilingual_status_api(voice_env):
    app = voice_env["app"]
    db = voice_env["db"]

    citizen_a, user_a = _register_and_login_citizen(app, db, "Meera Joshi", "meera.v@example.com", "Nashik")
    citizen_b, _ = _register_and_login_citizen(app, db, "Other Citizen", "other.v@example.com", "Pune")

    csrf_a = _extract_csrf_token(citizen_a.get("/citizen/submit").get_data(as_text=True))

    # Voice-dictated Marathi complaint with extra spaces/newlines and Devanagari matras + danda
    raw_marathi = "  मुख्य   चौकाजवळचा\tपथदिवा   तीन   दिवसांपासून   बंद   आहे।  "
    resp = citizen_a.post(
        "/citizen/submit",
        data={
            "csrf_token": csrf_a,
            "language": "mr",
            "category": "Streetlights",
            "city": "Nashik",
            "locality": "  Panchavati   Road ",
            "address_note": "  Near   Temple   Gate ",
            "description": raw_marathi,
            "latitude": "20.008500",
            "longitude": "73.792200",
            "location_source": "manual",
            "input_mode": "voice",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302

    saved = db.complaints.find_one({"user_id": user_a["_id"]})
    assert saved is not None
    assert saved["input_mode"] == "voice"
    assert saved["language"] == "mr"
    assert saved["locality"] == "Panchavati Road"
    assert saved["address_note"] == "Near Temple Gate"
    assert saved["description"] == "मुख्य चौकाजवळचा पथदिवा तीन दिवसांपासून बंद आहे।"

    # Simulate real admin update for status + remark
    now = datetime.now(timezone.utc)
    db.complaints.update_one(
        {"_id": saved["_id"]},
        {
            "$set": {"status": "In Progress"},
            "$push": {
                "status_history": {
                    "status": "In Progress",
                    "remarks": "Electrical crew assigned to Panchavati.",
                    "updated_by": "Admin",
                    "timestamp": now,
                }
            },
        },
    )

    # Spoken complaint code with spaces instead of hyphens matches Citizen A's complaint
    spoken_query = saved["complaint_code"].lower().replace("-", " ")
    for lang, expected_phrase in [
        ("en", "is currently In Progress"),
        ("hi", "की वर्तमान स्थिति In Progress है"),
        ("mr", "ची सद्यस्थिती In Progress आहे"),
    ]:
        api_resp = citizen_a.get(f"/citizen/api/voice-status?q={spoken_query}&lang={lang}")
        assert api_resp.status_code == 200
        data = api_resp.get_json()
        assert data["found"] is True
        assert data["complaint"]["complaint_code"] == saved["complaint_code"]
        assert data["complaint"]["input_mode"] == "voice"
        assert "Electrical crew assigned to Panchavati." in data["speech_text"]
        assert expected_phrase in data["speech_text"]

    # Strict ownership check: Citizen B querying Citizen A's exact complaint_code gets found=False
    leak_check = citizen_b.get(f"/citizen/api/voice-status?q={saved['complaint_code']}&lang=en")
    assert leak_check.status_code == 200
    leak_data = leak_check.get_json()
    assert leak_data["found"] is False
    assert leak_data["complaint"] is None
    assert "Panchavati" not in leak_check.get_data(as_text=True)

    # Citizen detail renders Voice Dictation label and Marathi TTS attribute
    detail_html = citizen_a.get(f"/citizen/complaints/{saved['_id']}").get_data(as_text=True)
    assert "Voice Dictation" in detail_html
    assert 'data-tts-lang="mr"' in detail_html
    assert "सद्यस्थिती In Progress आहे" in detail_html


def test_live_dashboard_wires_status_api_and_js_preserves_safeguards(voice_env):
    app = voice_env["app"]
    db = voice_env["db"]
    citizen, _ = _register_and_login_citizen(app, db, "Dash Voice", "dashv@example.com")

    dash_html = citizen.get("/citizen/dashboard").get_data(as_text=True)
    assert 'data-status-api-url="/citizen/api/voice-status"' in dash_html
    assert "CP-2026-DEMO-01" not in dash_html

    js_text = citizen.get("/static/js/voice_assistant.js").get_data(as_text=True)
    assert ".submit(" not in js_text
    assert "innerHTML" not in js_text
    assert "statusApiUrl" in js_text
    assert "clearStatusResult" in js_text
