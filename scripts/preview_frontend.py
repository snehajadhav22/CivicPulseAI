"""
Temporary Phase 2 Frontend Preview Server.
Renders Jinja2 templates and serves app/static assets so you can test the UI
in a browser before Phase 3 (Flask backend + MongoDB routes) is built.

Run from project root:
    .venv\\Scripts\\python.exe scripts\\preview_frontend.py
"""

import re
from flask import Flask, flash, redirect, render_template, request, url_for

preview_app = Flask(
    __name__,
    template_folder="../app/templates",
    static_folder="../app/static",
)
preview_app.secret_key = "phase2-frontend-preview-only"

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ALLOWED_CITIES = {"Mumbai", "Pune", "Nashik"}


@preview_app.route("/")
def index():
    return render_template("index.html")


# Stub endpoints so Jinja2 url_for() links in base.html and index.html resolve cleanly during Phase 2
preview_app.add_url_rule("/", endpoint="main.index", view_func=index)


def _coming_soon(page_name: str):
    flash(f"'{page_name}' will be built in the next Phase 2 step.", "info")
    return redirect(url_for("main.index"))


@preview_app.route("/login", methods=["GET", "POST"], endpoint="auth.login")
def login_preview():
    if request.method == "POST":
        flash(
            "Login form submitted (Phase 2 UI preview only — MongoDB authentication will be wired in Phase 3).",
            "info",
        )
        return redirect(url_for("auth.login"))
    return render_template("auth/login.html")


def _validate_registration_preview(form):
    """Validate registration form inputs during Phase 2 UI preview (no DB storage)."""
    full_name = (form.get("full_name") or "").strip()
    email = (form.get("email") or "").strip().lower()
    city = (form.get("city") or "").strip()
    password = form.get("password") or ""
    confirm_password = form.get("confirm_password") or ""

    errors = []
    if len(full_name) < 2 or len(full_name) > 80:
        errors.append("Full name must be between 2 and 80 characters.")
    if not EMAIL_REGEX.match(email):
        errors.append("Please enter a valid email address.")
    if city not in ALLOWED_CITIES:
        errors.append("Please select a valid city (Mumbai, Pune, or Nashik).")
    if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        errors.append("Password must be at least 8 characters and include a letter and a number.")
    if password != confirm_password:
        errors.append("Passwords do not match.")

    safe_form_data = {"full_name": full_name, "email": email, "city": city}
    return errors, safe_form_data


@preview_app.route("/register", methods=["GET", "POST"], endpoint="auth.register")
def register_preview():
    if request.method == "POST":
        errors, safe_form_data = _validate_registration_preview(request.form)
        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("auth/register.html", form_data=safe_form_data), 400

        flash(
            f"Frontend preview check passed for {safe_form_data['email']} ({safe_form_data['city']}). "
            "Note: Users are NOT saved to MongoDB yet — database registration will be added in Phase 3.",
            "info",
        )
        return redirect(url_for("auth.register"))
    return render_template("auth/register.html")


@preview_app.route("/logout", methods=["GET", "POST"], endpoint="auth.logout")
def logout_stub():
    return _coming_soon("Logout")


