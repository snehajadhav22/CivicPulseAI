"""
Phase 4 - Step 3 automated tests:
Baseline ML model training, loading, valid category/priority prediction,
train-only fitting (no test/val vocabulary or rubric leakage), validation-based
model selection, reproducibility, and evaluation report completeness.
"""

import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from ml_pipeline.baseline_predictor import (
    DEFAULT_MODELS_DIR,
    load_baseline_models,
    predict_complaint_baseline,
)
from ml_pipeline.preprocessing import (
    ALLOWED_PRIORITIES,
    CORE_CATEGORIES,
    SUPPORTED_LANGUAGES,
)
from ml_pipeline.train_models import train_and_evaluate_baselines

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_saved_model_artifacts_and_reports_exist():
    expected_files = [
        "category_vectorizer.joblib",
        "category_model.joblib",
        "priority_vectorizer.joblib",
        "priority_model.joblib",
        "evaluation_report.json",
        "evaluation_summary.csv",
        "README.md",
    ]
    for filename in expected_files:
        path = DEFAULT_MODELS_DIR / filename
        assert path.is_file(), f"Expected saved model artifact missing: {path}"
        assert path.stat().st_size > 0


def test_model_loading_and_multilingual_predictions_are_valid():
    bundle = load_baseline_models()
    assert set(bundle.keys()) == {
        "category_vectorizer",
        "category_model",
        "priority_vectorizer",
        "priority_model",
    }

    samples = [
        ("en", "Open uncovered manhole overflowing sewage on busy street causing accidents near Dadar"),
        ("hi", "मुख्य पेयजल पाइपलाइन फटने से सड़क पर भारी पानी भर गया है और आपूर्ति बंद है।"),
        ("mr", "मुख्य चौकातील सर्व पथदिवे बंद असल्याने रात्रीच्या वेळी अपघाताचा गंभीर धोका आहे."),
    ]
    for lang, text in samples:
        pred = predict_complaint_baseline(text, language=lang)
        assert pred["predicted_category"] in CORE_CATEGORIES
        assert pred["predicted_priority"] in ALLOWED_PRIORITIES
        assert 0.0 <= pred["category_confidence"] <= 1.0
        assert 0.0 <= pred["priority_confidence"] <= 1.0
        assert set(pred["category_probabilities"].keys()) == set(CORE_CATEGORIES)
        assert set(pred["priority_probabilities"].keys()) == set(ALLOWED_PRIORITIES)
        assert abs(sum(pred["category_probabilities"].values()) - 1.0) < 1e-4
        assert abs(sum(pred["priority_probabilities"].values()) - 1.0) < 1e-4
        assert pred["trained_on_synthetic_data"] is True

    for bad_text in ("", "   ", "short", "!!!"):
        with pytest.raises(ValueError):
            predict_complaint_baseline(bad_text)


def test_evaluation_report_has_overall_and_per_language_metrics():
    report_path = DEFAULT_MODELS_DIR / "evaluation_report.json"
    with report_path.open("r", encoding="utf-8") as fh:
        report = json.load(fh)

    assert "synthetic" in report["synthetic_disclaimer"].lower()
    assert report["dataset_splits"] == {
        "train": 2700,
        "val": 675,
        "test": 675,
        "total": 4050,
        "train_by_language": {"en": 900, "hi": 900, "mr": 900},
        "test_by_language": {"en": 225, "hi": 225, "mr": 225},
    }
    assert all(report["leakage_checks"].values())

    for task in ("category", "priority"):
        task_rep = report["models"][task]
        assert task_rep["algorithm"] == "LogisticRegression"
        assert len(task_rep["validation_trials"]) >= 5
        ov = task_rep["test_overall"]
        for metric_key in (
            "accuracy",
            "precision_macro",
            "recall_macro",
            "macro_f1",
            "weighted_f1",
            "confusion_matrix",
            "classification_report",
        ):
            assert metric_key in ov
        for lang in SUPPORTED_LANGUAGES:
            assert lang in task_rep["test_per_language"]
            assert task_rep["test_per_language"][lang]["support"] == 225


def test_no_test_leakage_no_rubric_leakage_and_reproducible_training(tmp_path):
    # Copy split CSVs to temp data dir and inject unique canary tokens ONLY into val/test
    temp_data = tmp_path / "data"
    temp_data.mkdir()
    for csv_name in (
        "complaints_train.csv",
        "complaints_val.csv",
        "complaints_test.csv",
        "duplicate_pairs_train.csv",
        "duplicate_pairs_val.csv",
        "duplicate_pairs_test.csv",
    ):
        shutil.copy2(DATA_DIR / csv_name, temp_data / csv_name)

    val_df = pd.read_csv(temp_data / "complaints_val.csv")
    test_df = pd.read_csv(temp_data / "complaints_test.csv")
    val_df.loc[0, "description"] = val_df.loc[0, "description"] + " valonlycanarytokenxyz"
    test_df.loc[0, "description"] = test_df.loc[0, "description"] + " testonlycanarytokenxyz"
    # Corrupt priority_rule_reason in test to confirm priority model ignores rubric metadata
    test_df["priority_rule_reason"] = "CORRUPTED_LEAKAGE_SENTINEL"
    val_df.to_csv(temp_data / "complaints_val.csv", index=False, encoding="utf-8-sig")
    test_df.to_csv(temp_data / "complaints_test.csv", index=False, encoding="utf-8-sig")

    run1_dir = tmp_path / "models_run1"
    run2_dir = tmp_path / "models_run2"

    rep1 = train_and_evaluate_baselines(data_dir=temp_data, models_dir=run1_dir, seed=42)
    rep2 = train_and_evaluate_baselines(data_dir=temp_data, models_dir=run2_dir, seed=42)

    # Vectorizers fitted strictly on training data must never contain val/test canary tokens
    load_baseline_models.cache_clear()
    bundle1 = load_baseline_models(run1_dir)
    for vec_key in ("category_vectorizer", "priority_vectorizer"):
        vocab = set(bundle1[vec_key].get_feature_names_out())
        assert not any("valonlycanarytokenxyz" in feat for feat in vocab)
        assert not any("testonlycanarytokenxyz" in feat for feat in vocab)

    # Model selection matches highest validation (macro_f1, accuracy)
    for task in ("category", "priority"):
        trials = rep1["models"][task]["validation_trials"]
        best_trial = max(trials, key=lambda t: (t["val_macro_f1"], t["val_accuracy"]))
        assert rep1["models"][task]["selected_hyperparameters"]["alpha"] == best_trial["alpha"]

        # Reproducibility across repeated runs with same seed
        assert rep1["models"][task]["test_overall"] == rep2["models"][task]["test_overall"]
        assert rep1["models"][task]["test_per_language"] == rep2["models"][task]["test_per_language"]

    # Predictions with corrupted rubric metadata match clean baseline test predictions
    with (DEFAULT_MODELS_DIR / "evaluation_report.json").open("r", encoding="utf-8") as fh:
        clean_report = json.load(fh)
    assert rep1["models"]["priority"]["test_overall"]["confusion_matrix"] == (
        clean_report["models"]["priority"]["test_overall"]["confusion_matrix"]
    )
    load_baseline_models.cache_clear()
