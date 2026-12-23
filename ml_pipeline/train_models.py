"""
CivicPulse Baseline ML Training & Evaluation Pipeline (Phase 4 - Step 3).

Trains two separate TF-IDF (word + char_wb n-grams) + Logistic Regression baseline models:
1. Complaint Category Classifier (5 CORE_CATEGORIES)
2. Complaint Priority Classifier (3 ALLOWED_PRIORITIES: Low, Medium, High)

Strict Leakage Controls:
- Verifies train / validation / test splits have zero complaint_id, template_group_id,
  phrasing-stem, or duplicate-pair overlap prior to fitting.
- Fits TF-IDF vectorizers and Logistic Regression classifiers ONLY on training data.
- Uses ONLY complaint description text as input (zero priority_rule_reason, flags, or label leakage).
- Performs hyperparameter selection (regularization C) strictly on validation data.
- Evaluates the final selected models once on the untouched test split, overall and per language.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.pipeline import FeatureUnion

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml_pipeline.baseline_predictor import (  # noqa: E402
    DEFAULT_MODELS_DIR,
    MULTILINGUAL_TFIDF_TOKEN_PATTERN,
    load_baseline_models,
    prepare_text_for_tfidf,
)
from ml_pipeline.build_dataset import (  # noqa: E402
    validate_complaints_dataframe,
    verify_no_split_leakage,
)
from ml_pipeline.preprocessing import (  # noqa: E402
    ALLOWED_PRIORITIES,
    CORE_CATEGORIES,
    SUPPORTED_LANGUAGES,
)

DEFAULT_DATA_DIR = ROOT_DIR / "data"
RANDOM_SEED = 42
CANDIDATE_ALPHAS = (4.0, 2.0, 1.0, 0.5, 0.2)
PRIORITY_CANDIDATE_CONFIGS = [
    {"alpha": alpha_val, "class_weight": cw}
    for alpha_val in CANDIDATE_ALPHAS
    for cw in (None, "balanced")
]
CATEGORY_CANDIDATE_CONFIGS = [
    {"alpha": alpha_val, "class_weight": None} for alpha_val in CANDIDATE_ALPHAS
]

SYNTHETIC_DATA_DISCLAIMER = (
    "IMPORTANT: These baseline models were trained and evaluated exclusively on the "
    "synthetic multilingual CivicPulse dataset (is_synthetic=True). Metrics reflect "
    "performance on held-out synthetic phrasing stems and DO NOT establish real-world "
    "production accuracy on unseen citizen complaints."
)


def build_multilingual_tfidf_union() -> FeatureUnion:
    """Create a FeatureUnion combining multilingual word (1-2) and char_wb (3-5) TF-IDF."""
    word_vec = TfidfVectorizer(
        analyzer="word",
        token_pattern=MULTILINGUAL_TFIDF_TOKEN_PATTERN,
        ngram_range=(1, 2),
        min_df=2,
        max_features=12000,
        sublinear_tf=True,
        lowercase=True,
    )
    char_vec = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=3,
        max_features=20000,
        sublinear_tf=True,
        lowercase=True,
    )
    return FeatureUnion(
        transformer_list=[
            ("word_tfidf", word_vec),
            ("char_tfidf", char_vec),
        ]
    )


def compute_classification_metrics(
    y_true: list[str] | pd.Series,
    y_pred: list[str] | np.ndarray,
    labels: tuple[str, ...],
) -> dict[str, Any]:
    """Compute accuracy, macro/weighted precision/recall/F1, confusion matrix, and report."""
    acc = float(accuracy_score(y_true, y_pred))
    macro_p = float(precision_score(y_true, y_pred, labels=list(labels), average="macro", zero_division=0))
    macro_r = float(recall_score(y_true, y_pred, labels=list(labels), average="macro", zero_division=0))
    macro_f1 = float(f1_score(y_true, y_pred, labels=list(labels), average="macro", zero_division=0))
    weighted_p = float(precision_score(y_true, y_pred, labels=list(labels), average="weighted", zero_division=0))
    weighted_r = float(recall_score(y_true, y_pred, labels=list(labels), average="weighted", zero_division=0))
    weighted_f1 = float(f1_score(y_true, y_pred, labels=list(labels), average="weighted", zero_division=0))

    cm = confusion_matrix(y_true, y_pred, labels=list(labels)).tolist()
    report_dict = classification_report(
        y_true, y_pred, labels=list(labels), output_dict=True, zero_division=0
    )
    report_text = classification_report(
        y_true, y_pred, labels=list(labels), zero_division=0
    )

    return {
        "support": int(len(y_true)),
        "labels": list(labels),
        "accuracy": round(acc, 6),
        "precision_macro": round(macro_p, 6),
        "recall_macro": round(macro_r, 6),
        "macro_f1": round(macro_f1, 6),
        "precision_weighted": round(weighted_p, 6),
        "recall_weighted": round(weighted_r, 6),
        "weighted_f1": round(weighted_f1, 6),
        "confusion_matrix": cm,
        "classification_report": report_dict,
        "classification_report_text": report_text,
    }


def evaluate_per_language(
    df_split: pd.DataFrame,
    y_true: pd.Series,
    y_pred: np.ndarray,
    labels: tuple[str, ...],
) -> dict[str, dict[str, Any]]:
    """Evaluate classification metrics separately for 'en', 'hi', and 'mr'."""
    per_lang: dict[str, dict[str, Any]] = {}
    for lang in SUPPORTED_LANGUAGES:
        mask = (df_split["language"] == lang).to_numpy()
        per_lang[lang] = compute_classification_metrics(
            y_true[mask], y_pred[mask], labels=labels
        )
    return per_lang


def _select_and_fit_task(
    task_name: str,
    X_train_text: list[str],
    y_train: pd.Series,
    X_val_text: list[str],
    y_val: pd.Series,
    candidate_configs: list[dict[str, Any]],
    labels: tuple[str, ...],
    seed: int = RANDOM_SEED,
) -> dict[str, Any]:
    """
    Fit TF-IDF FeatureUnion ONLY on X_train_text, select best Logistic Regression
    config ONLY using validation Macro F1 (accuracy tie-breaker), and return fitted bundle.
    """
    vectorizer = build_multilingual_tfidf_union()
    X_train_vec = vectorizer.fit_transform(X_train_text)
    X_val_vec = vectorizer.transform(X_val_text)

    trials: list[dict[str, Any]] = []
    best_score: tuple[float, float] = (-1.0, -1.0)
    best_model: LogisticRegression | None = None
    best_config: dict[str, Any] | None = None
    best_val_metrics: dict[str, Any] | None = None

    for cfg in candidate_configs:
        clf = LogisticRegression(
            alpha=cfg["alpha"],
            class_weight=cfg["class_weight"],
            max_iter=1000,
            random_state=seed,
        )
        clf.fit(X_train_vec, y_train)
        val_pred = clf.predict(X_val_vec)
        val_metrics = compute_classification_metrics(y_val, val_pred, labels=labels)

        trials.append(
            {
                "task": task_name,
                "alpha": cfg["alpha"],
                "equivalent_C": round(1.0 / cfg["alpha"], 4),
                "class_weight": cfg["class_weight"] or "none",
                "val_accuracy": val_metrics["accuracy"],
                "val_macro_f1": val_metrics["macro_f1"],
                "val_weighted_f1": val_metrics["weighted_f1"],
            }
        )

        score = (val_metrics["macro_f1"], val_metrics["accuracy"])
        if score > best_score:
            best_score = score
            best_model = clf
            best_config = cfg
            best_val_metrics = val_metrics

    assert best_model is not None and best_config is not None and best_val_metrics is not None
    return {
        "vectorizer": vectorizer,
        "model": best_model,
        "best_config": best_config,
        "validation_trials": trials,
        "best_val_metrics": best_val_metrics,
    }


def _load_and_verify_splits(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load grouped CSV splits and verify integrity + zero stem/group/ID leakage."""
    train_df = pd.read_csv(data_dir / "complaints_train.csv")
    val_df = pd.read_csv(data_dir / "complaints_val.csv")
    test_df = pd.read_csv(data_dir / "complaints_test.csv")

    dup_train = pd.read_csv(data_dir / "duplicate_pairs_train.csv")
    dup_val = pd.read_csv(data_dir / "duplicate_pairs_val.csv")
    dup_test = pd.read_csv(data_dir / "duplicate_pairs_test.csv")

    for df_part in (train_df, val_df, test_df):
        validate_complaints_dataframe(df_part)

    verify_no_split_leakage(train_df, val_df, test_df, dup_train, dup_val, dup_test)
    return train_df, val_df, test_df


