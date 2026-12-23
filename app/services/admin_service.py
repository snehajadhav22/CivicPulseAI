"""
Admin backend service for CivicPulse (Phase 3 - Module 12).
Connects admin dashboard, complaint management (search/filter/sort/pagination),
status & existing-field assignment updates, status/assignment history, activity logs,
analytics, map pins, duplicate review queue, and sanitized CSV export to MongoDB.
"""

import csv
import io
import math
import re
from collections import Counter
from datetime import datetime, timezone
from bson import ObjectId
from bson.errors import InvalidId
from flask import url_for
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database
from app.db.schema import COMPLAINT_STATUSES, DUPLICATE_REVIEW_STATUSES
from app.services.auth_service import get_allowed_cities
from app.services.complaint_service import (
    ALLOWED_CATEGORIES,
    ALLOWED_CATEGORIES_SET,
    format_date_short,
    format_timestamp_utc,
)

ALLOWED_ADMIN_STATUSES = tuple(COMPLAINT_STATUSES)
ALLOWED_ADMIN_STATUSES_SET = frozenset(ALLOWED_ADMIN_STATUSES)
ALLOWED_ADMIN_PRIORITIES = ("Pending", "Low", "Medium", "High")
ALLOWED_ADMIN_PRIORITIES_SET = frozenset(ALLOWED_ADMIN_PRIORITIES)

ALLOWED_DEPARTMENTS = (
    "Unassigned",
    "Solid Waste & Sanitation",
    "Roads & Traffic Engineering",
    "Water Supply & Sewerage",
    "Streetlight & Electrical",
    "Stormwater Drainage",
    "Ward General Administration",
)
ALLOWED_DEPARTMENTS_SET = frozenset(ALLOWED_DEPARTMENTS)

LIVE_STAFF_OPTIONS = (
    "Unassigned",
    "Ward Inspector A",
    "Junior Engineer B",
    "Field Supervisor C",
    "Electrical Team Lead",
    "Sanitation Officer",
)
ALLOWED_STAFF_SET = frozenset(LIVE_STAFF_OPTIONS)

ALLOWED_PAGE_SIZES = (3, 5, 10, 25)
ALLOWED_SORTS = frozenset({"newest", "oldest", "priority"})
ALLOWED_DUPLICATE_DECISIONS = frozenset({"Confirmed Duplicate", "Not Duplicate"})


def normalize_admin_city_selection(db: Database, raw_city: str | None) -> str | None:
    """Validate an admin city-scope selection against active cities or 'all'."""
    cleaned = (raw_city or "").strip()
    if cleaned.lower() == "all":
        return "all"
    allowed = get_allowed_cities(db)
    if cleaned in allowed:
        return cleaned
    return None


def set_admin_last_selected_city(db: Database, admin_user: dict, selected_city: str) -> None:
    """Persist the admin's last selected workspace city without changing user['city']."""
    now = datetime.now(timezone.utc)
    db.users.update_one(
        {"_id": admin_user["_id"], "role": "admin"},
        {"$set": {"last_selected_city": selected_city, "updated_at": now}},
    )


def _city_scope_query(city_scope: str | None) -> dict:
    """Return a MongoDB filter restricting complaints to city_scope when set."""
    if city_scope:
        return {"city": city_scope}
    return {}


