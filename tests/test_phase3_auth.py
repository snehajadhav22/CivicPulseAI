"""
Phase 3 - Module 9 automated tests:
Real MongoDB registration, login, logout, password hashing, CSRF protection, and RBAC.
Strictly uses isolated 'civicpulse_test_db' via test_app / test_db fixtures.
"""

import re
import pytest
from werkzeug.security import check_password_hash
from app.db.schema import create_admin_user

CSRF_INPUT_REGEX = re.compile(
    r'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"',
    re.IGNORECASE,
)


def _extract_csrf_token(html_text: str) -> str:
    match = CSRF_INPUT_REGEX.search(html_text)
    assert match is not None, "Expected a hidden csrf_token input in HTML response."
    return match.group(1)


@pytest.fixture()
def client(test_app, test_db):
    """Fresh Flask test client backed by a clean civicpulse_test_db."""
    assert test_db.name == "civicpulse_test_db"
    return test_app.test_client()


def test_public_landing_accessible_without_login(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"CivicPulse" in resp.data


def test_register_requires_valid_csrf_token(client, test_db):
    resp = client.post(
        "/register",
        data={
            "full_name": "Aarav Kulkarni",
            "email": "aarav@example.com",
            "city": "Pune",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert resp.status_code == 400
    assert test_db.users.count_documents({}) == 0


def test_citizen_registration_persists_hashed_password_and_forces_citizen_role(client, test_db):
    get_resp = client.get("/register")
    assert get_resp.status_code == 200
    csrf_token = _extract_csrf_token(get_resp.get_data(as_text=True))

    post_resp = client.post(
        "/register",
        data={
            "csrf_token": csrf_token,
            "full_name": "Aarav Kulkarni",
            "email": "Aarav.Kulkarni@Example.COM",
            "city": "Pune",
            "password": "Password123",
            "confirm_password": "Password123",
            # Attempted privilege escalation from client payload must be ignored
            "role": "admin",
        },
        follow_redirects=False,
    )
    assert post_resp.status_code == 302
    assert "/login" in post_resp.headers["Location"]

    user_doc = test_db.users.find_one({"email": "aarav.kulkarni@example.com"})
    assert user_doc is not None
    assert user_doc["full_name"] == "Aarav Kulkarni"
    assert user_doc["city"] == "Pune"
    assert user_doc["role"] == "citizen"
    assert user_doc["is_active"] is True
    assert user_doc["password_hash"] != "Password123"
    assert check_password_hash(user_doc["password_hash"], "Password123")


def test_registration_rejects_duplicate_and_invalid_inputs(client, test_db):
    get_resp = client.get("/register")
    csrf_token = _extract_csrf_token(get_resp.get_data(as_text=True))

    # Seed first user
    client.post(
        "/register",
        data={
            "csrf_token": csrf_token,
            "full_name": "Meera Joshi",
            "email": "meera@example.com",
            "city": "Mumbai",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )

    # Duplicate email
    dup_resp = client.post(
        "/register",
        data={
            "csrf_token": csrf_token,
            "full_name": "Meera Duplicate",
            "email": "meera@example.com",
            "city": "Mumbai",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert dup_resp.status_code == 400
    assert test_db.users.count_documents({"email": "meera@example.com"}) == 1

    # Invalid city, weak password, mismatched confirm
    invalid_resp = client.post(
        "/register",
        data={
            "csrf_token": csrf_token,
            "full_name": "Bad Input",
            "email": "not-an-email",
            "city": "Nagpur",
            "password": "weak",
            "confirm_password": "different",
        },
    )
    assert invalid_resp.status_code == 400
    assert test_db.users.count_documents({}) == 1


def test_login_requires_csrf_and_handles_invalid_credentials(client, test_db):
    reg_get = client.get("/register")
    csrf_token = _extract_csrf_token(reg_get.get_data(as_text=True))
    client.post(
        "/register",
        data={
            "csrf_token": csrf_token,
            "full_name": "Rohan Deshmukh",
            "email": "rohan@example.com",
            "city": "Nashik",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )

    # Missing CSRF rejected
    no_csrf = client.post(
        "/login",
        data={"email": "rohan@example.com", "password": "Password123"},
    )
    assert no_csrf.status_code == 400

    # Wrong password rejected
    login_get = client.get("/login")
    login_csrf = _extract_csrf_token(login_get.get_data(as_text=True))
    wrong_pw = client.post(
        "/login",
        data={
            "csrf_token": login_csrf,
            "email": "rohan@example.com",
            "password": "WrongPassword1",
        },
    )
    assert wrong_pw.status_code == 401
    assert b"Invalid email or password." in wrong_pw.data

    # Inactive user rejected
    test_db.users.update_one({"email": "rohan@example.com"}, {"$set": {"is_active": False}})
    inactive_resp = client.post(
        "/login",
        data={
            "csrf_token": login_csrf,
            "email": "rohan@example.com",
            "password": "Password123",
        },
    )
    assert inactive_resp.status_code == 401


def test_citizen_login_session_rbac_and_logout(client, test_db):
    reg_csrf = _extract_csrf_token(client.get("/register").get_data(as_text=True))
    client.post(
        "/register",
        data={
            "csrf_token": reg_csrf,
            "full_name": "Priya Nair",
            "email": "priya@example.com",
            "city": "Mumbai",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )

    # Unauthenticated private routes redirect to login
    assert client.get("/citizen/dashboard").status_code == 302
    assert client.get("/admin/dashboard").status_code == 302

    # External ?next open-redirect must be ignored
    login_csrf = _extract_csrf_token(client.get("/login").get_data(as_text=True))
    login_resp = client.post(
        "/login?next=https://malicious.example.com/phish",
        data={
            "csrf_token": login_csrf,
            "email": "priya@example.com",
            "password": "Password123",
        },
        follow_redirects=False,
    )
    assert login_resp.status_code == 302
    assert login_resp.headers["Location"].endswith("/citizen/dashboard")

    # Citizen accesses citizen dashboard, never sees password_hash
    dash_resp = client.get("/citizen/dashboard")
    assert dash_resp.status_code == 200
    dash_html = dash_resp.get_data(as_text=True)
    assert "Priya Nair" in dash_html
    assert "password_hash" not in dash_html

    # Citizen blocked from admin routes (403)
    assert client.get("/admin/dashboard").status_code == 403
    assert client.get("/admin/complaints").status_code == 403

    # GET /logout not allowed; POST /logout without CSRF rejected
    assert client.get("/logout").status_code == 405
    assert client.post("/logout").status_code == 400
    assert client.get("/citizen/dashboard").status_code == 200

    # Valid CSRF POST /logout clears session
    logout_csrf = _extract_csrf_token(dash_html)
    logout_resp = client.post("/logout", data={"csrf_token": logout_csrf}, follow_redirects=False)
    assert logout_resp.status_code == 302
    assert "/login" in logout_resp.headers["Location"]
    assert client.get("/citizen/dashboard").status_code == 302


def test_admin_created_via_setup_accesses_admin_routes_and_not_citizen_only(client, test_db):
    create_admin_user(
        test_db,
        full_name="BMC Super Admin",
        email="bmc.admin@civicpulse.local",
        password="AdminPassword123",
        city="Mumbai",
    )

    login_csrf = _extract_csrf_token(client.get("/login").get_data(as_text=True))
    login_resp = client.post(
        "/login",
        data={
            "csrf_token": login_csrf,
            "email": "bmc.admin@civicpulse.local",
            "password": "AdminPassword123",
        },
        follow_redirects=False,
    )
    assert login_resp.status_code == 302
    assert login_resp.headers["Location"].endswith("/admin/dashboard")

    for route in [
        "/admin/dashboard",
        "/admin/complaints",
        "/admin/duplicates",
        "/admin/analytics",
        "/admin/map",
        "/admin/activity-log",
    ]:
        resp = client.get(route)
        assert resp.status_code == 200, f"Expected 200 for admin route {route}"

    # Admin should not access citizen-only dashboard without citizen role
    assert client.get("/citizen/dashboard").status_code == 403
