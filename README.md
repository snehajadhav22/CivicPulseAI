# CivicPulse – Multilingual Civic Complaint Management System

**CivicPulse** is an MSc Computer Science project implementing a multilingual civic complaint intake, tracking, triage, and municipal administration platform built with **Flask**, **MongoDB**, **Bootstrap 5**, **Leaflet**, **Chart.js**, and **scikit-learn**.

Citizens can submit municipal complaints in **English**, **Hindi (हिंदी)**, and **Marathi (मराठी)** across **Mumbai**, **Pune**, and **Nashik**, preview optional baseline Machine Learning suggestions, pin exact map locations, and track transparent resolution history. Municipal administrators receive a multi-city workspace with analytics, hotspot maps, conservative duplicate-complaint detection, and persistent audit logging.

---

## Core Features

### Citizen Portal (`/citizen/*`)
- **Authentication & Security:** Role-based access control (`@citizen_required`), Werkzeug password hashing, HTTPOnly/SameSite session cookies, and global CSRF protection on all state-changing forms.
- **Multilingual Complaint Submission:** Supports English (`en`), Hindi (`hi`), and Marathi (`mr`) across 5 municipal domains (`Garbage and Sanitation`, `Roads and Potholes`, `Water Supply and Leakage`, `Streetlights`, `Drainage`) plus `Other / Unsure`.
- **Advisory Baseline ML Preview:** Optional *"Preview AI Suggestion"* (`POST /citizen/api/ml-suggest`) and post-submission prediction display (`predicted_category`, `predicted_priority`) without overriding the citizen's chosen category (`final_category`) or admin-controlled `final_priority`.
- **Interactive Geolocation:** Leaflet + OpenStreetMap coordinate picker storing GeoJSON `Point` coordinates (`[longitude, latitude]`) with browser GPS capture option.
- **Optional Image Upload:** Validated `.jpg`, `.jpeg`, `.png`, and `.webp` uploads up to 5 MB with extension and header verification.
- **Voice Assistance (Optional):** Browser Web Speech API dictation (`en-IN`, `hi-IN`, `mr-IN`) and Text-to-Speech feedback (`speechSynthesis`), plus ownership-verified Voice Status Lookup (`GET /citizen/api/voice-status`). Voice never auto-submits forms.

### Administrator Portal (`/admin/*`)
- **Single-Admin Multi-City Scope:** Switch dynamically between **All Cities**, **Mumbai**, **Pune**, and **Nashik** (`POST /admin/select-city`), persisted in session and MongoDB user preferences.
- **Complaint Triage & Audit Trail:** Search, filter, paginate, inspect individual complaints, override/confirm category and `final_priority`, assign department/staff, update workflow status (`Submitted` → `Under Review` → `In Progress` → `Resolved` / `Rejected`), and log every administrative change in `admin_activity_logs`.
- **Conservative Duplicate Review (`/admin/duplicates`):** Surfaces potential duplicate pairs detected via same-city filtering, Haversine distance (`≤ 500 m`), submission time window (`≤ 72 hours`), and TF-IDF cosine similarity (`≥ 0.45`). Enforces a strict **human-in-the-loop** policy (Admin can Approve or Reject suggestions; complaints are never auto-merged or deleted).
- **Analytics, Map & CSV Export:** Live Chart.js breakdowns (`/admin/analytics`), interactive Leaflet complaint map (`/admin/map`), audit trail (`/admin/activity-log`), and non-PII CSV export (`POST /admin/export-csv`).

---

## Project Structure