DEMO_CITIZEN_COMPLAINTS = [
    {
        "id": "demo-01",
        "complaint_code": "CP-2026-DEMO-01",
        "category": "Roads and Potholes",
        "city": "Pune",
        "locality": "Kothrud",
        "address_note": "Near Karve Statue Bus Stop",
        "language": "en",
        "description": "Large deep pothole on the main two-wheeler lane near Karve Statue causing sudden braking and water splash hazards.",
        "submitted_date": "2026-12-10",
        "priority": "High",
        "status": "In Progress",
        "latitude": 18.5074,
        "longitude": 73.8077,
        "image_url": "img/demo_complaint_sample.svg",
        "status_history": [
            {
                "status": "Submitted",
                "remarks": "Complaint logged by citizen (DEMO sample).",
                "timestamp": "2026-12-10 09:15",
            },
            {
                "status": "Under Review",
                "remarks": "Assigned to Ward Road Maintenance Engineer (DEMO sample).",
                "timestamp": "2026-12-10 14:30",
            },
            {
                "status": "In Progress",
                "remarks": "Patchwork crew scheduled for site inspection and repair (DEMO sample).",
                "timestamp": "2026-12-11 11:00",
            },
        ],
        "is_demo": True,
    },
    {
        "id": "demo-02",
        "complaint_code": "CP-2026-DEMO-02",
        "category": "Water Supply and Leakage",
        "city": "Mumbai",
        "locality": "Andheri West",
        "address_note": "Opposite Link Road Junction",
        "language": "hi",
        "description": "मुख्य पाइपलाइन से सुबह से लगातार पानी लीक हो रहा है जिससे सड़क पर पानी भर गया है और पानी की बर्बादी हो रही है।",
        "submitted_date": "2026-12-11",
        "priority": "High",
        "status": "Submitted",
        "latitude": 19.1364,
        "longitude": 72.8296,
        "image_url": None,
        "status_history": [
            {
                "status": "Submitted",
                "remarks": "Complaint submitted and awaiting initial review (DEMO sample).",
                "timestamp": "2026-12-11 08:40",
            },
        ],
        "is_demo": True,
    },
    {
        "id": "demo-03",
        "complaint_code": "CP-2026-DEMO-03",
        "category": "Streetlights",
        "city": "Nashik",
        "locality": "Panchavati",
        "address_note": "Near Ramkund Approach Road",
        "language": "mr",
        "description": "मुख्य चौकातील तीन पथदिवे मागील चार दिवसांपासून बंद आहेत, त्यामुळे रात्री नागरिकांना चालताना अंधाराचा त्रास होत आहे.",
        "submitted_date": "2026-12-08",
        "priority": "Low",
        "status": "Resolved",
        "latitude": 20.0085,
        "longitude": 73.7922,
        "image_url": None,
        "status_history": [
            {
                "status": "Submitted",
                "remarks": "Complaint registered by citizen (DEMO sample).",
                "timestamp": "2026-12-08 19:20",
            },
            {
                "status": "Under Review",
                "remarks": "Forwarded to Streetlight Electrical Maintenance Team (DEMO sample).",
                "timestamp": "2026-12-09 10:05",
            },
            {
                "status": "In Progress",
                "remarks": "Faulty LED driver identified on pole #14 (DEMO sample).",
                "timestamp": "2026-12-09 16:45",
            },
            {
                "status": "Resolved",
                "remarks": "Streetlight fixture replaced and verified working (DEMO sample).",
                "timestamp": "2026-12-10 18:10",
            },
        ],
        "is_demo": True,
    },
    {
        "id": "demo-04",
        "complaint_code": "CP-2026-DEMO-04",
        "category": "Drainage",
        "city": "Pune",
        "locality": "Shivajinagar",
        "address_note": "Near FC Road Corner",
        "language": "en",
        "description": "Stormwater drain grate is clogged with debris and stagnant water is overflowing onto the pedestrian crossing.",
        "submitted_date": "2026-12-12",
        "priority": "Medium",
        "status": "Under Review",
        "latitude": 18.5289,
        "longitude": 73.8474,
        "image_url": None,
        "status_history": [
            {
                "status": "Submitted",
                "remarks": "Complaint logged by citizen (DEMO sample).",
                "timestamp": "2026-12-12 07:50",
            },
            {
                "status": "Under Review",
                "remarks": "Drainage ward supervisor reviewing location details (DEMO sample).",
                "timestamp": "2026-12-12 12:15",
            },
        ],
        "is_demo": True,
    },
]


@preview_app.route("/citizen/dashboard", endpoint="citizen.dashboard")
def citizen_dashboard_preview():
    view_mode = request.args.get("view", "sample")
    complaints = [] if view_mode == "empty" else DEMO_CITIZEN_COMPLAINTS
    return render_template(
        "citizen/dashboard.html",
        citizen_name="Demo Citizen",
        citizen_city="Mumbai",
        complaints=complaints,
        is_demo_preview=True,
    )


ALLOWED_LANGUAGES = {"en", "hi", "mr"}
ALLOWED_IMAGE_EXTS = {"jpg", "jpeg", "png", "webp"}


