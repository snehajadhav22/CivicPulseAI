# CivicPulse – MSc Live Demonstration Guide

This guide provides a structured, reproducible sequence to demonstrate **CivicPulse** end-to-end without exposing any real user data, passwords, or environment secrets.

---

## 1. Pre-Demo Preparation Checklist

1. Confirm MongoDB / Atlas connectivity:
   ```powershell
   .venv\Scripts\python.exe scripts\test_db_connection.py
   ```
2. Verify cities (`Mumbai`, `Pune`, `Nashik`) and your local admin account exist in `civicpulse_db` (keep your admin email and password in your private speaker notes—never store real credentials in slides or demo handouts).
3. Start the Flask application:
   ```powershell
   .venv\Scripts\python.exe app.py
   ```
4. Open **Google Chrome** or **Microsoft Edge** at **`http://127.0.0.1:5000/`**.
5. Optional: Have an **Incognito / Private window** ready so you can keep **Citizen** logged in on Window 1 and **Administrator** logged in on Window 2 without signing out back and forth.

> **Map Tip for Live Entry:** On `/citizen/submit`, **always select the City first** before pinning on the map or entering coordinates—changing the City dropdown clears the coordinates automatically so pins remain consistent with the selected city.

---

## 2. Step-by-Step Demonstration Sequence

### Stage 1: Landing Page & Security / RBAC Check (~1 minute)
1. Show the landing page (`http://127.0.0.1:5000/`) highlighting:
   - Multilingual support (**English**, **हिंदी**, **मराठी**)
   - 5 civic categories & 4-stage lifecycle (`Submitted → Under Review → In Progress → Resolved`)
   - Navbar **Voice & Accessibility Help** modal (`en` / `hi` / `mr` guides)
2. Attempt to visit **`/citizen/dashboard`** or **`/admin/dashboard`** before signing in.
   - **Expected Result:** Redirects to **`/login`** with a protective flash message (demonstrating authentication & RBAC enforcement).

---

### Stage 2: Citizen Registration & Login (~1.5 minutes)
1. Click **Register & Report Issue** (`/register`).
2. Register a fresh demonstration citizen account (using disposable demo values entered live):
   - **Full Name:** `Demo Citizen Pune`
   - **Email:** `<choose a temporary test email, e.g., demo.citizen1@example.com>`
   - **City:** `Pune`
   - **Password:** `<enter a strong 8+ character demo password with letters and digits>`
3. **Expected Result:**
   - Client & server validation run, password is hashed securely with Werkzeug (`password_hash` stored, never plaintext), role is forced to `citizen`, and you are redirected to `/login`.
4. Sign in at **`/login`** using that newly registered citizen account.
   - **Expected Result:** Redirects to **`/citizen/dashboard`** showing `0` initial complaints for the fresh account.

---

### Stage 3: Multilingual Submissions + Live ML Preview (~4 minutes)

Submit the following prepared complaints from **`/citizen/submit`** (`Submit Complaint`):

#### Sample 1 — English (`Garbage and Sanitation`, Pune — *Duplicate Seed*)
- **Language:** `English`
- **Category:** `Garbage and Sanitation`
- **City:** `Pune` *(select first)*
- **Locality:** `Shivajinagar Bus Stand`
- **Description:**
  > `Overflowing municipal garbage bins near Shivajinagar bus stop have not been cleared for four days and foul smell is spreading across the main footpath.`
- **Action before submitting:** Click **Preview AI Suggestion (Optional)**.
  - **Expected ML Preview Result:** Advisory alert displays predicted category (`Garbage and Sanitation` or model suggestion), predicted priority, confidence percentages, and a note that predictions are trained on synthetic data and do not override your selected category.
- **Location:** Pin in Pune or enter `Latitude: 18.5308`, `Longitude: 73.8475`.
- **Optional Photo:** Upload a small `.jpg`/`.png` civic sample image (optional).
- **Submit Expected Result:** Redirects to `/citizen/complaints/<id>` with a newly generated code `CP-2026-XXXXX`, status `Submitted`, citizen `final_category = Garbage and Sanitation`, stored `predicted_category` & `predicted_priority`, and Leaflet detail pin.

#### Sample 2 — Hindi (`Water Supply and Leakage`, Mumbai)
- **Language:** `हिंदी (Hindi)`
- **Category:** `Water Supply and Leakage`
- **City:** `Mumbai` *(select first)*
- **Locality:** `Dadar West`
- **Description:**
  > `दादर पश्चिम में मुख्य पानी की पाइपलाइन सुबह से फटी हुई है और सड़क पर लगातार साफ पानी बह रहा है।`
- **Action:** Optionally demonstrate Web Speech dictation (`Start Speaking` with `hi-IN`) or click **Preview AI Suggestion**.
- **Location:** `Latitude: 19.0178`, `Longitude: 72.8478`.
- **Expected Result:** Saved cleanly in UTF-8 Devanagari script with `language: hi`, status `Submitted`, and ML advisory metadata persisted alongside citizen category.

#### Sample 3 — Marathi (`Drainage`, Nashik)
- **Language:** `मराठी (Marathi)`
- **Category:** `Drainage`
- **City:** `Nashik` *(select first)*
- **Locality:** `Panchavati`
- **Description:**
  > `पंचवटी परिसरातील मुख्य गटाराचे झाकण तुटलेले असून सांडपाणी रस्त्यावर वाहत आहे आणि नागरिकांना चालणे कठीण झाले आहे.`