```text
CivicPulse/
├── app/
│   ├── __init__.py                 # Flask app factory, MongoDB & CSRF setup
│   ├── extensions.py               # MongoDB client & helper accessors
│   ├── db/
│   │   └── schema.py               # Collection validators, indexes, city & user helpers
│   ├── routes/
│   │   ├── main.py                 # Public landing route (/)
│   │   ├── auth.py                 # /register, /login, /logout
│   │   ├── citizen.py              # Protected citizen routes & /citizen/api/*
│   │   └── admin.py                # Protected multi-city admin routes
│   ├── services/
│   │   ├── auth_service.py         # User registration & authentication logic
│   │   ├── complaint_service.py    # Complaint validation, ML advisory wiring, image checks
│   │   ├── ml_service.py           # Cached joblib inference wrapper
│   │   ├── duplicate_service.py    # MongoDB candidate lookup & duplicate_suggestions persistence
│   │   └── admin_service.py        # City-scoped queries, analytics, CSV export, audit logs
│   ├── static/                     # Custom CSS, JS (maps, voice, ML preview, charts), uploads
│   ├── templates/                  # Jinja2 templates (base, index, auth, citizen, admin)
│   └── utils/                      # CSRF protection, role decorators, upload validators
├── data/                           # Synthetic 4,050-record multilingual dataset & CSV splits
├── ml_pipeline/
│   ├── preprocessing.py            # Multilingual normalization & rubric priority utilities
│   ├── build_dataset.py            # Synthetic dataset & stem-grouped split generator
│   ├── train_models.py             # TF-IDF + LogisticRegression training & evaluation script
│   ├── baseline_predictor.py       # Offline/runtime joblib model loader & predictor
│   ├── duplicate_detector.py       # Cosine similarity + Haversine + 72h duplicate logic
│   └── saved_models/               # Trained joblib vectorizers, models, evaluation JSON/CSV
├── scripts/
│   ├── test_db_connection.py       # Verify MongoDB connection from .env
│   ├── seed_db.py                  # Initialize indexes, cities, and optional admin account
│   └── preview_frontend.py         # Legacy Phase 2 standalone UI preview server
├── tests/                          # Automated pytest suite (uses isolated civicpulse_test_db)
├── app.py                          # Flask application entrypoint
├── config.py                       # Development / Testing / Production configs
├── requirements.txt                # Python dependencies
├── .env.example                    # Environment variable template (no real secrets)
├── README.md                       # Project documentation
└── DEMO_GUIDE.md                   # Live demonstration walkthrough & sample complaints
```

---

## Setup & Installation (Windows PowerShell)

### 1. Prerequisites
- Python 3.11+ (project virtual environment `.venv` already configured if cloned locally)
- MongoDB (local Community Server at `mongodb://localhost:27017/` or MongoDB Atlas URI)
- Modern browser (Google Chrome or Microsoft Edge recommended for optional Web Speech API features; internet access needed for Bootstrap/Leaflet/Chart.js CDNs and OpenStreetMap tiles)

### 2. Virtual Environment & Dependencies
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 3. Environment Configuration (`.env`)
Copy `.env.example` to `.env` and set your own local values (**never commit `.env` or share real secrets**):
```powershell
Copy-Item .env.example .env
```
Generate a strong `SECRET_KEY` if needed:
```powershell
.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```
Edit `.env` to provide:
- `FLASK_ENV=development`
- `SECRET_KEY=<your-generated-secret-key>`
- `MONGO_URI=<your-mongodb-connection-string>`
- `MONGO_DB_NAME=civicpulse_db`

### 4. Verify Database Connectivity & Initialize Schema
```powershell
.venv\Scripts\python.exe scripts\test_db_connection.py
.venv\Scripts\python.exe scripts\seed_db.py
```
To create an administrator account interactively (if one is not yet created):
```powershell
.venv\Scripts\python.exe scripts\seed_db.py --create-admin
```

### 5. Run the Application
```powershell
.venv\Scripts\python.exe app.py
```
Open **`http://127.0.0.1:5000/`** in your browser.

---

## Machine Learning Pipeline & Model Evaluation

All baseline NLP/ML artifacts live in `ml_pipeline/saved_models/`.