def _validate_complaint_preview(form, files):
    """Validate complaint submission inputs for Phase 2 preview (no DB or ML calls)."""
    language = (form.get("language") or "").strip()
    category = (form.get("category") or "").strip()
    city = (form.get("city") or "").strip()
    locality = (form.get("locality") or "").strip()
    address_note = (form.get("address_note") or "").strip()
    description = (form.get("description") or "").strip()
    lat_raw = (form.get("latitude") or "").strip()
    lon_raw = (form.get("longitude") or "").strip()

    errors = []
    if language not in ALLOWED_LANGUAGES:
        errors.append("Please select a supported language (English, Hindi, or Marathi).")
    if city not in ALLOWED_CITIES:
        errors.append("Please select a valid city (Mumbai, Pune, or Nashik).")
    if len(locality) < 2 or len(locality) > 100:
        errors.append("Locality / area must be between 2 and 100 characters.")
    if len(description) < 15 or len(description) > 1000:
        errors.append("Complaint description must be between 15 and 1000 characters.")

    try:
        lat = float(lat_raw)
        lon = float(lon_raw)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            errors.append("Map coordinates are out of valid latitude/longitude range.")
    except (TypeError, ValueError):
        errors.append("Please pin a valid complaint location on the map.")

    image = files.get("complaint_image")
    if image and image.filename:
        ext = image.filename.rsplit(".", 1)[-1].lower() if "." in image.filename else ""
        if ext not in ALLOWED_IMAGE_EXTS:
            errors.append("Invalid image format. Allowed extensions: jpg, jpeg, png, webp.")

    safe_form_data = {
        "language": language or "en",
        "category": category,
        "city": city or "Pune",
        "locality": locality,
        "address_note": address_note,
        "description": description,
        "latitude": lat_raw,
        "longitude": lon_raw,
    }
    return errors, safe_form_data


@preview_app.route("/citizen/submit", methods=["GET", "POST"], endpoint="citizen.submit_complaint")
def submit_complaint_preview():
    if request.method == "POST":
        errors, safe_form_data = _validate_complaint_preview(request.form, request.files)
        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "citizen/submit_complaint.html",
                    form_data=safe_form_data,
                    is_demo_preview=True,
                ),
                400,
            )

        flash(
            f"Frontend complaint preview validated ({safe_form_data['language'].upper()} | "
            f"{safe_form_data['city']} - {safe_form_data['locality']} at "
            f"{safe_form_data['latitude']}, {safe_form_data['longitude']}). "
            "Note: Complaints are NOT saved to MongoDB yet; NLP/ML classification & storage will be added in Phases 3–6.",
            "info",
        )
        return redirect(url_for("citizen.submit_complaint"))

    return render_template("citizen/submit_complaint.html", is_demo_preview=True)


@preview_app.route("/citizen/complaint/<complaint_id>", endpoint="citizen.complaint_detail")
def complaint_detail_preview(complaint_id):
    complaint = next(
        (
            item
            for item in DEMO_CITIZEN_COMPLAINTS
            if item["id"] == complaint_id or item["complaint_code"] == complaint_id
        ),
        None,
    )
    if complaint is None:
        return (
            render_template(
                "citizen/complaint_detail.html",
                complaint=None,
                requested_id=complaint_id,
                is_demo_preview=True,
            ),
            404,
        )
    return render_template(
        "citizen/complaint_detail.html",
        complaint=complaint,
        is_demo_preview=True,
    )


from collections import Counter

ALLOWED_ADMIN_STATUSES = {"Submitted", "Under Review", "In Progress", "Resolved", "Rejected"}
ALLOWED_DEPARTMENTS = {
    "Unassigned",
    "Solid Waste & Sanitation",
    "Roads & Traffic Engineering",
    "Water Supply & Sewerage",
    "Streetlight & Electrical",
    "Stormwater Drainage",
    "Ward General Administration",
}
ALLOWED_STAFF = {
    "Unassigned",
    "Ward Inspector A (DEMO)",
    "Junior Engineer B (DEMO)",
    "Field Supervisor C (DEMO)",
    "Electrical Team Lead (DEMO)",
    "Sanitation Officer (DEMO)",
}

