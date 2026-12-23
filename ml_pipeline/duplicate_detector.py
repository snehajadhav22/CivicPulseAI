"""
Conservative Duplicate Complaint Detection for CivicPulse (Phase 4 - Step 4).

Combines:
1. Multilingual TF-IDF + cosine similarity (word 1-2 & char_wb 3-5 n-grams)
2. Same-city filtering (never compares complaints across different cities)
3. Geographic Haversine distance from GeoJSON [longitude, latitude] coordinates (<= 500 m default)
4. Submission time difference (<= 72 hours default)

Produces suggestions only — never auto-merges, rejects, or modifies complaints.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.pipeline import FeatureUnion

from ml_pipeline.baseline_predictor import (
    MULTILINGUAL_TFIDF_TOKEN_PATTERN,
    prepare_text_for_tfidf,
)

DEFAULT_MAX_DISTANCE_METERS = 500.0
DEFAULT_MAX_TIME_DIFF_HOURS = 72.0
DEFAULT_SIMILARITY_THRESHOLD = 0.45


def validate_geojson_coordinates(location: Any) -> tuple[float, float] | None:
    """
    Validate GeoJSON Point location ([longitude, latitude]) and return (latitude, longitude).
    Returns None when coordinates are missing, non-finite, or out of valid bounds.
    """
    if not isinstance(location, dict):
        return None
    if location.get("type") not in (None, "Point"):
        return None

    coords = location.get("coordinates")
    if not isinstance(coords, (list, tuple)) or len(coords) != 2:
        return None

    lon_raw, lat_raw = coords[0], coords[1]
    if isinstance(lon_raw, bool) or isinstance(lat_raw, bool):
        return None

    try:
        lon = float(lon_raw)
        lat = float(lat_raw)
    except (TypeError, ValueError):
        return None

    if not (math.isfinite(lat) and math.isfinite(lon)):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return lat, lon


def parse_utc_datetime(value: Any) -> datetime | None:
    """Convert a datetime or ISO-8601 timestamp string to timezone-aware UTC datetime."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        normalized = f"{cleaned[:-1]}+00:00" if cleaned.endswith("Z") else cleaned
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    return None


def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute geodesic surface distance in meters between two (lat, lon) points."""
    earth_radius_m = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return earth_radius_m * c


def _build_fallback_similarity_vectorizer() -> FeatureUnion:
    """In-memory multilingual word + char_wb TF-IDF fallback if saved vectorizer is absent."""
    return FeatureUnion(
        [
            (
                "word_tfidf",
                TfidfVectorizer(
                    analyzer="word",
                    token_pattern=MULTILINGUAL_TFIDF_TOKEN_PATTERN,
                    ngram_range=(1, 2),
                    min_df=1,
                    use_idf=False,
                    lowercase=True,
                ),
            ),
            (
                "char_tfidf",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    min_df=1,
                    use_idf=False,
                    lowercase=True,
                ),
            ),
        ]
    )


def compute_text_similarity(
    text_a: str | None,
    lang_a: str | None,
    text_b: str | None,
    lang_b: str | None,
    vectorizer: Any = None,
) -> float:
    """
    Compute clamped cosine similarity in [0.0, 1.0] between two complaint descriptions
    using Step 1 preprocessing and TF-IDF vectors.
    """
    prep_a = prepare_text_for_tfidf(text_a or "", lang_a)
    prep_b = prepare_text_for_tfidf(text_b or "", lang_b)
    if not prep_a or not prep_b:
        return 0.0

    try:
        if vectorizer is not None:
            mat = vectorizer.transform([prep_a, prep_b])
        else:
            fallback_vec = _build_fallback_similarity_vectorizer()
            mat = fallback_vec.fit_transform([prep_a, prep_b])
        sim = float(cosine_similarity(mat[0:1], mat[1:2])[0, 0])
    except Exception:
        return 0.0

    if not math.isfinite(sim):
        return 0.0
    return round(min(1.0, max(0.0, sim)), 4)


def find_duplicate_candidates(
    new_complaint: dict[str, Any],
    candidate_complaints: list[dict[str, Any]],
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    max_distance_meters: float = DEFAULT_MAX_DISTANCE_METERS,
    max_time_diff_hours: float = DEFAULT_MAX_TIME_DIFF_HOURS,
    vectorizer: Any = None,
) -> list[dict[str, Any]]:
    """
    Identify potential duplicate complaints from candidate_complaints using strict
    same-city, distance (<= max_distance_meters), time-window (<= max_time_diff_hours),
    and TF-IDF cosine similarity (>= similarity_threshold) thresholds.
    """
    if not isinstance(new_complaint, dict) or not candidate_complaints:
        return []

    new_city = (new_complaint.get("city") or "").strip()
    new_coords = validate_geojson_coordinates(new_complaint.get("location"))
    new_dt = parse_utc_datetime(new_complaint.get("created_at"))
    new_desc = (new_complaint.get("description") or "").strip()
    new_lang = (new_complaint.get("language") or "").strip() or None
    new_id = new_complaint.get("_id")

    if not new_city or new_coords is None or new_dt is None or not new_desc:
        return []

    new_lat, new_lon = new_coords
    matches: list[dict[str, Any]] = []

    for cand in candidate_complaints:
        if not isinstance(cand, dict):
            continue
        cand_id = cand.get("_id")
        if new_id is not None and cand_id is not None and str(cand_id) == str(new_id):
            continue

        # Never compare across different cities
        cand_city = (cand.get("city") or "").strip()
        if not cand_city or cand_city.lower() != new_city.lower():
            continue

        cand_coords = validate_geojson_coordinates(cand.get("location"))
        cand_dt = parse_utc_datetime(cand.get("created_at"))
        cand_desc = (cand.get("description") or "").strip()
        if cand_coords is None or cand_dt is None or not cand_desc:
            continue

        distance_m = haversine_distance_meters(new_lat, new_lon, cand_coords[0], cand_coords[1])
        if distance_m > max_distance_meters:
            continue

        time_diff_h = abs((new_dt - cand_dt).total_seconds()) / 3600.0
        if time_diff_h > max_time_diff_hours:
            continue

        cand_lang = (cand.get("language") or "").strip() or None
        sim = compute_text_similarity(
            new_desc, new_lang, cand_desc, cand_lang, vectorizer=vectorizer
        )
        if sim < similarity_threshold:
            continue

        matches.append(
            {
                "existing_complaint_id": cand_id,
                "existing_complaint_code": cand.get("complaint_code") or "",
                "text_similarity": sim,
                "distance_meters": round(distance_m, 2),
                "time_diff_hours": round(time_diff_h, 2),
            }
        )

    matches.sort(key=lambda m: (-m["text_similarity"], m["distance_meters"]))
    return matches