To rebuild the synthetic dataset (`data/*.csv`) and retrain both baseline models (`seed=42`):
```powershell
.venv\Scripts\python.exe ml_pipeline\build_dataset.py
.venv\Scripts\python.exe ml_pipeline\train_models.py
```

### Dataset & Split Design
- **Total Records:** `4,050` synthetic complaints balanced across English (`1,350`), Hindi (`1,350`), and Marathi (`1,350`).
- **Stem-Grouped Leakage-Free Splits:** `StratifiedGroupKFold` grouped by `template_group_id` producing **2,700 Train / 675 Validation / 675 Test** records with zero phrasing-stem overlap across splits.
- **Vectorizer & Classifier:** `FeatureUnion` of multilingual word (`1–2`) and `char_wb` (`3–5`) TF-IDF features fitted **only on the training split**, paired with `scikit-learn` `LogisticRegression` (hyperparameters selected on the validation split only).

### Untouched Test Split Performance (`evaluation_summary.csv`)

| Model | Scope | Support | Accuracy | Macro F1 | Weighted F1 |
|---|---|---:|---:|---:|---:|
| **Category** (`alpha=0.2` / `C=5.0`) | Overall Test | 675 | **60.44%** | 0.6149 | 0.6149 |
| Category | English (`en`) | 225 | 36.44% | 0.3790 | 0.3790 |
| Category | Hindi (`hi`) | 225 | 63.56% | 0.6175 | 0.6175 |
| Category | Marathi (`mr`) | 225 | 81.33% | 0.8156 | 0.8156 |
| **Priority** (`alpha=1.0` / `C=1.0`) | Overall Test | 675 | **76.00%** | 0.7608 | 0.7608 |
| Priority | English (`en`) | 225 | 68.44% | 0.6909 | 0.6909 |
| Priority | Hindi (`hi`) | 225 | 76.44% | 0.7641 | 0.7641 |
| Priority | Marathi (`mr`) | 225 | 83.11% | 0.8265 | 0.8265 |

> **Synthetic Data Disclaimer:** Both models were trained and evaluated exclusively on **synthetic** complaints (`is_synthetic=True`). Reported metrics evaluate generalization across held-out synthetic phrasing stems and **do not establish real-world production accuracy** on unseen citizen complaints. In CivicPulse, ML outputs remain advisory suggestions only.

---

## Automated Testing

Automated tests run against the **isolated** `civicpulse_test_db` database (`TestingConfig`, default `mongodb://localhost:27017/` or `TEST_MONGO_URI`) and never modify `civicpulse_db`.

Ensure local MongoDB is running, then execute:
```powershell
.venv\Scripts\pytest.exe tests\ -v
```

---

## Known Limitations & Future Scope
1. **Synthetic Training Corpus:** Real-world deployment requires annotated municipal complaint records across regional dialects and code-mixed (Hinglish/Marathi-English) phrasing.
2. **Cross-Stem Generalization on English Text:** Held-out English synthetic phrasing templates show lower baseline category accuracy (`36.44%`) than Hindi (`63.56%`) and Marathi (`81.33%`) with linear TF-IDF features; multilingual sentence embeddings or fine-tuned transformers (`sentence-transformers` / `IndicBERT`) are left as future Phase 5 work.
3. **Browser & Network Dependencies:** Frontend styling, Leaflet maps, and Chart.js visualizations load Bootstrap 5.3, Leaflet 1.9.4, and Chart.js from public CDNs; Web Speech dictation/synthesis depends on Chrome or Edge browser support.
4. **Duplicate Detection Window:** Conservative duplicate matching inspects complaints in the **same city** within **500 m** and **72 hours** (`cosine similarity ≥ 0.45`); complaints outside that window or missing coordinates are preserved cleanly without false duplicate alerts.
5. **Legacy Preview Script:** `scripts/preview_frontend.py` exists solely as an archived Phase 2 template-preview utility and does not represent the live authenticated MongoDB application (`app.py`).
