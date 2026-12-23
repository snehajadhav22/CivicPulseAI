"""
Flask ML Service for CivicPulse (Phase 4 - Step 5).

Safely wraps trained baseline category and priority models for request-time prediction:
- Uses cached joblib model bundles via load_baseline_models() (no per-request disk reload).
- Returns suggestion-only outputs (never mutates final_category or final_priority).
- Degrades gracefully if model files are absent, corrupt, or input text is invalid.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ml_pipeline.baseline_predictor import (
    load_baseline_models,
    predict_complaint_baseline,
)


def get_cached_tfidf_vectorizer(models_dir: str | Path | None = None) -> Any:
    """Return the cached multilingual TF-IDF FeatureUnion if available, else None."""
    try:
        bundle = load_baseline_models(str(models_dir) if models_dir else None)
        return bundle.get("category_vectorizer")
    except Exception:
        return None


def predict_complaint_suggestions(
    description: str | None,
    language: str | None = None,
    models_dir: str | Path | None = None,
) -> dict[str, Any]:
    """
    Run baseline category and priority predictions safely.
    Never raises exceptions back to Flask routes or overwrites citizen/admin decisions.
    """
    clean_text = (description or "").strip()
    if len(clean_text) < 15:
        return {
            "available": False,
            "predicted_category": None,
            "predicted_priority": None,
            "category_confidence": None,
            "priority_confidence": None,
            "error": "Description is too short for automated suggestion.",
        }

    try:
        result = predict_complaint_baseline(
            description=clean_text,
            language=language if language in ("en", "hi", "mr") else None,
            models_dir=models_dir,
        )
        return {
            "available": True,
            "predicted_category": result["predicted_category"],
            "predicted_priority": result["predicted_priority"],
            "category_confidence": result["category_confidence"],
            "priority_confidence": result["priority_confidence"],
            "language": result["language"],
            "model_type": result["model_type"],
            "trained_on_synthetic_data": True,
            "error": None,
        }
    except (FileNotFoundError, OSError, ValueError, RuntimeError) as exc:
        return {
            "available": False,
            "predicted_category": None,
            "predicted_priority": None,
            "category_confidence": None,
            "priority_confidence": None,
            "error": str(exc),
        }
    except Exception:
        return {
            "available": False,
            "predicted_category": None,
            "predicted_priority": None,
            "category_confidence": None,
            "priority_confidence": None,
            "error": "Automated ML suggestion is temporarily unavailable.",
        }