DEMO_ADMIN_COMPLAINTS = [
    {
        **DEMO_CITIZEN_COMPLAINTS[0],
        "assigned_department": "Roads & Traffic Engineering",
        "assigned_staff": "Junior Engineer B (DEMO)",
        "is_overdue": True,
        "is_escalated": True,
        "assignment_history": [
            {
                "department": "Roads & Traffic Engineering",
                "staff": "Ward Inspector A (DEMO)",
                "timestamp": "2026-12-10 14:30",
                "note": "Initial ward triage assignment (DEMO).",
            },
            {
                "department": "Roads & Traffic Engineering",
                "staff": "Junior Engineer B (DEMO)",
                "timestamp": "2026-12-11 11:00",
                "note": "Escalated for road patchwork repair crew (DEMO).",
            },
        ],
        "location": {
            "type": "Point",
            "coordinates": [DEMO_CITIZEN_COMPLAINTS[0]["longitude"], DEMO_CITIZEN_COMPLAINTS[0]["latitude"]],
        },
        "location_source": "map_pin",
        "location_captured_at": "2026-12-10 09:14 UTC",
    },
    {
        **DEMO_CITIZEN_COMPLAINTS[1],
        "assigned_department": "Water Supply & Sewerage",
        "assigned_staff": "Field Supervisor C (DEMO)",
        "is_overdue": True,
        "is_escalated": False,
        "assignment_history": [
            {
                "department": "Water Supply & Sewerage",
                "staff": "Field Supervisor C (DEMO)",
                "timestamp": "2026-12-11 09:05",
                "note": "Assigned for urgent pipeline inspection (DEMO).",
            },
        ],
        "location": {
            "type": "Point",
            "coordinates": [DEMO_CITIZEN_COMPLAINTS[1]["longitude"], DEMO_CITIZEN_COMPLAINTS[1]["latitude"]],
        },
        "location_source": "gps",
        "location_captured_at": "2026-12-11 08:39 UTC",
    },
    {
        **DEMO_CITIZEN_COMPLAINTS[2],
        "assigned_department": "Streetlight & Electrical",
        "assigned_staff": "Electrical Team Lead (DEMO)",
        "is_overdue": False,
        "is_escalated": False,
        "assignment_history": [
            {
                "department": "Streetlight & Electrical",
                "staff": "Electrical Team Lead (DEMO)",
                "timestamp": "2026-12-09 10:05",
                "note": "Assigned and resolved fixture replacement (DEMO).",
            },
        ],
        "location": {
            "type": "Point",
            "coordinates": [DEMO_CITIZEN_COMPLAINTS[2]["longitude"], DEMO_CITIZEN_COMPLAINTS[2]["latitude"]],
        },
        "location_source": "manual",
        "location_captured_at": "2026-12-08 19:18 UTC",
    },
    {
        **DEMO_CITIZEN_COMPLAINTS[3],
        "assigned_department": "Stormwater Drainage",
        "assigned_staff": "Unassigned",
        "is_overdue": False,
        "is_escalated": False,
        "assignment_history": [],
        "location": {
            "type": "Point",
            "coordinates": [DEMO_CITIZEN_COMPLAINTS[3]["longitude"], DEMO_CITIZEN_COMPLAINTS[3]["latitude"]],
        },
        "location_source": None,
        "location_captured_at": None,
    },
    {
        "id": "demo-05",
        "complaint_code": "CP-2026-DEMO-05",
        "category": "Garbage and Sanitation",
        "city": "Mumbai",
        "locality": "Dadar East",
        "address_note": "Near Vegetable Market Gate",
        "language": "mr",
        "description": "कचरा कुंडी पूर्णपणे भरली असून तीन दिवसांपासून कचरा उचललेला नाही, परिसरात दुर्गंधी पसरली आहे.",
        "submitted_date": "2026-12-13",
        "priority": "Medium",
        "status": "Submitted",
        "assigned_department": "Solid Waste & Sanitation",
        "assigned_staff": "Sanitation Officer (DEMO)",
        "is_overdue": False,
        "is_escalated": False,
        "assignment_history": [
            {
                "department": "Solid Waste & Sanitation",
                "staff": "Sanitation Officer (DEMO)",
                "timestamp": "2026-12-13 07:20",
                "note": "Routed to Dadar East sanitation ward (DEMO).",
            },
        ],
        "location": {
            "type": "Point",
            "coordinates": [72.8469, 19.0178],
        },
        "location_source": "gps",
        "location_captured_at": "2026-12-13 07:10 UTC",
        "image_url": None,
        "status_history": [
            {
                "status": "Submitted",
                "remarks": "Complaint registered by citizen (DEMO sample).",
                "timestamp": "2026-12-13 07:12",
            },
        ],
        "is_demo": True,
    },
]