def _build_readme_content(report: dict[str, Any]) -> str:
    """Create a concise reproducible README for ml_pipeline/saved_models/."""
    cat_test = report["models"]["category"]["test_overall"]
    pri_test = report["models"]["priority"]["test_overall"]
    cat_cfg = report["models"]["category"]["selected_hyperparameters"]
    pri_cfg = report["models"]["priority"]["selected_hyperparameters"]
    splits = report["dataset_splits"]

    lines = [
        "# CivicPulse Baseline ML Models (Phase 4 – Step 3)",
        "",
        f"> **{SYNTHETIC_DATA_DISCLAIMER}**",
        "",
        "## Artifacts in This Directory",
        "- `category_vectorizer.joblib`: Fitted TF-IDF `FeatureUnion` (`word` 1–2 n-grams + `char_wb` 3–5 n-grams) for complaint categories.",
        "- `category_model.joblib`: Trained `LogisticRegression` classifier for the 5 complaint categories.",
        "- `priority_vectorizer.joblib`: Fitted TF-IDF `FeatureUnion` (`word` 1–2 n-grams + `char_wb` 3–5 n-grams) for complaint priority.",
        "- `priority_model.joblib`: Trained `LogisticRegression` classifier for `Low`, `Medium`, and `High` priority.",
        "- `evaluation_report.json`: Complete JSON evaluation report (validation selection trials, test confusion matrices, classification reports, per-language metrics).",
        "- `evaluation_summary.csv`: Flat CSV metrics table for overall and per-language test results.",
        "",
        "## Dataset & Leakage Prevention",
        f"- Train / Validation / Test split sizes: **{splits['train']} / {splits['val']} / {splits['test']}** (total **{splits['total']}** synthetic records).",
        "- Splits are grouped by `template_group_id` via `StratifiedGroupKFold` so zero phrasing stems leak across splits.",
        "- Vectorizers and models are fitted **only on the training split** using **complaint description text only**.",
        "- Hyperparameters (`alpha`, `class_weight`) were chosen **only on the validation split** (`macro_f1`).",
        f"- Fixed random seed: `{report['random_seed']}`.",
        "",
        "## Untouched Test Set Summary",
        f"- **Category Model** (`LogisticRegression`, `alpha={cat_cfg['alpha']}`): Accuracy = `{cat_test['accuracy']:.4f}`, Macro F1 = `{cat_test['macro_f1']:.4f}`, Weighted F1 = `{cat_test['weighted_f1']:.4f}`",
        f"- **Priority Model** (`LogisticRegression`, `alpha={pri_cfg['alpha']}`, `class_weight={pri_cfg['class_weight']}`): Accuracy = `{pri_test['accuracy']:.4f}`, Macro F1 = `{pri_test['macro_f1']:.4f}`, Weighted F1 = `{pri_test['weighted_f1']:.4f}`",
        "",
        "## How to Reproduce Training & Evaluation",
        "Run from the CivicPulse project root:",
        "```powershell",
        ".venv\\Scripts\\python.exe ml_pipeline\\build_dataset.py",
        ".venv\\Scripts\\python.exe ml_pipeline\\train_models.py",
        "```",
        "",
        "Run automated Phase 4 tests:",
        "```powershell",
        ".venv\\Scripts\\pytest.exe tests\\test_phase4_preprocessing_and_dataset.py tests\\test_phase4_baseline_models.py -v",
        "```",
        "",
    ]
    return "\n".join(lines)