def _csv_safe_cell(value) -> str:
    """Neutralize spreadsheet formula injection characters before CSV serialization."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def serialize_admin_complaint(doc: dict) -> dict:
    """Convert a MongoDB complaint document into a safe admin view dictionary (no PII)."""
    location = doc.get("location")
    if not isinstance(location, dict):
        location = None

    formatted_status_history = []
    for entry in doc.get("status_history") or []:
        if not isinstance(entry, dict):
            continue
        formatted_status_history.append(
            {
                "status": entry.get("status") or "Submitted",
                "remarks": entry.get("remarks") or "",
                "updated_by": entry.get("updated_by") or "",
                "timestamp": format_timestamp_utc(entry.get("timestamp")) or "",
            }
        )

    formatted_assign_history = []
    for entry in doc.get("assignment_history") or []:
        if not isinstance(entry, dict):
            continue
        formatted_assign_history.append(
            {
                "department": entry.get("department") or "Unassigned",
                "staff": entry.get("staff") or "Unassigned",
                "note": entry.get("note") or "",
                "updated_by": entry.get("updated_by") or "",
                "timestamp": format_timestamp_utc(entry.get("timestamp")) or "",
            }
        )

    image_path = doc.get("image_path")
    return {
        "id": str(doc["_id"]),
        "complaint_code": doc.get("complaint_code") or "",
        "citizen_category": doc.get("citizen_category") or doc.get("final_category") or "Other / Unsure",
        "predicted_category": doc.get("predicted_category"),
        "category": doc.get("final_category") or "Other / Unsure",
        "description": doc.get("description") or "",
        "city": doc.get("city") or "",
        "locality": doc.get("locality") or "",
        "address_note": doc.get("address_note"),
        "language": doc.get("language") or "en",
        "submitted_date": format_date_short(doc.get("created_at")),
        "predicted_priority": doc.get("predicted_priority"),
        "priority": doc.get("final_priority") or "Pending",
        "status": doc.get("status") or "Submitted",
        "assigned_department": doc.get("assigned_department") or "Unassigned",
        "assigned_staff": doc.get("assigned_staff") or "Unassigned",
        "is_overdue": bool(doc.get("is_overdue", False)),
        "is_escalated": bool(doc.get("is_escalated", False)),
        "location": location,
        "location_source": doc.get("location_source"),
        "location_captured_at": format_timestamp_utc(doc.get("location_captured_at")),
        "input_mode": doc.get("input_mode") or "text",
        "image_url": image_path if isinstance(image_path, str) and image_path.strip() else None,
        "status_history": formatted_status_history,
        "assignment_history": formatted_assign_history,
        "is_demo": False,
    }


def _build_complaint_filter_query(params: dict, city_scope: str | None = None) -> tuple[dict, dict]:
    """Build sanitized MongoDB filter dict and normalized UI filter state."""
    q = (params.get("q") or "").strip()[:120]
    city = city_scope if city_scope else (params.get("city") or "all").strip()
    category = (params.get("category") or "all").strip()
    priority = (params.get("priority") or "all").strip()
    status = (params.get("status") or "all").strip()
    overdue_raw = (params.get("overdue") or "").strip().lower()
    overdue = overdue_raw in {"1", "true", "on", "yes"}
    sort_by = (params.get("sort") or "newest").strip().lower()
    if sort_by not in ALLOWED_SORTS:
        sort_by = "newest"

    mongo_query: dict = {}
    if city and city != "all":
        mongo_query["city"] = city
    if category and category != "all":
        mongo_query["final_category"] = category
    if priority and priority != "all":
        mongo_query["final_priority"] = priority
    if status and status != "all":
        mongo_query["status"] = status
    if overdue:
        mongo_query["$or"] = [{"is_overdue": True}, {"is_escalated": True}]

    if q:
        safe_regex = {"$regex": re.escape(q), "$options": "i"}
        text_or = [
            {"complaint_code": safe_regex},
            {"final_category": safe_regex},
            {"city": safe_regex},
            {"locality": safe_regex},
            {"description": safe_regex},
            {"assigned_department": safe_regex},
            {"assigned_staff": safe_regex},
        ]
        if "$or" in mongo_query:
            mongo_query = {"$and": [mongo_query, {"$or": text_or}]}
        else:
            mongo_query["$or"] = text_or

    normalized = {
        "q": q,
        "city": city or "all",
        "category": category or "all",
        "priority": priority or "all",
        "status": status or "all",
        "overdue": overdue,
        "sort": sort_by,
    }
    return mongo_query, normalized


def get_admin_dashboard_data(db: Database, city_scope: str | None = None) -> dict:
    """Compute live KPI counts, city breakdown, SLA flags, and recent complaints queue."""
    base_filter = _city_scope_query(city_scope)
    all_docs = list(
        db.complaints.find(
            base_filter,
            {
                "complaint_code": 1,
                "citizen_category": 1,
                "predicted_category": 1,
                "final_category": 1,
                "description": 1,
                "city": 1,
                "locality": 1,
                "language": 1,
                "predicted_priority": 1,
                "final_priority": 1,
                "status": 1,
                "assigned_department": 1,
                "assigned_staff": 1,
                "is_overdue": 1,
                "is_escalated": 1,
                "created_at": 1,
            },
        ).sort("created_at", DESCENDING)
    )

    counts = {
        "total": len(all_docs),
        "submitted": 0,
        "under_review": 0,
        "in_progress": 0,
        "resolved": 0,
        "rejected": 0,
        "high_priority": 0,
        "mumbai": 0,
        "pune": 0,
        "nashik": 0,
        "overdue": 0,
        "escalated": 0,
    }

    for doc in all_docs:
        st = doc.get("status")
        if st == "Submitted":
            counts["submitted"] += 1
        elif st == "Under Review":
            counts["under_review"] += 1
        elif st == "In Progress":
            counts["in_progress"] += 1
        elif st == "Resolved":
            counts["resolved"] += 1
        elif st == "Rejected":
            counts["rejected"] += 1

        if doc.get("final_priority") == "High":
            counts["high_priority"] += 1

        city = doc.get("city")
        if city == "Mumbai":
            counts["mumbai"] += 1
        elif city == "Pune":
            counts["pune"] += 1
        elif city == "Nashik":
            counts["nashik"] += 1

        if doc.get("is_overdue"):
            counts["overdue"] += 1
        if doc.get("is_escalated"):
            counts["escalated"] += 1

    recent_complaints = [serialize_admin_complaint(doc) for doc in all_docs[:15]]
    return {"complaints": recent_complaints, "summary_counts": counts}


def query_admin_complaints(db: Database, params: dict, city_scope: str | None = None) -> dict:
    """Search, filter, sort, and paginate complaints directly against MongoDB."""
    mongo_query, filters = _build_complaint_filter_query(params, city_scope=city_scope)

    try:
        per_page = int(params.get("per_page", 10))
    except (TypeError, ValueError):
        per_page = 10
    if per_page not in ALLOWED_PAGE_SIZES:
        per_page = 10

    try:
        page = int(params.get("page", 1))
    except (TypeError, ValueError):
        page = 1
    if page < 1:
        page = 1

    total_all = db.complaints.count_documents(_city_scope_query(city_scope))
    total_matching = db.complaints.count_documents(mongo_query)
    total_pages = max(1, math.ceil(total_matching / per_page)) if total_matching else 1
    if page > total_pages:
        page = total_pages

    skip_count = (page - 1) * per_page

    if filters["sort"] == "priority":
        pipeline = [
            {"$match": mongo_query},
            {
                "$addFields": {
                    "_priority_rank": {
                        "$switch": {
                            "branches": [
                                {"case": {"$eq": ["$final_priority", "High"]}, "then": 0},
                                {"case": {"$eq": ["$final_priority", "Medium"]}, "then": 1},
                                {"case": {"$eq": ["$final_priority", "Low"]}, "then": 2},
                            ],
                            "default": 3,
                        }
                    }
                }
            },
            {"$sort": {"_priority_rank": 1, "created_at": -1}},
            {"$skip": skip_count},
            {"$limit": per_page},
        ]
        docs = list(db.complaints.aggregate(pipeline))
    else:
        sort_dir = ASCENDING if filters["sort"] == "oldest" else DESCENDING
        docs = list(
            db.complaints.find(mongo_query)
            .sort("created_at", sort_dir)
            .skip(skip_count)
            .limit(per_page)
        )

    complaints = [serialize_admin_complaint(doc) for doc in docs]
    return {
        "complaints": complaints,
        "filters": filters,
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total_matching": total_matching,
            "total_all": total_all,
            "total_pages": total_pages,
        },
    }


def get_admin_complaint_by_id(
    db: Database,
    complaint_id: str,
    city_scope: str | None = None,
) -> dict | None:
    """Fetch a single complaint record by ObjectId within the active city scope."""
    try:
        oid = ObjectId(complaint_id)
    except (InvalidId, TypeError):
        return None
    query = {"_id": oid, **_city_scope_query(city_scope)}
    doc = db.complaints.find_one(query)
    if not doc:
        return None
    return serialize_admin_complaint(doc)


def _record_activity_log(
    db: Database,
    complaint_oid: ObjectId,
    complaint_code: str,
    action_type: str,
    admin_user: dict,
    details: str,
    now: datetime,
) -> None:
    """Persist a validated audit entry into db.admin_activity_logs."""
    clean_details = details.strip()
    if len(clean_details) < 3:
        clean_details = "Administrative update recorded."
    if len(clean_details) > 500:
        clean_details = clean_details[:497] + "..."

    db.admin_activity_logs.insert_one(
        {
            "complaint_id": complaint_oid,
            "complaint_code": complaint_code,
            "action_type": action_type,
            "actor_id": admin_user["_id"],
            "actor_name": admin_user["full_name"],
            "details": clean_details,
            "timestamp": now,
        }
    )


def update_admin_complaint(
    db: Database,
    complaint_id: str,
    admin_user: dict,
    form_data,
    city_scope: str | None = None,
) -> tuple[bool, list[str], str]:
    """
    Validate and apply status update, existing-field department/staff assignment,
    or escalation for a complaint, preserving existing history and writing audit logs.
    Enforces city_scope when a single city is active.
    Returns (success, errors, feedback_message).
    """
    try:
        oid = ObjectId(complaint_id)
    except (InvalidId, TypeError):
        return False, ["Invalid complaint identifier."], ""

    existing_doc = db.complaints.find_one({"_id": oid, **_city_scope_query(city_scope)})
    if not existing_doc:
        return False, ["Complaint record not found in the selected city scope."], ""

    action_type = (form_data.get("action_type") or "update").strip()
    if action_type not in {"update", "escalate"}:
        return False, ["Invalid admin action requested."], ""

    new_status = (form_data.get("status") or "").strip()
    new_dept = (form_data.get("assigned_department") or "").strip()
    new_staff = (form_data.get("assigned_staff") or "Unassigned").strip()
    raw_final_category = form_data.get("final_category")
    raw_final_priority = form_data.get("final_priority")
    new_final_category = (
        raw_final_category.strip()
        if raw_final_category is not None
        else (existing_doc.get("final_category") or "Other / Unsure")
    )
    new_final_priority = (
        raw_final_priority.strip()
        if raw_final_priority is not None
        else (existing_doc.get("final_priority") or "Pending")
    )
    remarks = (form_data.get("remarks") or "").strip()

    errors: list[str] = []
    if new_status not in ALLOWED_ADMIN_STATUSES_SET:
        errors.append("Invalid complaint status selected.")
    if new_dept not in ALLOWED_DEPARTMENTS_SET:
        errors.append("Invalid department selected.")
    if new_staff not in ALLOWED_STAFF_SET:
        errors.append("Invalid staff option selected.")
    if new_final_category not in ALLOWED_CATEGORIES_SET:
        errors.append("Invalid final category selected.")
    if new_final_priority not in ALLOWED_ADMIN_PRIORITIES_SET:
        errors.append("Invalid final priority selected.")
    if len(remarks) > 500:
        errors.append("Remarks must be 500 characters or fewer.")

    if errors:
        return False, errors, ""

    now = datetime.now(timezone.utc)
    old_status = existing_doc.get("status") or "Submitted"
    old_dept = existing_doc.get("assigned_department") or "Unassigned"
    old_staff = existing_doc.get("assigned_staff") or "Unassigned"
    old_final_category = existing_doc.get("final_category") or "Other / Unsure"
    old_final_priority = existing_doc.get("final_priority") or "Pending"
    complaint_code = existing_doc.get("complaint_code") or str(oid)

    status_changed = new_status != old_status
    assignment_changed = (new_dept != old_dept) or (new_staff != old_staff)
    category_changed = new_final_category != old_final_category
    priority_changed = new_final_priority != old_final_priority
    escalating = action_type == "escalate"

    set_fields: dict = {
        "status": new_status,
        "assigned_department": new_dept,
        "assigned_staff": new_staff,
        "final_category": new_final_category,
        "final_priority": new_final_priority,
        "updated_at": now,
    }
    if escalating:
        set_fields["is_escalated"] = True

    push_fields: dict = {}

    # Preserve all existing status history entries; append only when status actually changes
    if status_changed:
        status_remark = remarks or f"Status updated from '{old_status}' to '{new_status}'."
        push_fields["status_history"] = {
            "status": new_status,
            "remarks": status_remark,
            "updated_by": admin_user["full_name"],
            "timestamp": now,
        }

    if assignment_changed:
        assign_note = remarks or f"Assigned to {new_dept} ({new_staff})."
        push_fields["assignment_history"] = {
            "department": new_dept,
            "staff": new_staff,
            "note": assign_note,
            "updated_by": admin_user["full_name"],
            "timestamp": now,
        }

    update_ops: dict = {"$set": set_fields}
    if push_fields:
        update_ops["$push"] = push_fields

    db.complaints.update_one({"_id": oid}, update_ops)

    # Record matching audit trail entries in admin_activity_logs
    if status_changed:
        log_type = "Resolution" if new_status == "Resolved" else "Status Update"
        detail_msg = f"Updated status from {old_status} to {new_status}."
        if remarks:
            detail_msg = f"{detail_msg} Remarks: {remarks}"
        _record_activity_log(db, oid, complaint_code, log_type, admin_user, detail_msg, now)

    if assignment_changed:
        assign_detail = f"Assigned to {new_dept} -> {new_staff}."
        if remarks:
            assign_detail = f"{assign_detail} Note: {remarks}"
        _record_activity_log(db, oid, complaint_code, "Assignment", admin_user, assign_detail, now)

    if escalating:
        esc_detail = f"Escalated complaint {complaint_code} (Dept: {new_dept}, Staff: {new_staff})."
        if remarks:
            esc_detail = f"{esc_detail} Remarks: {remarks}"
        _record_activity_log(db, oid, complaint_code, "Escalation", admin_user, esc_detail, now)

    if category_changed or priority_changed:
        triage_parts = []
        if category_changed:
            triage_parts.append(f"final category '{old_final_category}' -> '{new_final_category}'")
        if priority_changed:
            triage_parts.append(f"final priority '{old_final_priority}' -> '{new_final_priority}'")
        triage_msg = "Admin approved " + " and ".join(triage_parts) + "."
        if remarks:
            triage_msg = f"{triage_msg} Remarks: {remarks}"
        _record_activity_log(db, oid, complaint_code, "Status Update", admin_user, triage_msg, now)

    if not (status_changed or assignment_changed or category_changed or priority_changed or escalating):
        return True, [], f"No field changes detected for {complaint_code}; existing history preserved."

    if escalating:
        return True, [], f"Complaint {complaint_code} has been escalated and logged."
    return True, [], f"Complaint {complaint_code} updated successfully."


def get_admin_activity_logs(
    db: Database,
    limit: int = 100,
    city_scope: str | None = None,
) -> list[dict]:
    """Fetch chronological admin activity log records scoped to city_scope when active."""
    log_query: dict = {}
    if city_scope:
        city_complaint_ids = [
            doc["_id"] for doc in db.complaints.find({"city": city_scope}, {"_id": 1})
        ]
        if not city_complaint_ids:
            return []
        log_query["complaint_id"] = {"$in": city_complaint_ids}

    cursor = (
        db.admin_activity_logs.find(log_query)
        .sort([("timestamp", DESCENDING), ("_id", DESCENDING)])
        .limit(limit)
    )
    logs = []
    for doc in cursor:
        logs.append(
            {
                "timestamp": format_timestamp_utc(doc.get("timestamp")) or "",
                "action_type": doc.get("action_type") or "Status Update",
                "complaint_id": str(doc["complaint_id"]),
                "complaint_code": doc.get("complaint_code") or "",
                "actor": doc.get("actor_name") or "Admin",
                "details": doc.get("details") or "",
            }
        )
    return logs


def get_admin_map_data(db: Database, city_scope: str | None = None) -> list[dict]:
    """Return GeoJSON complaint map payloads for complaints within the active city scope."""
    cursor = db.complaints.find(
        _city_scope_query(city_scope),
        {
            "complaint_code": 1,
            "final_category": 1,
            "city": 1,
            "locality": 1,
            "final_priority": 1,
            "status": 1,
            "location": 1,
            "location_source": 1,
        },
    ).sort("created_at", DESCENDING)

    items = []
    for doc in cursor:
        cid = str(doc["_id"])
        items.append(
            {
                "id": cid,
                "complaint_code": doc.get("complaint_code") or "",
                "category": doc.get("final_category") or "Other / Unsure",
                "city": doc.get("city") or "",
                "locality": doc.get("locality") or "",
                "priority": doc.get("final_priority") or "Pending",
                "status": doc.get("status") or "Submitted",
                "location": doc.get("location"),
                "location_source": doc.get("location_source"),
                "is_demo": False,
                "detail_url": url_for("admin.complaint_detail", complaint_id=cid),
            }
        )
    return items


def get_admin_analytics_data(db: Database, city_scope: str | None = None) -> dict:
    """Compute Chart.js analytics dynamically from live db.complaints in active city scope."""
    docs = list(
        db.complaints.find(
            _city_scope_query(city_scope),
            {
                "final_category": 1,
                "city": 1,
                "assigned_department": 1,
                "created_at": 1,
                "is_overdue": 1,
                "is_escalated": 1,
            },
        )
    )

    cat_counts = Counter((doc.get("final_category") or "Other / Unsure") for doc in docs)
    city_counts = Counter((doc.get("city") or "Unknown") for doc in docs)
    dept_counts = Counter((doc.get("assigned_department") or "Unassigned") for doc in docs)
    month_counts = Counter(
        format_date_short(doc.get("created_at"))[:7]
        for doc in docs
        if doc.get("created_at") is not None
    )
    sorted_months = sorted(month_counts.keys())

    return {
        "total_records": len(docs),
        "overdue_count": sum(
            1 for doc in docs if doc.get("is_overdue") or doc.get("is_escalated")
        ),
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


def get_admin_duplicate_suggestions(db: Database, city_scope: str | None = None) -> list[dict]:
    """Load flagged duplicate pairs without auto-merging, enforcing city_scope on both complaints."""
    suggestions = list(db.duplicate_suggestions.find().sort("created_at", DESCENDING))
    if not suggestions:
        return []

    complaint_ids = set()
    for pair in suggestions:
        complaint_ids.add(pair["new_complaint_id"])
        complaint_ids.add(pair["existing_complaint_id"])

    complaints_by_id = {
        doc["_id"]: serialize_admin_complaint(doc)
        for doc in db.complaints.find({"_id": {"$in": list(complaint_ids)}})
    }

    formatted_pairs = []
    for pair in suggestions:
        new_c = complaints_by_id.get(pair["new_complaint_id"])
        ext_c = complaints_by_id.get(pair["existing_complaint_id"])
        if not new_c or not ext_c:
            continue
        if city_scope and (new_c["city"] != city_scope or ext_c["city"] != city_scope):
            continue
        dist = float(pair.get("distance_meters", 0))
        formatted_pairs.append(
            {
                "pair_id": str(pair["_id"]),
                "text_similarity": float(pair.get("text_similarity", 0)),
                "distance_meters": int(round(dist)),
                "time_diff_hours": round(float(pair.get("time_diff_hours", 0)), 1),
                "same_location": dist <= 500 and new_c["city"] == ext_c["city"],
                "review_status": pair.get("review_status") or "Pending",
                "new_complaint": new_c,
                "existing_complaint": ext_c,
            }
        )
    return formatted_pairs


def get_duplicate_suggestions_for_complaint(
    db: Database,
    complaint_id: str,
    city_scope: str | None = None,
) -> list[dict]:
    """Return city-scoped duplicate suggestions involving complaint_id for admin detail view."""
    try:
        oid = ObjectId(complaint_id)
    except (InvalidId, TypeError):
        return []

    all_pairs = get_admin_duplicate_suggestions(db, city_scope=city_scope)
    target = str(oid)
    related: list[dict] = []
    for pair in all_pairs:
        if pair["new_complaint"]["id"] == target:
            other = pair["existing_complaint"]
            role = "counterpart_existing"
        elif pair["existing_complaint"]["id"] == target:
            other = pair["new_complaint"]
            role = "counterpart_new"
        else:
            continue
        related.append(
            {
                "pair_id": pair["pair_id"],
                "text_similarity": pair["text_similarity"],
                "distance_meters": pair["distance_meters"],
                "time_diff_hours": pair["time_diff_hours"],
                "same_location": pair["same_location"],
                "review_status": pair["review_status"],
                "other_complaint": other,
                "role": role,
            }
        )
    return related


def review_duplicate_suggestion(
    db: Database,
    pair_id: str,
    decision: str,
    admin_user: dict,
    city_scope: str | None = None,
) -> tuple[bool, str]:
    """Record a human-in-the-loop duplicate review decision without merging complaints."""
    if decision not in ALLOWED_DUPLICATE_DECISIONS or decision not in DUPLICATE_REVIEW_STATUSES:
        return False, "Invalid duplicate review decision."

    try:
        oid = ObjectId(pair_id)
    except (InvalidId, TypeError):
        return False, "Invalid duplicate suggestion identifier."

    pair_doc = db.duplicate_suggestions.find_one({"_id": oid})
    if not pair_doc:
        return False, "Duplicate suggestion record not found."

    new_comp = db.complaints.find_one(
        {"_id": pair_doc["new_complaint_id"]}, {"complaint_code": 1, "city": 1}
    )
    ext_comp = db.complaints.find_one(
        {"_id": pair_doc["existing_complaint_id"]}, {"complaint_code": 1, "city": 1}
    )
    if city_scope:
        if (
            not new_comp
            or not ext_comp
            or new_comp.get("city") != city_scope
            or ext_comp.get("city") != city_scope
        ):
            return False, "Duplicate suggestion does not match the active city scope."

    now = datetime.now(timezone.utc)
    db.duplicate_suggestions.update_one(
        {"_id": oid},
        {
            "$set": {
                "review_status": decision,
                "reviewed_by": admin_user["_id"],
                "reviewed_at": now,
            }
        },
    )

    comp_code = (new_comp or {}).get("complaint_code") or str(pair_doc["new_complaint_id"])
    _record_activity_log(
        db,
        pair_doc["new_complaint_id"],
        comp_code,
        "Duplicate Review",
        admin_user,
        f"Marked duplicate suggestion as '{decision}' (complaints kept separate).",
        now,
    )
    return True, f"Duplicate review saved as '{decision}'. No complaints were auto-merged."


def build_admin_csv(db: Database, params: dict, city_scope: str | None = None) -> str:
    """Generate a sanitized, non-PII CSV report from filtered MongoDB complaints."""
    mongo_query, _ = _build_complaint_filter_query(params, city_scope=city_scope)
    docs = list(db.complaints.find(mongo_query).sort("created_at", DESCENDING))

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Complaint Code",
            "Category",
            "Priority",
            "Status",
            "City",
            "Locality",
            "Language",
            "Department",
            "Assigned Staff",
            "Overdue",
            "Escalated",
            "Latitude",
            "Longitude",
            "Submitted Date",
        ]
    )

    for doc in docs:
        coords = (doc.get("location") or {}).get("coordinates") or []
        lon_val = coords[0] if len(coords) == 2 else ""
        lat_val = coords[1] if len(coords) == 2 else ""
        writer.writerow(
            [
                _csv_safe_cell(doc.get("complaint_code", "")),
                _csv_safe_cell(doc.get("final_category", "")),
                _csv_safe_cell(doc.get("final_priority", "Pending")),
                _csv_safe_cell(doc.get("status", "")),
                _csv_safe_cell(doc.get("city", "")),
                _csv_safe_cell(doc.get("locality", "")),
                _csv_safe_cell(doc.get("language", "")),
                _csv_safe_cell(doc.get("assigned_department", "Unassigned")),
                _csv_safe_cell(doc.get("assigned_staff", "Unassigned")),
                _csv_safe_cell(bool(doc.get("is_overdue", False))),
                _csv_safe_cell(bool(doc.get("is_escalated", False))),
                _csv_safe_cell(lat_val),
                _csv_safe_cell(lon_val),
                _csv_safe_cell(format_date_short(doc.get("created_at"))),
            ]
        )

    return output.getvalue()