DEMO_DUPLICATE_SUGGESTIONS = [
    {
        "pair_id": "DUP-DEMO-01",
        "text_similarity": 0.89,
        "distance_meters": 85,
        "time_diff_hours": 4.5,
        "same_location": True,
        "review_status": "Pending (DEMO)",
        "new_complaint": {
            "complaint_code": "CP-2026-DEMO-01B",
            "category": "Roads and Potholes",
            "city": "Pune",
            "locality": "Kothrud",
            "description": "Deep pothole near Karve Statue bus stop causing two-wheeler skids (DEMO sample).",
        },
        "existing_complaint": DEMO_ADMIN_COMPLAINTS[0],
    },
    {
        "pair_id": "DUP-DEMO-02",
        "text_similarity": 0.81,
        "distance_meters": 118500,
        "time_diff_hours": 26.0,
        "same_location": False,
        "review_status": "Pending (DEMO)",
        "new_complaint": {
            "complaint_code": "CP-2026-DEMO-06",
            "category": "Water Supply and Leakage",
            "city": "Pune",
            "locality": "Wakad",
            "description": "Main water pipeline leaking continuously on the street since morning (DEMO sample).",
        },
        "existing_complaint": DEMO_ADMIN_COMPLAINTS[1],
    },
]

DEMO_ADMIN_ACTIVITY_LOG = [
    {
        "timestamp": "2026-12-13 07:20",
        "action_type": "Assignment",
        "complaint_id": "demo-05",
        "complaint_code": "CP-2026-DEMO-05",
        "actor": "Ward Admin (DEMO)",
        "details": "Assigned to Solid Waste & Sanitation -> Sanitation Officer (DEMO).",
    },
    {
        "timestamp": "2026-12-11 11:05",
        "action_type": "Escalation",
        "complaint_id": "demo-01",
        "complaint_code": "CP-2026-DEMO-01",
        "actor": "Supervisor Admin (DEMO)",
        "details": "Escalated overdue High-priority pothole complaint to Junior Engineer B (DEMO).",
    },
    {
        "timestamp": "2026-12-11 11:00",
        "action_type": "Status Update",
        "complaint_id": "demo-01",
        "complaint_code": "CP-2026-DEMO-01",
        "actor": "Ward Admin (DEMO)",
        "details": "Updated status from Under Review to In Progress.",
    },
    {
        "timestamp": "2026-12-10 18:10",
        "action_type": "Resolution",
        "complaint_id": "demo-03",
        "complaint_code": "CP-2026-DEMO-03",
        "actor": "Electrical Admin (DEMO)",
        "details": "Marked complaint Resolved after LED driver replacement.",
    },
]


def _build_analytics_payload(complaints):
    """Compute all 4 Chart.js datasets dynamically from the provided complaint list."""
    cat_counts = Counter(item["category"] for item in complaints)
    city_counts = Counter(item["city"] for item in complaints)
    dept_counts = Counter(item.get("assigned_department") or "Unassigned" for item in complaints)
    month_counts = Counter((item.get("submitted_date") or "")[:7] for item in complaints if item.get("submitted_date"))

    sorted_months = sorted(month_counts.keys())
    return {
        "total_records": len(complaints),
        "overdue_count": sum(1 for item in complaints if item.get("is_overdue") or item.get("is_escalated")),
        "by_category": {
            "labels": list(cat_counts.keys()),
            "counts": list(cat_counts.values()),
        },
        "by_city": {
            "labels": list(city_counts.keys()),
            "counts": list(city_counts.values()),
        },
        "by_department": {
            "labels": list(dept_counts.keys()),
            "counts": list(dept_counts.values()),
        },
        "by_month": {
            "labels": sorted_months,
            "counts": [month_counts[m] for m in sorted_months],
        },
    }


@preview_app.route("/admin/dashboard", endpoint="admin.dashboard")
def admin_dashboard_preview():
    return render_template(
        "admin/dashboard.html",
        complaints=DEMO_ADMIN_COMPLAINTS,
        is_demo_preview=True,
    )


@preview_app.route("/admin/complaints", endpoint="admin.complaints")
def admin_complaints_preview():
    return render_template(
        "admin/complaints.html",
        complaints=DEMO_ADMIN_COMPLAINTS,
        is_demo_preview=True,
    )


