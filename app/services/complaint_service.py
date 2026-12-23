"""
Complaint submission service for CivicPulse (Phase 3 - Module 10).
Validates multilingual complaints, coordinates, timestamps, and optional image uploads,
and persists records to MongoDB using GeoJSON [longitude, latitude] coordinates.
"""

import math
import os
import re
import uuid
from datetime import datetime, timezone
from bson import ObjectId
from bson.errors import InvalidId
from flask import url_for
from pymongo import DESCENDING, ReturnDocument
from pymongo.database import Database
from pymongo.errors import PyMongoError
from werkzeug.utils import secure_filename
from app.services.auth_service import get_allowed_cities
from app.services.duplicate_service import detect_and_store_duplicate_suggestions
from app.services.ml_service import predict_complaint_suggestions

ALLOWED_LANGUAGES = frozenset({"en", "hi", "mr"})
ALLOWED_CATEGORIES = (
    "Garbage and Sanitation",
    "Roads and Potholes",
    "Water Supply and Leakage",
    "Streetlights",
    "Drainage",
    "Other / Unsure",
)
ALLOWED_CATEGORIES_SET = frozenset(ALLOWED_CATEGORIES)
ALLOWED_LOCATION_SOURCES = frozenset({"gps", "map_pin", "manual"})
ALLOWED_INPUT_MODES = frozenset({"text", "voice"})
ALLOWED_IMAGE_EXTENSIONS = frozenset({"jpg", "jpeg", "png", "webp"})
DEFAULT_MAX_IMAGE_BYTES = 5 * 1024 * 1024  # Strict 5 MB limit on actual image content

ISO_DATETIME_REGEX = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?$"
)


def parse_location_captured_at(raw_value: str | None) -> tuple[datetime | None, str | None]:
    """
    Strictly parse an optional ISO-8601 UTC timestamp string.
    Returns (datetime_utc_or_none, error_message_or_none).
    """
    cleaned = (raw_value or "").strip()
    if not cleaned:
        return None, None

    if len(cleaned) > 64 or not ISO_DATETIME_REGEX.match(cleaned):
        return None, "Invalid location capture timestamp format."

    normalized = f"{cleaned[:-1]}+00:00" if cleaned.endswith("Z") else cleaned
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None, "Invalid location capture timestamp."

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)

    return parsed, None