def train_and_evaluate_baselines(
    data_dir: Path | None = None,
    models_dir: Path | None = None,
    seed: int = RANDOM_SEED,
) -> dict[str, Any]:
    """
    Train both category and priority baseline models cleanly, evaluate on untouched test data,
    save joblib artifacts + JSON/CSV reports + README, and return the report dict.
    """
    src_data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    out_models_dir = Path(models_dir) if models_dir else DEFAULT_MODELS_DIR
    out_models_dir.mkdir(parents=True, exist_ok=True)

    train_df, val_df, test_df = _load_and_verify_splits(src_data_dir)

    # Preprocess descriptions cleanly (using text only — zero label/rubric feature leakage)
    X_train_text = [
        prepare_text_for_tfidf(desc, lang)
        for desc, lang in zip(train_df["description"], train_df["language"])
    ]
    X_val_text = [
        prepare_text_for_tfidf(desc, lang)
        for desc, lang in zip(val_df["description"], val_df["language"])
    ]
    X_test_text = [
        prepare_text_for_tfidf(desc, lang)
        for desc, lang in zip(test_df["description"], test_df["language"])
    ]

    # 1. Category Classifier
    cat_fit = _select_and_fit_task(
        task_name="category",
        X_train_text=X_train_text,
        y_train=train_df["category"],
        X_val_text=X_val_text,
        y_val=val_df["category"],
        candidate_configs=CATEGORY_CANDIDATE_CONFIGS,
        labels=CORE_CATEGORIES,
        seed=seed,
    )
    X_test_cat = cat_fit["vectorizer"].transform(X_test_text)
    cat_test_pred = cat_fit["model"].predict(X_test_cat)
    cat_test_overall = compute_classification_metrics(
        test_df["category"], cat_test_pred, labels=CORE_CATEGORIES
    )
    cat_test_per_lang = evaluate_per_language(
        test_df, test_df["category"], cat_test_pred, labels=CORE_CATEGORIES
    )

    # 2. Priority Classifier (uses description text only, keeping rubric flags separate)
    pri_fit = _select_and_fit_task(
        task_name="priority",
        X_train_text=X_train_text,
        y_train=train_df["priority"],
        X_val_text=X_val_text,
        y_val=val_df["priority"],
        candidate_configs=PRIORITY_CANDIDATE_CONFIGS,
        labels=ALLOWED_PRIORITIES,
        seed=seed,
    )
    X_test_pri = pri_fit["vectorizer"].transform(X_test_text)
    pri_test_pred = pri_fit["model"].predict(X_test_pri)
    pri_test_overall = compute_classification_metrics(
        test_df["priority"], pri_test_pred, labels=ALLOWED_PRIORITIES
    )
    pri_test_per_lang = evaluate_per_language(
        test_df, test_df["priority"], pri_test_pred, labels=ALLOWED_PRIORITIES
    )

    # Save fitted vectorizers and models
    joblib.dump(cat_fit["vectorizer"], out_models_dir / "category_vectorizer.joblib")
    joblib.dump(cat_fit["model"], out_models_dir / "category_model.joblib")
    joblib.dump(pri_fit["vectorizer"], out_models_dir / "priority_vectorizer.joblib")
    joblib.dump(pri_fit["model"], out_models_dir / "priority_model.joblib")
    load_baseline_models.cache_clear()

    report: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "random_seed": seed,
        "synthetic_disclaimer": SYNTHETIC_DATA_DISCLAIMER,
        "leakage_checks": {
            "split_integrity_verified": True,
            "vectorizers_fitted_on_train_only": True,
            "hyperparameters_selected_on_val_only": True,
            "priority_features_text_only_no_rubric_leakage": True,
        },
        "dataset_splits": {
            "train": int(len(train_df)),
            "val": int(len(val_df)),
            "test": int(len(test_df)),
            "total": int(len(train_df) + len(val_df) + len(test_df)),
            "train_by_language": {k: int(v) for k, v in train_df["language"].value_counts().to_dict().items()},
            "test_by_language": {k: int(v) for k, v in test_df["language"].value_counts().to_dict().items()},
        },
        "feature_pipeline": {
            "word_tfidf": {"ngram_range": [1, 2], "min_df": 2, "max_features": 12000, "sublinear_tf": True},
            "char_tfidf": {"analyzer": "char_wb", "ngram_range": [3, 5], "min_df": 3, "max_features": 20000, "sublinear_tf": True},
            "vocabulary_sizes": {
                "category_total_features": int(len(cat_fit["vectorizer"].get_feature_names_out())),
                "priority_total_features": int(len(pri_fit["vectorizer"].get_feature_names_out())),
            },
        },
        "models": {
            "category": {
                "algorithm": "LogisticRegression",
                "selected_hyperparameters": cat_fit["best_config"],
                "validation_trials": cat_fit["validation_trials"],
                "validation_best_metrics": cat_fit["best_val_metrics"],
                "test_overall": cat_test_overall,
                "test_per_language": cat_test_per_lang,
            },
            "priority": {
                "algorithm": "LogisticRegression",
                "selected_hyperparameters": pri_fit["best_config"],
                "validation_trials": pri_fit["validation_trials"],
                "validation_best_metrics": pri_fit["best_val_metrics"],
                "test_overall": pri_test_overall,
                "test_per_language": pri_test_per_lang,
            },
        },
    }

    with (out_models_dir / "evaluation_report.json").open("w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)

    summary_rows: list[dict[str, Any]] = []
    for task_key, task_data in (("category", report["models"]["category"]), ("priority", report["models"]["priority"])):
        ov = task_data["test_overall"]
        summary_rows.append(
            {
                "task": task_key,
                "scope": "overall_test",
                "support": ov["support"],
                "accuracy": ov["accuracy"],
                "precision_macro": ov["precision_macro"],
                "recall_macro": ov["recall_macro"],
                "macro_f1": ov["macro_f1"],
                "weighted_f1": ov["weighted_f1"],
            }
        )
        for lang in SUPPORTED_LANGUAGES:
            lm = task_data["test_per_language"][lang]
            summary_rows.append(
                {
                    "task": task_key,
                    "scope": f"lang_{lang}",
                    "support": lm["support"],
                    "accuracy": lm["accuracy"],
                    "precision_macro": lm["precision_macro"],
                    "recall_macro": lm["recall_macro"],
                    "macro_f1": lm["macro_f1"],
                    "weighted_f1": lm["weighted_f1"],
                }
            )
    pd.DataFrame(summary_rows).to_csv(out_models_dir / "evaluation_summary.csv", index=False)

    with (out_models_dir / "README.md").open("w", encoding="utf-8") as fh:
        fh.write(_build_readme_content(report))

    return report


if __name__ == "__main__":
    eval_report = train_and_evaluate_baselines()
    print("[OK] Phase 4 Step 3 Baseline Models trained and evaluated on untouched test split.")
    print(f"Disclaimer: {eval_report['synthetic_disclaimer']}")
    for task_name in ("category", "priority"):
        task_info = eval_report["models"][task_name]
        ov = task_info["test_overall"]
        print(f"\n=== {task_name.upper()} MODEL (Test Set, n={ov['support']}) ===")
        print("Selected config:", task_info["selected_hyperparameters"])
        print(
            f"Accuracy={ov['accuracy']:.4f} | Macro-P={ov['precision_macro']:.4f} | "
            f"Macro-R={ov['recall_macro']:.4f} | Macro-F1={ov['macro_f1']:.4f} | "
            f"Weighted-F1={ov['weighted_f1']:.4f}"
        )
        for lang, lm in task_info["test_per_language"].items():
            print(
                f"  [{lang}] n={lm['support']} Acc={lm['accuracy']:.4f} "
                f"Macro-P={lm['precision_macro']:.4f} Macro-R={lm['recall_macro']:.4f} "
                f"Macro-F1={lm['macro_f1']:.4f} Weighted-F1={lm['weighted_f1']:.4f}"
            )
        print("Confusion Matrix Labels:", ov["labels"])
        print("Confusion Matrix:", ov["confusion_matrix"])
        print(ov["classification_report_text"])
