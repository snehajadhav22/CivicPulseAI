"""
Baseline ML Model Loader & Predictor for CivicPulse (Phase 4 - Step 3).

Loads trained TF-IDF (word + char_wb) feature unions and Logistic Regression models
from ml_pipeline/saved_models/ without touching Flask routes or MongoDB.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib

from ml_pipeline.preprocessing import (
    ALLOWED_PRIORITIES,
    CORE_CATEGORIES,
    preprocess_complaint,
)

DEFAULT_MODELS_DIR = Path(__file__).resolve().parent / "saved_models"

# Matches complete English words or full Devanagari words (with matras, virama, anusvara)
MULTILINGUAL_TFIDF_TOKEN_PATTERN = (
    r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*|[\u0900-\u0963\u0966-\u097F]+"
)


def prepare_text_for_tfidf(text: str, language: str | None = None) -> str:
    """
    Normalize complaint text using the Step 1 multilingual preprocessing pipeline
    while keeping full Devanagari characters/matras and stripping PII & stopwords.
    """
    processed = preprocess_complaint(text, language=language, remove_stopwords=True)
    return processed["normalized_text"]


@lru_cache(maxsize=4)
def load_baseline_models(models_dir: str | Path | None = None) -> dict[str, Any]:
    """Load saved TF-IDF vectorizers and Logistic Regression classifiers from disk."""
    target_dir = Path(models_dir) if models_dir else DEFAULT_MODELS_DIR
    required_files = {
        "category_vectorizer": target_dir / "category_vectorizer.joblib",
        "category_model": target_dir / "category_model.joblib",
        "priority_vectorizer": target_dir / "priority_vectorizer.joblib",
        "priority_model": target_dir / "priority_model.joblib",
    }
    missing = [str(path) for path in required_files.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing trained baseline model artifacts: {', '.join(missing)}"
        )

    return {name: joblib.load(path) for name, path in required_files.items()}


def _predict_single(vectorizer: Any, classifier: Any, model_text: str) -> tuple[str, float, dict[str, float]]:
    """Transform preprocessed text and return predicted class, top confidence, and class map."""
    features = vectorizer.transform([model_text])
    probs = classifier.predict_proba(features)[0]
    classes = [str(c) for c in classifier.classes_]
    best_idx = int(probs.argmax())
    prob_map = {cls_name: round(float(prob), 6) for cls_name, prob in zip(classes, probs)}
    return classes[best_idx], round(float(probs[best_idx]), 6), prob_map


def predict_complaint_baseline(
    description: str,
    language: str | None = None,
    models_dir: str | Path | None = None,
) -> dict[str, Any]:
    """
    Predict complaint category and priority from raw complaint text only.
    Returns valid category (CORE_CATEGORIES) and priority (ALLOWED_PRIORITIES) labels.
    """
    processed = preprocess_complaint(description, language=language, remove_stopwords=True)
    if not processed["is_valid"] or not processed["normalized_text"]:
        raise ValueError(
            "Complaint description is too short or empty after preprocessing for baseline prediction."
        )

    bundle = load_baseline_models(str(models_dir) if models_dir else None)
    model_text = processed["normalized_text"]

    pred_cat, cat_conf, cat_probs = _predict_single(
        bundle["category_vectorizer"], bundle["category_model"], model_text
    )
    pred_pri, pri_conf, pri_probs = _predict_single(
        bundle["priority_vectorizer"], bundle["priority_model"], model_text
    )

    if pred_cat not in CORE_CATEGORIES:
        raise ValueError(f"Predicted category is outside CORE_CATEGORIES: {pred_cat!r}")
    if pred_pri not in ALLOWED_PRIORITIES:
        raise ValueError(f"Predicted priority is outside ALLOWED_PRIORITIES: {pred_pri!r}")

    return {
        "predicted_category": pred_cat,
        "category_confidence": cat_conf,
        "category_probabilities": cat_probs,
        "predicted_priority": pred_pri,
        "priority_confidence": pri_conf,
        "priority_probabilities": pri_probs,
        "language": processed["language"],
        "model_type": "tfidf_word_char_logreg_baseline",
        "trained_on_synthetic_data": True,
    }
