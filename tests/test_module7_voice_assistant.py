"""
Automated tests for Phase 2 – Module 7 (Voice Assistant Frontend):
Voice dictation UI, Voice Status lookup/read-aloud, Multilingual Voice Help modal,
safeguards (no auto-submit, click-only mic, accessible-only data, no unsafe HTML),
and regression checks for existing Citizen and Admin pages.
"""

import json
import re
import sys
from pathlib import Path
from flask import render_template

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "scripts"))

from preview_frontend import DEMO_CITIZEN_COMPLAINTS, preview_app  # noqa: E402


def _client():
    preview_app.config["TESTING"] = True
    return preview_app.test_client()


def test_submit_complaint_has_optional_voice_dictation_and_editable_transcript():
    client = _client()
    resp = client.get("/citizen/submit")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert 'id="voiceDictationPanel"' in html
    assert 'id="voiceListeningBadge"' in html
    assert 'id="voiceStartBtn"' in html
    assert 'id="voiceStopBtn"' in html
    assert 'id="voiceRetryBtn"' in html
    assert 'id="voiceClearBtn"' in html
    assert 'id="voiceTranscriptInput"' in html
    assert 'id="voiceApplyBtn"' in html
    assert 'id="voiceAppendBtn"' in html
    assert 'id="complaintDescription"' in html
    assert "voice_assistant.js" in html


def test_citizen_dashboard_has_collapsible_voice_status_check_and_authorized_demo_json():
    client = _client()
    resp = client.get("/citizen/dashboard")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert 'id="voiceStatusPanel"' in html
    assert 'id="voiceStatusCollapse"' in html
    assert 'id="voiceStatusQueryInput"' in html
    assert 'id="voiceStatusStartBtn"' in html
    assert 'id="voiceStatusStopBtn"' in html
    assert 'id="voiceStatusRetryBtn"' in html
    assert 'id="voiceStatusClearBtn"' in html
    assert 'id="voiceStatusReadBtn"' in html

    match = re.search(
        r'<script type="application/json" id="citizenVoiceStatusData">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None
    records = json.loads(match.group(1))
    assert len(records) == len(DEMO_CITIZEN_COMPLAINTS)
    assert all(item["is_demo"] is True for item in records)

    empty_resp = client.get("/citizen/dashboard?view=empty")
    empty_html = empty_resp.data.decode("utf-8")
    empty_match = re.search(
        r'<script type="application/json" id="citizenVoiceStatusData">(.*?)</script>',
        empty_html,
        re.DOTALL,
    )
    assert empty_match is not None
    assert json.loads(empty_match.group(1)) == []


def test_citizen_complaint_detail_read_aloud_and_missing_remarks_handling():
    client = _client()
    resp = client.get("/citizen/complaint/demo-01")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert 'id="detailReadAloudBtn"' in html
    assert 'id="detailStopSpeakBtn"' in html
    assert "CP-2026-DEMO-01" in html
    assert "Current status is In Progress with High priority." in html

    with preview_app.test_request_context("/citizen/complaint/no-remarks"):
        no_remarks = {
            "id": "demo-no-remarks",
            "complaint_code": "CP-2026-DEMO-NR",
            "category": "Drainage",
            "city": "Pune",
            "locality": "Baner",
            "language": "en",
            "description": "Blocked drain without remarks.",
            "submitted_date": "2026-12-15",
            "priority": "Medium",
            "status": "Submitted",
            "latitude": 18.559,
            "longitude": 73.786,
            "image_url": None,
            "status_history": [],
            "is_demo": True,
        }
        rendered = render_template(
            "citizen/complaint_detail.html",
            complaint=no_remarks,
            is_demo_preview=True,
        )
        assert "No additional status remarks recorded yet." in rendered


def test_global_voice_help_modal_supports_en_hi_mr():
    client = _client()
    resp = client.get("/")
    html = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert 'id="voiceHelpModalBtn"' in html
    assert 'id="voiceHelpModal"' in html
    assert 'id="voiceHelpLang"' in html
    assert 'id="voiceHelpReadBtn"' in html
    assert 'id="voiceHelpStopBtn"' in html
    assert 'data-voice-guide="en"' in html
    assert 'data-voice-guide="hi"' in html
    assert 'data-voice-guide="mr"' in html


def test_voice_assistant_js_safeguards_and_asset_loading():
    client = _client()
    resp = client.get("/static/js/voice_assistant.js")
    js = resp.data.decode("utf-8")

    assert resp.status_code == 200
    assert "SpeechRecognition" in js
    assert "speechSynthesis" in js
    assert "not-allowed" in js
    assert "service-not-allowed" in js
    assert "audio-capture" in js
    assert "no-speech" in js
    assert "network" in js
    assert "en-IN" in js and "hi-IN" in js and "mr-IN" in js
    assert "__civicPulseVoiceInitialized" in js
    assert "activeRecognition" in js
    # Ensure voice assistant never auto-submits or inserts unsafe HTML
    assert ".submit(" not in js
    assert "innerHTML" not in js


def test_all_existing_citizen_and_admin_routes_remain_200():
    client = _client()
    routes = [
        "/",
        "/login",
        "/register",
        "/citizen/dashboard",
        "/citizen/dashboard?view=empty",
        "/citizen/submit",
        "/citizen/complaint/demo-01",
        "/admin/dashboard",
        "/admin/complaints",
        "/admin/complaint/demo-01",
        "/admin/map",
        "/admin/duplicates",
        "/admin/analytics",
        "/admin/activity-log",
    ]
    for path in routes:
        resp = client.get(path)
        assert resp.status_code == 200, f"Expected 200 for {path}, got {resp.status_code}"