def _detect_image_format(data: bytes) -> str | None:
    """Inspect magic bytes to identify genuine JPEG, PNG, or WEBP image payloads."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def validate_image_upload(
    file_storage,
    max_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
) -> tuple[dict | None, str | None]:
    """
    Validate an optional uploaded image without writing it to disk yet.
    Explicitly rejects path-traversal filenames, enforces strict 5 MB file size,
    verifies extensions with secure_filename, and inspects binary magic bytes.
    """
    if file_storage is None:
        return None, None

    raw_name = file_storage.filename or ""
    if not raw_name.strip():
        return None, None

    # Explicitly reject suspicious path-traversal characters before secure_filename()
    if ".." in raw_name or "/" in raw_name or "\\" in raw_name or "\x00" in raw_name:
        return None, "Invalid filename. Path traversal characters are not allowed."

    cleaned_name = secure_filename(raw_name)
    if not cleaned_name or "." not in cleaned_name:
        return None, "Invalid image filename. Please upload a JPG, JPEG, PNG, or WEBP file."

    ext = cleaned_name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        return None, "Invalid image format. Allowed extensions: JPG, JPEG, PNG, WEBP."

    stream = file_storage.stream
    try:
        if stream.seekable():
            stream.seek(0)
        payload = stream.read(max_bytes + 1)
    except OSError:
        return None, "Could not read the uploaded image file."

    if not payload:
        return None, "Uploaded image file is empty."
    if len(payload) > max_bytes:
        return None, "Image exceeds the 5 MB size limit. Please choose a smaller file."

    detected_format = _detect_image_format(payload)
    expected_format = "jpeg" if ext in {"jpg", "jpeg"} else ext
    if detected_format != expected_format:
        return None, "Uploaded file content does not match a valid JPG, PNG, or WEBP image."

    return {"ext": ext, "data": payload}, None


def save_validated_image(image_info: dict, upload_folder: str) -> tuple[str, str]:
    """Persist validated image bytes under a UUID filename within UPLOAD_FOLDER."""
    os.makedirs(upload_folder, exist_ok=True)
    real_root = os.path.realpath(upload_folder)
    stored_filename = f"{uuid.uuid4().hex}.{image_info['ext']}"
    dest_path = os.path.realpath(os.path.join(real_root, stored_filename))

    if os.path.commonpath([real_root, dest_path]) != real_root:
        raise ValueError("Resolved upload path escaped the upload directory.")

    with open(dest_path, "wb") as handle:
        handle.write(image_info["data"])

    return f"uploads/{stored_filename}", dest_path


def delete_saved_image(abs_path: str | None) -> None:
    """Remove a saved upload if database persistence fails."""
    if abs_path and os.path.isfile(abs_path):
        try:
            os.remove(abs_path)
        except OSError:
            pass


def generate_complaint_code(db: Database, now: datetime) -> str:
    """Atomically increment the yearly complaint counter and build CP-YYYY-NNNNN."""
    counter_doc = db.counters.find_one_and_update(
        {"_id": f"complaint_{now.year}"},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    seq = int(counter_doc["seq"])
    return f"CP-{now.year}-{seq:05d}"


def create_complaint(
    db: Database,
    user_doc: dict,
    form_data,
    files,
    upload_folder: str,
    max_image_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
) -> tuple[dict | None, list[str], dict]:
    """
    Validate a citizen complaint submission and insert it into MongoDB.
    Always binds ownership to user_doc['_id'] from the verified session.
    """
    language = (form_data.get("language") or "").strip()
    category = (form_data.get("category") or "").strip()
    city = (form_data.get("city") or "").strip()
    address_note = re.sub(r"\s+", " ", (form_data.get("address_note") or "")).strip()
    description = re.sub(r"\s+", " ", (form_data.get("description") or "")).strip()
    locality = re.sub(r"\s+", " ", (form_data.get("locality") or "")).strip()
    lat_raw = (form_data.get("latitude") or "").strip()
    lon_raw = (form_data.get("longitude") or "").strip()
    raw_source = (form_data.get("location_source") or "").strip()
    raw_captured_at = (form_data.get("location_captured_at") or "").strip()
    raw_input_mode = (form_data.get("input_mode") or "").strip()

    location_source = raw_source or "manual"
    input_mode = raw_input_mode or "text"

    errors: list[str] = []

    if language not in ALLOWED_LANGUAGES:
        errors.append("Please select a supported language (English, Hindi, or Marathi).")

    if category not in ALLOWED_CATEGORIES_SET:
        errors.append("Please select a valid complaint category.")

    allowed_cities = get_allowed_cities(db)
    if city not in allowed_cities:
        sorted_cities = ", ".join(sorted(allowed_cities))
        errors.append(f"Please select a valid city ({sorted_cities}).")

    if len(locality) < 2 or len(locality) > 100:
        errors.append("Locality / area must be between 2 and 100 characters.")

    if len(address_note) > 200:
        errors.append("Landmark / street note cannot exceed 200 characters.")

    if len(description) < 15 or len(description) > 1000:
        errors.append("Complaint description must be between 15 and 1000 characters.")

    lat = None
    lon = None
    try:
        lat = float(lat_raw)
        lon = float(lon_raw)
        if not (math.isfinite(lat) and math.isfinite(lon)):
            errors.append("Latitude and longitude must be valid numbers.")
        elif not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            errors.append("Map coordinates are out of valid latitude/longitude range.")
    except (TypeError, ValueError):
        errors.append("Please pin a valid complaint location on the map or enter coordinates.")

    if location_source not in ALLOWED_LOCATION_SOURCES:
        errors.append("Invalid location source specified.")

    captured_at_dt, captured_at_err = parse_location_captured_at(raw_captured_at)
    if captured_at_err:
        errors.append(captured_at_err)

    if input_mode not in ALLOWED_INPUT_MODES:
        errors.append("Invalid complaint input mode specified.")

    image_info, image_err = validate_image_upload(
        files.get("complaint_image") if files else None,
        max_bytes=max_image_bytes,
    )
    if image_err:
        errors.append(image_err)

    safe_form = {
        "language": language or "en",
        "category": category,
        "city": city or "Pune",
        "locality": locality,
        "address_note": address_note,
        "description": description,
        "latitude": lat_raw,
        "longitude": lon_raw,
        "location_source": location_source if location_source in ALLOWED_LOCATION_SOURCES else "manual",
        "location_captured_at": raw_captured_at,
        "input_mode": input_mode if input_mode in ALLOWED_INPUT_MODES else "text",
    }

    if errors:
        return None, errors, safe_form

    saved_relative_path: str | None = None
    saved_abs_path: str | None = None
    if image_info is not None:
        try:
            saved_relative_path, saved_abs_path = save_validated_image(image_info, upload_folder)
        except (OSError, ValueError):
            return None, ["Could not store the uploaded image securely. Please try again."], safe_form

    ml_prediction = predict_complaint_suggestions(description, language)

    now = datetime.now(timezone.utc)
    try:
        complaint_code = generate_complaint_code(db, now)
        complaint_doc = {
            "complaint_code": complaint_code,
            "user_id": user_doc["_id"],
            "language": language,
            "description": description,
            "city": city,
            "locality": locality,
            "address_note": address_note or None,
            "location": {
                "type": "Point",
                "coordinates": [round(float(lon), 6), round(float(lat), 6)],
            },
            "location_source": location_source,
            "location_captured_at": captured_at_dt,
            "image_path": saved_relative_path,
            "input_mode": input_mode,
            # Store ML predictions as suggestions only; preserve citizen category & Pending priority
            "citizen_category": category,
            "predicted_category": ml_prediction.get("predicted_category"),
            "final_category": category,
            "predicted_priority": ml_prediction.get("predicted_priority"),
            "final_priority": "Pending",
            "assigned_department": "Unassigned",
            "assigned_staff": "Unassigned",
            "is_overdue": False,
            "is_escalated": False,
            "status": "Submitted",
            "status_history": [
                {
                    "status": "Submitted",
                    "remarks": "Complaint submitted by citizen.",
                    "updated_by": "citizen",
                    "timestamp": now,
                }
            ],
            "assignment_history": [],
            "duplicate_of": None,
            "created_at": now,
            "updated_at": now,
        }
        result = db.complaints.insert_one(complaint_doc)
        complaint_doc["_id"] = result.inserted_id
    except PyMongoError:
        delete_saved_image(saved_abs_path)
        return None, ["Unable to save your complaint right now. Please try again later."], safe_form

    # Run conservative duplicate detection safely; never block/fail complaint submission
    try:
        detect_and_store_duplicate_suggestions(db, complaint_doc)
    except Exception:
        pass

    return {"id": str(result.inserted_id), "complaint_code": complaint_code}, [], safe_form


def format_date_short(value) -> str:
    """Format a UTC datetime into YYYY-MM-DD for table/summary display."""
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return "Unknown"


def format_timestamp_utc(value) -> str | None:
    """Format a UTC datetime into a human-readable 'YYYY-MM-DD HH:MM UTC' string."""
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def serialize_citizen_complaint(doc: dict) -> dict:
    """
    Convert a MongoDB complaint document into a safe citizen view dictionary.
    Extracts [longitude, latitude] from GeoJSON and never exposes user_id or private data.
    """
    coords = (doc.get("location") or {}).get("coordinates")
    latitude = None
    longitude = None
    if isinstance(coords, list) and len(coords) == 2:
        try:
            longitude = float(coords[0])
            latitude = float(coords[1])
        except (TypeError, ValueError):
            latitude = None
            longitude = None

    formatted_history = []
    for entry in doc.get("status_history") or []:
        if not isinstance(entry, dict):
            continue
        formatted_history.append(
            {
                "status": entry.get("status") or "Submitted",
                "remarks": entry.get("remarks") or "",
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
        "latitude": latitude,
        "longitude": longitude,
        "location_source": doc.get("location_source"),
        "location_captured_at": format_timestamp_utc(doc.get("location_captured_at")),
        "input_mode": doc.get("input_mode") or "text",
        "image_url": image_path if isinstance(image_path, str) and image_path.strip() else None,
        "status_history": formatted_history,
        "is_demo": False,
    }


def get_citizen_complaints(db: Database, user_id: ObjectId) -> tuple[list[dict], dict]:
    """
    Fetch complaints owned strictly by user_id (sorted newest first)
    and compute real dashboard statistics from existing MongoDB status values.
    """
    if not isinstance(user_id, ObjectId):
        return [], {"total": 0, "submitted": 0, "in_progress": 0, "resolved": 0}

    cursor = db.complaints.find({"user_id": user_id}).sort("created_at", DESCENDING)
    complaints = [serialize_citizen_complaint(doc) for doc in cursor]

    counts = {
        "total": len(complaints),
        "submitted": sum(1 for item in complaints if item["status"] == "Submitted"),
        "in_progress": sum(
            1 for item in complaints if item["status"] in {"Under Review", "In Progress"}
        ),
        "resolved": sum(1 for item in complaints if item["status"] == "Resolved"),
    }
    return complaints, counts


def get_citizen_complaint_by_id(
    db: Database,
    complaint_id: str,
    user_id: ObjectId,
) -> dict | None:
    """
    Retrieve a single complaint only if it matches both complaint_id and user_id.
    Returns None for invalid ObjectIds, missing records, or records owned by other users.
    """
    if not isinstance(user_id, ObjectId):
        return None
    try:
        oid = ObjectId(complaint_id)
    except (InvalidId, TypeError):
        return None

    doc = db.complaints.find_one({"_id": oid, "user_id": user_id})
    if not doc:
        return None
    return serialize_citizen_complaint(doc)


def _normalize_lookup_token(value: str | None) -> str:
    """Normalize a spoken or typed complaint ID for flexible matching."""
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def build_localized_voice_status_text(complaint: dict, lang: str = "en") -> str:
    """Build a clear, honest status announcement in English, Hindi, or Marathi from real record fields."""
    code = complaint.get("complaint_code") or ""
    category = complaint.get("category") or ""
    locality = complaint.get("locality") or ""
    city = complaint.get("city") or ""
    status = complaint.get("status") or "Submitted"
    priority = complaint.get("priority") or "Pending"
    history = complaint.get("status_history") or []
    latest_remark = (history[-1].get("remarks") or "").strip() if history else ""

    if lang == "hi":
        base = (
            f"शिकायत {code} ({category}, {locality}, {city}) की वर्तमान स्थिति {status} है "
            f"और प्राथमिकता {priority} है।"
        )
        if latest_remark:
            base = f"{base} नवीनतम टिप्पणी: {latest_remark}"
        return base

    if lang == "mr":
        base = (
            f"तक्रार {code} ({category}, {locality}, {city}) ची सद्यस्थिती {status} आहे "
            f"आणि प्राधान्य {priority} आहे."
        )
        if latest_remark:
            base = f"{base} अद्ययावत नोंद: {latest_remark}"
        return base

    base = (
        f"Complaint {code} for {category} in {locality}, {city} "
        f"is currently {status}, with {priority} priority."
    )
    if latest_remark:
        base = f"{base} Latest update: {latest_remark}"
    return base


def lookup_citizen_complaint_for_voice(
    db: Database,
    user_id: ObjectId,
    raw_query: str | None,
    lang: str = "en",
) -> dict:
    """
    Look up a complaint owned strictly by user_id matching spoken/typed complaint code or ID.
    Never accesses or reveals complaints submitted by other citizens.
    """
    clean_lang = lang if lang in ALLOWED_LANGUAGES else "en"
    norm_query = _normalize_lookup_token(raw_query)
    if not norm_query or not isinstance(user_id, ObjectId):
        return {"found": False, "complaint": None, "speech_text": ""}

    cursor = db.complaints.find({"user_id": user_id}).sort("created_at", DESCENDING)
    own_docs = list(cursor)
    if not own_docs:
        return {"found": False, "complaint": None, "speech_text": "", "total_owned": 0}

    matched_doc = None
    # Prefer exact normalized complaint_code or ObjectId match first
    for doc in own_docs:
        code_norm = _normalize_lookup_token(doc.get("complaint_code"))
        id_norm = _normalize_lookup_token(str(doc["_id"]))
        if norm_query == code_norm or norm_query == id_norm:
            matched_doc = doc
            break

    # Fall back to unambiguous substring match on the citizen's own records only
    if matched_doc is None and len(norm_query) >= 4:
        for doc in own_docs:
            code_norm = _normalize_lookup_token(doc.get("complaint_code"))
            if norm_query in code_norm or (code_norm and code_norm in norm_query):
                matched_doc = doc
                break

    if matched_doc is None:
        return {"found": False, "complaint": None, "speech_text": "", "total_owned": len(own_docs)}

    serialized = serialize_citizen_complaint(matched_doc)
    serialized["detail_url"] = url_for("citizen.complaint_detail", complaint_id=serialized["id"])
    serialized["latest_remark"] = (
        serialized["status_history"][-1]["remarks"] if serialized["status_history"] else ""
    )
    speech_text = build_localized_voice_status_text(serialized, clean_lang)
    return {
        "found": True,
        "complaint": serialized,
        "speech_text": speech_text,
        "total_owned": len(own_docs),
    }