@preview_app.route("/admin/complaint/<complaint_id>", methods=["GET", "POST"], endpoint="admin.complaint_detail")
def admin_complaint_detail_preview(complaint_id):
    complaint = next(
        (
            item
            for item in DEMO_ADMIN_COMPLAINTS
            if item["id"] == complaint_id or item["complaint_code"] == complaint_id
        ),
        None,
    )
    if complaint is None:
        return (
            render_template(
                "admin/complaint_detail.html",
                complaint=None,
                requested_id=complaint_id,
                is_demo_preview=True,
            ),
            404,
        )

    if request.method == "POST":
        action_type = (request.form.get("action_type") or "update").strip()
        new_status = (request.form.get("status") or "").strip()
        new_dept = (request.form.get("assigned_department") or "").strip()
        new_staff = (request.form.get("assigned_staff") or "Unassigned").strip()
        remarks = (request.form.get("remarks") or "").strip()

        errors = []
        if new_status not in ALLOWED_ADMIN_STATUSES:
            errors.append("Invalid complaint status selected.")
        if new_dept not in ALLOWED_DEPARTMENTS:
            errors.append("Invalid department selected.")
        if new_staff not in ALLOWED_STAFF:
            errors.append("Invalid staff member selected.")
        if len(remarks) > 500:
            errors.append("Remarks must be 500 characters or fewer.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "admin/complaint_detail.html",
                    complaint=complaint,
                    is_demo_preview=True,
                ),
                400,
            )

        if action_type == "escalate":
            flash(
                f"Preview escalation validated for {complaint['complaint_code']} -> Senior Officer. "
                "Note: Demo records are unchanged and actual escalation connects in Phase 3/6.",
                "info",
            )
        else:
            flash(
                f"Preview update validated for {complaint['complaint_code']}: "
                f"Status='{new_status}', Department='{new_dept}', Staff='{new_staff}'. "
                "Note: Demo records are unchanged and nothing is saved to MongoDB yet (Phase 3/6).",
                "info",
            )
        return redirect(url_for("admin.complaint_detail", complaint_id=complaint["id"]))

    return render_template(
        "admin/complaint_detail.html",
        complaint=complaint,
        is_demo_preview=True,
    )


@preview_app.route("/admin/duplicates", methods=["GET", "POST"], endpoint="admin.duplicates")
def admin_duplicates_preview():
    if request.method == "POST":
        pair_id = (request.form.get("pair_id") or "").strip()
        decision = (request.form.get("decision") or "").strip()
        if decision not in {"Confirmed Duplicate", "Not Duplicate"}:
            flash("Invalid duplicate review decision.", "danger")
            return (
                render_template(
                    "admin/duplicates.html",
                    duplicate_pairs=DEMO_DUPLICATE_SUGGESTIONS,
                    is_demo_preview=True,
                ),
                400,
            )
        flash(
            f"Preview duplicate review recorded for {pair_id}: '{decision}'. "
            "Note: Complaints are never auto-merged, and demo data is unchanged until Phase 3/6.",
            "info",
        )
        return redirect(url_for("admin.duplicates"))

    return render_template(
        "admin/duplicates.html",
        duplicate_pairs=DEMO_DUPLICATE_SUGGESTIONS,
        is_demo_preview=True,
    )


@preview_app.route("/admin/analytics", endpoint="admin.analytics")
def admin_analytics_preview():
    analytics_data = _build_analytics_payload(DEMO_ADMIN_COMPLAINTS)
    return render_template(
        "admin/analytics.html",
        analytics_data=analytics_data,
        is_demo_preview=True,
    )


@preview_app.route("/admin/activity-log", endpoint="admin.activity_log")
def admin_activity_log_preview():
    return render_template(
        "admin/activity_log.html",
        activity_logs=DEMO_ADMIN_ACTIVITY_LOG,
        is_demo_preview=True,
    )


@preview_app.route("/admin/export-csv", methods=["POST"], endpoint="admin.export_csv")
def admin_export_csv_preview():
    source = (request.form.get("source") or "complaints").strip()
    flash(
        "CSV export is preview-only in Phase 2 (no fake file downloaded). "
        "Real MongoDB CSV report export will be implemented in Phase 3/6.",
        "info",
    )
    if source == "analytics":
        return redirect(url_for("admin.analytics"))
    return redirect(url_for("admin.complaints"))


@preview_app.route("/admin/map", endpoint="admin.map_view")
def admin_map_preview():
    map_complaints = []
    for item in DEMO_ADMIN_COMPLAINTS:
        map_complaints.append(
            {
                "id": item["id"],
                "complaint_code": item["complaint_code"],
                "category": item["category"],
                "city": item["city"],
                "locality": item["locality"],
                "priority": item["priority"],
                "status": item["status"],
                "location": item.get("location"),
                "location_source": item.get("location_source"),
                "is_demo": item.get("is_demo", False),
                "detail_url": url_for("admin.complaint_detail", complaint_id=item["id"]),
            }
        )
    return render_template(
        "admin/map.html",
        map_complaints=map_complaints,
        is_demo_preview=True,
    )


if __name__ == "__main__":
    print("CivicPulse Phase 2 Frontend Preview running at http://127.0.0.1:5000")
    preview_app.run(debug=True, port=5000)
