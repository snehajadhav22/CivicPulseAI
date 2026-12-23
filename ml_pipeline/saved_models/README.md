# CivicPulse Baseline ML Models (Phase 4 – Step 3)

> **IMPORTANT: These baseline models were trained and evaluated exclusively on the synthetic multilingual CivicPulse dataset (is_synthetic=True). Metrics reflect performance on held-out synthetic phrasing stems and DO NOT establish real-world production accuracy on unseen citizen complaints.**

## Artifacts in This Directory
- `category_vectorizer.joblib`: Fitted TF-IDF `FeatureUnion` (`word` 1–2 n-grams + `char_wb` 3–5 n-grams) for complaint categories.
- `category_model.joblib`: Trained `LogisticRegression` classifier for the 5 complaint categories.
- `priority_vectorizer.joblib`: Fitted TF-IDF `FeatureUnion` (`word` 1–2 n-grams + `char_wb` 3–5 n-grams) for complaint priority.
- `priority_model.joblib`: Trained `LogisticRegression` classifier for `Low`, `Medium`, and `High` priority.
- `evaluation_report.json`: Complete JSON evaluation report (validation selection trials, test confusion matrices, classification reports, per-language metrics).
- `evaluation_summary.csv`: Flat CSV metrics table for overall and per-language test results.

## Dataset & Leakage Prevention
- Train / Validation / Test split sizes: **2700 / 675 / 675** (total **4050** synthetic records).
- Splits are grouped by `template_group_id` via `StratifiedGroupKFold` so zero phrasing stems leak across splits.
- Vectorizers and models are fitted **only on the training split** using **complaint description text only**.
- Hyperparameters (`alpha`, `class_weight`) were chosen **only on the validation split** (`macro_f1`).
- Fixed random seed: `42`.

## Untouched Test Set Summary
- **Category Model** (`LogisticRegression`, `alpha=0.2`): Accuracy = `0.6044`, Macro F1 = `0.6149`, Weighted F1 = `0.6149`
- **Priority Model** (`LogisticRegression`, `alpha=1.0`, `class_weight=None`): Accuracy = `0.7600`, Macro F1 = `0.7608`, Weighted F1 = `0.7608`

## How to Reproduce Training & Evaluation
Run from the CivicPulse project root:
```powershell
.venv\Scripts\python.exe ml_pipeline\build_dataset.py
.venv\Scripts\python.exe ml_pipeline\train_models.py
```

Run automated Phase 4 tests:
```powershell
.venv\Scripts\pytest.exe tests\test_phase4_preprocessing_and_dataset.py tests\test_phase4_baseline_models.py -v
```
