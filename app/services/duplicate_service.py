"""
MongoDB Duplicate Suggestion Service for CivicPulse (Phase 4 - Step 4).

Detects conservative same-city, nearby (<= 500 m), recent (<= 72 h), TF-IDF similar
complaints when a new complaint is stored and records suggestions in `duplicate_suggestions`.
Never creates repeated pair entries and never auto-merges or rejects complaints.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from pymongo import DESCENDING
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.services.ml_service import get_cached_tfidf_vectorizer
from ml_pipeline.duplicate_detector import (
    DEFAULT_MAX_DISTANCE_METERS,
    DEFAULT_MAX_TIME_DIFF_HOURS,
    DEFAULT_SIMILARITY_THRESHOLD,
    find_duplicate_candidates,
    parse_utc_datetime,
    validate_geojson_coordinates,
)


def detect_and_store_duplicate_suggestions(
    db: Database,
    new_complaint_doc: dict[str, Any],
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    max_distance_meters: float = DEFAULT_MAX_DISTANCE_METERS,
    max_time_diff_hours: float = DEFAULT_MAX_TIME_DIFF_HOURS,
    max_suggestions: int = 5,
    max_candidate_scan: int = 200,
) -> list[dict[str, Any]]:
    """
    Search same-city recent complaints in MongoDB and persist conservative duplicate
    suggestions in `db.duplicate_suggestions` without creating repeated pairs.
    """
    if not isinstance(new_complaint_doc, dict):
        return []

    new_id = new_complaint_doc.get("_id")
    city = (new_complaint_doc.get("city") or "").strip()
    created_dt = parse_utc_datetime(new_complaint_doc.get("created_at"))
    coords = validate_geojson_coordinates(new_complaint_doc.get("location"))

    if new_id is None or not city or created_dt is None or coords is None:
        return []

    window_start = created_dt - timedelta(hours=max_time_diff_hours)
    window_end = created_dt + timedelta(hours=max_time_diff_hours)

    try:
        candidates = list(
            db.complaints.find(
                {
                    "_id": {"$ne": new_id},
                    "city": city,
                    "created_at": {"$gte": window_start, "$lte": window_end},
                },
                {
                    "_id": 1,
                    "complaint_code": 1,
                    "city": 1,
                    "language": 1,
                    "description": 1,
                    "location": 1,
                    "created_at": 1,
                },
            )
            .sort("created_at", DESCENDING)
            .limit(max_candidate_scan)
        )
    except PyMongoError:
        return []

    if not candidates:
        return []

    vectorizer = get_cached_tfidf_vectorizer()
    matches = find_duplicate_candidates(
        new_complaint=new_complaint_doc,
        candidate_complaints=candidates,
        similarity_threshold=similarity_threshold,
        max_distance_meters=max_distance_meters,
        max_time_diff_hours=max_time_diff_hours,
        vectorizer=vectorizer,
    )

    created_suggestions: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)

    for match in matches[:max_suggestions]:
        existing_id = match["existing_complaint_id"]
        if existing_id is None:
            continue

        # Prevent creating repeated duplicate suggestions in either pair direction
        existing_pair = db.duplicate_suggestions.find_one(
            {
                "$or": [
                    {"new_complaint_id": new_id, "existing_complaint_id": existing_id},
                    {"new_complaint_id": existing_id, "existing_complaint_id": new_id},
                ]
            },
            {"_id": 1},
        )
        if existing_pair is not None:
            continue

        suggestion_doc = {
            "new_complaint_id": new_id,
            "existing_complaint_id": existing_id,
            "text_similarity": float(match["text_similarity"]),
            "distance_meters": float(match["distance_meters"]),
            "time_diff_hours": float(match["time_diff_hours"]),
            "review_status": "Pending",
            "reviewed_by": None,
            "reviewed_at": None,
            "created_at": now,
        }
        try:
            res = db.duplicate_suggestions.insert_one(suggestion_doc)
            created_suggestions.append(
                {
                    "pair_id": str(res.inserted_id),
                    "existing_complaint_id": str(existing_id),
                    "existing_complaint_code": match["existing_complaint_code"],
                    "text_similarity": suggestion_doc["text_similarity"],
                    "distance_meters": suggestion_doc["distance_meters"],
                    "time_diff_hours": suggestion_doc["time_diff_hours"],
                }
            )
        except PyMongoError:
            continue

    return created_suggestions