- **Location:** `Latitude: 20.0085`, `Longitude: 73.7920`.
- **Expected Result:** Saved in UTF-8 Marathi script with `language: mr`, status `Submitted`.

#### Sample 4 — English (`Garbage and Sanitation`, Pune — *Triggers Duplicate Suggestion*)
Submit one more complaint right after Sample 1 (so it is within **72 hours**, **same city = Pune**, within **500 m**, and **TF-IDF cosine similarity ≥ 0.45**):
- **Language:** `English`
- **Category:** `Garbage and Sanitation`
- **City:** `Pune` *(select first)*
- **Locality:** `Shivajinagar Metro Gate`
- **Description:**
  > `Overflowing garbage bins near Shivajinagar bus stop have not been collected for four days and bad foul smell is spreading on the road.`
- **Location:** `Latitude: 18.5313`, `Longitude: 73.8480` *(~76 meters from Sample 1)*.
- **Expected Result:**
  - Complaint saves normally as a separate complaint (never blocked or auto-merged).
  - Backend duplicate service (`detect_and_store_duplicate_suggestions`) immediately inserts a `Pending Review` record into `duplicate_suggestions` linking Sample 4 and Sample 1.

---

### Stage 4: Citizen Dashboard, Ownership & Voice Status Check (~1.5 minutes)
1. Open **`/citizen/dashboard`**.
   - **Expected Result:** KPI summary cards reflect the 4 newly submitted complaints; table displays codes, languages, categories, status badges, and links.
2. Test **Voice Complaint Status Check** by speaking or typing one of your new complaint codes (`CP-2026-XXXXX`) and clicking Check Status.
   - **Expected Result:** Returns live status, city, category, and localized summary without exposing any other citizen's complaints (cross-user access is strictly blocked with `404`).

---

### Stage 5: Admin Portal — Multi-City Workspace & Triage (~2.5 minutes)
*(In Window 2 / Incognito browser)*
1. Go to **`/login`** and sign in with your configured municipal **Administrator** credentials.
2. On **`/admin/dashboard`**, demonstrate the **Workspace City Switcher** in the admin header bar:
   - Switch from **All Cities** → **Pune** → observe KPIs and tables dynamically narrow to Pune complaints only.
   - Switch back to **All Cities** (or stay in **Pune** for duplicate review).
3. Open **`/admin/complaints`** and click into **Sample 1** (`/admin/complaints/<id>`):
   - Point out **Citizen Category (`final_category`)** vs **ML Predicted Category (`predicted_category`)** and **ML Suggested Priority (`predicted_priority`)** vs **Admin Priority (`final_priority`)**.
   - Set **Department** to `Solid Waste & Sanitation`, **Assigned Staff** to `Sanitation Officer`, **Final Approved Priority** to `High`, **Complaint Status** to `In Progress`, enter **Staff Remarks / Action Note**, and click **Update Complaint**.
   - **Expected Result:** Status history appends the change, and citizen's view in Window 1 immediately reflects `In Progress` after refresh.

---

### Stage 6: Duplicate Review, Map, Analytics & Audit Log (~2.5 minutes)
1. Open **`/admin/duplicates`**:
   - **Expected Result:** Shows the pending duplicate suggestion pairing **Sample 4** and **Sample 1** with **Same Area (~76 m)** badge, **Text Similarity %**, **Time Gap (0h)**, and both descriptions side by side.
   - Click **Confirm Duplicate** (or **Keep Separate / Not Duplicate**).
   - **Expected Result:** Suggestion status updates cleanly (`Confirmed Duplicate` or `Not Duplicate`), an audit record is added, and **neither complaint is deleted** (`duplicate_of` is linked only when confirmed duplicate).
2. Open **`/admin/map`**:
   - **Expected Result:** Interactive Leaflet pins appear in Pune, Mumbai, and Nashik with popup summaries and filters.
3. Open **`/admin/analytics`**:
   - **Expected Result:** Chart.js graphs update from live MongoDB aggregations (category breakdown, city distribution, priority, status).
   - Click **Export CSV Report** to download a sanitized non-PII CSV file (verified zero email/password fields).
4. Open **`/admin/activity-log`**:
   - **Expected Result:** Audit table records your triage update and duplicate review decision with timestamp and actor role.

---

## 3. Anticipated Viva / Examiner Q&A Summary

- **Why keep `predicted_category` and `final_category` separate?**
  To preserve citizen autonomy and auditability. Baseline ML models are trained on synthetic data (`~60.4%` overall category accuracy on held-out stems), so predictions act strictly as decision support rather than silently mutating citizen reports.
- **How does duplicate detection avoid false merges across cities or wards?**
  It applies four conservative gates sequentially: (1) exact same `city`, (2) submission gap `≤ 72 hours`, (3) Haversine geodesic distance `≤ 500 meters` computed from GeoJSON `[longitude, latitude]`, and (4) multilingual word + character n-gram TF-IDF cosine similarity `≥ 0.45`. Even when flagged, an admin must review and confirm manually.
- **How is test execution isolated from live data?**
  `TestingConfig` forces `MONGO_DB_NAME = "civicpulse_test_db"` on local test MongoDB (`localhost:27017`), keeping `civicpulse_db` untouched during `pytest`.
