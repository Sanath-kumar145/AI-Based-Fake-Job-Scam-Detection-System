# Phase 6J-23 — Project Handover & Demonstration Guide

**Project:** JobShield AI — AI-Based Fake Job Scam Detection System  
**Date:** 2026-12-30  
**Repository:** `D:\shnoor\Fake-Job-Scam-Detection`  
**Active ML Model:** `emscad-tfidf-v1.0` (`backend/ml/artifacts/serving_aligned_pipeline.joblib` — unchanged; V2 shadow inactive)

> This guide complements the root [README.md](file:///d:/shnoor/Fake-Job-Scam-Detection/README.md) with step-by-step handover, demonstration, testing, and troubleshooting instructions. Never commit or share real `.env` files, database URIs, SMTP passwords, or Firebase private keys.

---

## 1. Prerequisites

| Tool | Required Version | Notes |
| --- | --- | --- |
| **Python** | `3.11+` (verified `3.13.3`) | Virtual environment expected at `backend/venv/` |
| **Node.js & npm** | `Node >= 20` (verified `22.x`) | Some `@firebase/*` deps emit `EBADENGINE` warnings below `24.12.0` (safe to ignore for dev/build) |
| **Browser** | Chromium / Google Chrome | Recommended for interactive demo & Playwright |
| **MongoDB Atlas** | M0+ cluster (or local `mongod`) | Required for persistent live mode (not needed for the isolated in-memory E2E harness) |
| **Firebase Project** | Optional (Google Sign-In only) | Required only for interactive `Continue with Google` |
| **Redis 7+** / **Docker** | Optional (production stack only) | Required only when `RATE_LIMIT_REQUIRE_REDIS=true` or running `docker compose up --build` |

---

## 2. Environment Setup

Copy the example templates (do **not** commit populated `.env` files):

```powershell
Set-Location D:\shnoor\Fake-Job-Scam-Detection
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```

### Generate Strong Secrets (Backend)
```powershell
.\backend\venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```
Assign distinct values to `SECRET_KEY` and `JWT_SECRET_KEY` inside `backend/.env`.

### Key Variables to Review
- **`backend/.env`:** `FLASK_ENV`, `SECRET_KEY`, `JWT_SECRET_KEY`, `MONGO_URI`, `MONGO_DB_NAME`, `CORS_ORIGINS` (include `http://localhost:5173`), `RATE_LIMIT_STORAGE_URI` (`memory://` for single-process local dev; `redis://` or `rediss://` for multi-worker prod), `RATE_LIMIT_REQUIRE_REDIS` (`false` in single-process dev, `true` in multi-worker prod), `MAIL_*` + `FRONTEND_RESET_PASSWORD_URL` (for password-reset email delivery).
- **`frontend/.env`:** `VITE_API_BASE_URL` (e.g., `http://127.0.0.1:5000/api` or `/api` when using Vite proxy / Nginx), plus public `VITE_FIREBASE_*` keys if using Google Sign-In.

See [backend/.env.example](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/.env.example) and [frontend/.env.example](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/.env.example) for the complete list.

---

## 3. MongoDB & Firebase Configuration Guidance

### MongoDB Atlas
1. Create a **least-privilege database user** scoped strictly to the target application database (`MONGO_DB_NAME`).
2. Add your demo machine IP (or restricted cloud egress IP) to the Atlas **Network Access** allowlist.
3. On startup, the Flask backend calls `ensure_mongo_indexes()` idempotently to configure unique, TTL, and pagination indexes across users, sessions, token blocklist, reset tokens, analyses, reports, and notifications.
4. **Admin account:** Standard registrations always receive role `user`. Promote a designated demo admin account directly in MongoDB (`role: "admin"`, `is_active: true`) — never expose credentials in Git or reports.
5. **Testing safety:** Never run automated tests against production MongoDB data.

### Firebase Google Authentication (Google Sign-In/Sign-Up Only)
- Email/password login and JWT session management remain 100% handled by Flask + MongoDB.
- **Frontend (`frontend/.env`):** Set only public web SDK values (`VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_APP_ID`, `VITE_FIREBASE_MESSAGING_SENDER_ID`).
- **Backend (`backend/.env`):** Set `FIREBASE_PROJECT_ID` (must match `VITE_FIREBASE_PROJECT_ID`) and **either** `FIREBASE_CREDENTIALS_PATH` (pointing to a service-account JSON stored outside Git) **or** `FIREBASE_CREDENTIALS_JSON` (cloud secret env var).
- In Firebase Console, enable the **Google** sign-in provider and add `localhost` to **Authorized domains**.
- Never place Admin SDK credentials in any `VITE_` variable.

---

## 4. Starting Backend & Frontend

### Option A — Standard Local Development (Two Terminals)

**Terminal 1 — Flask Backend (`http://127.0.0.1:5000`):**
```powershell
cd D:\shnoor\Fake-Job-Scam-Detection\backend
.\venv\Scripts\python.exe run.py
```
Verify:
- `GET http://127.0.0.1:5000/api/health` → `200 OK`
- `GET http://127.0.0.1:5000/api/health/db` → `200 OK` (when `MONGO_URI` is configured)

**Terminal 2 — React + Vite Frontend (`http://localhost:5173`):**
```powershell
cd D:\shnoor\Fake-Job-Scam-Detection\frontend
npm run dev
```
Open `http://localhost:5173`.

### Option B — Production-Like WSGI / Containerized Stack
- **Windows WSGI (Waitress):**
  ```powershell
  cd D:\shnoor\Fake-Job-Scam-Detection\backend
  $env:FLASK_ENV = "production"
  .\venv\Scripts\python.exe wsgi.py
  ```
- **Docker Compose (Nginx + Gunicorn + internal Redis 7):**
  ```powershell
  cd D:\shnoor\Fake-Job-Scam-Detection
  docker compose up --build
  ```
  Serves app + proxied `/api` at `http://127.0.0.1:8080`. *(Note: Docker Compose + Redis live execution has not yet been verified on this host because Docker Desktop / `redis-server` were unavailable.)*

### Option C — Self-Contained In-Memory Demo / E2E Stack (No Atlas Needed)
```powershell
cd D:\shnoor\Fake-Job-Scam-Detection\frontend
powershell -ExecutionPolicy Bypass -File tests\e2e\support\run_phase6j12.ps1
```
Spins up the real React production build + real Flask backend + active V1 ML model against an isolated in-memory database, runs all 13 live E2E tests, and tears down cleanly.

---

## 5. Test Execution Commands

```powershell
# 1. Full backend Pytest suite (422 tests)
cd D:\shnoor\Fake-Job-Scam-Detection\backend
.\venv\Scripts\python.exe -m pytest -q

# 2. Frontend Vitest unit/component suite (37 tests)
cd D:\shnoor\Fake-Job-Scam-Detection\frontend
npm run test

# 3. Frontend production build & security audit
npm run build
npm audit

# 4. Playwright smoke tests (against built dist/ on port 5173)
$srv = Start-Process -FilePath "node" -ArgumentList "./node_modules/vite/bin/vite.js","preview","--port","5173","--host","127.0.0.1","--strictPort" -PassThru -WindowStyle Hidden
try { Start-Sleep -Seconds 2; & node ./node_modules/@playwright/test/cli.js test --config=playwright.config.js tests/e2e/smoke.spec.js; $code = $LASTEXITCODE } finally { Stop-Process -Id $srv.Id -Force -ErrorAction SilentlyContinue }
exit $code

# 5. Playwright live full-stack E2E suite (13 tests)
powershell -ExecutionPolicy Bypass -File tests\e2e\support\run_phase6j12.ps1

# 6. Playwright responsive viewport suite (6 tests: Desktop, Tablet, Mobile)
# Run with the E2E backend active or pass responsive.spec.js through playwright.phase6j12.config.js
```

---

## 6. User Demonstration Flow

1. **Landing Page (`/`)** — Introduce JobShield AI's hybrid ML + rules architecture and clean UI.
2. **Register / Login (`/register`, `/login`)** — Create a test user account (or sign in); mention JWT + server-enforced MongoDB session timeout (`30m` idle / `8h` max / `2m` warning / cross-tab sync) and optional Firebase Google Sign-In.
3. **Dashboard (`/dashboard`)** — Highlight summary stats, quick actions, and recent analysis history.
4. **Analyze a Scam Job (`/analyze`)** — Click the **Sample Scam** autofill (`SAMPLE_SCAM_JOB`), add optional `Required Skills` / `Experience Requirements`, submit → review **High Risk** result on `/results/:id`.
5. **Explain Results (`/results/:id`)** — Point out:
   - `0–100` risk gauge and classification badge,
   - `Hybrid ML + Rules` engine label,
   - `ml_probability` clearly distinguished from verified fraud probability (`confidence: null`),
   - Triggered rules (payment demand, Telegram, crypto/wire, URL shortener, domain mismatch, free recruiter email),
   - Extracted entities & metadata-only verification checklist.
6. **Analyze a Genuine Job (`/analyze`)** — Use **Sample Genuine** (`SAMPLE_GENUINE_JOB`) → show **Potentially Genuine** score (`0–39`).
7. **Analyze a Job URL (`/analyze` → URL tab)** — Enter `https://bit.ly/demo-job-offer` → show **metadata-only** warning (`rules-only`, no external page scraping).
8. **History Search & Filter (`/history`)** — Search by keyword, filter by risk tier (`Potentially Genuine` / `Suspicious` / `High Risk`), reopen an earlier result, and show delete option.
9. **Submit & Track Report (`/results/:id` → `/reports`)** — Submit a suspicious-job report from a result page; view status on **My Reports**.
10. **Notifications (`/notifications`)** — Show the auto-generated report confirmation notification, unread badge, mark-as-read action.
11. **Profile & Preferences (`/profile`)** — Update profile info (`full_name`, `phone`, `location`, `bio`) or alert preferences, refresh to show persistence.
12. **Sign Out** — Log out cleanly (revokes session token server-side).

---

## 7. Admin Demonstration Flow

1. **RBAC Guard Verification (Optional)** — Confirm a normal user visiting `/admin` is redirected/blocked and `GET /api/admin/*` returns `403`.
2. **Sign In as Admin** — Redirects to `/admin`.
3. **Overview & Analytics Tab** — Review total scans, risk-tier breakdown, average score, period change %, report totals, active/inactive users, zero-filled daily trend chart, and top flagged keywords (`GET /api/admin/analytics/overview?days=14`).
4. **Users Management Tab** — Search/paginate users (`GET /api/admin/users`) and demonstrate account status toggle (`PATCH /api/admin/users/<id>/status` — use a throwaway test user).
5. **Reported Jobs Queue Tab** — Inspect the report submitted during the User demo, update its status/notes (`PATCH /api/admin/reports/<id>`), and note that the reporting user receives an automatic in-app notification.
6. **Model Evaluation Tab** — Show real saved held-out EMSCAD metrics (`emscad-tfidf-v1.0`, Accuracy `97.0%`, Precision `80.0%`, Recall `45.1%`, F1 `57.7%`, binary confusion matrix `TP=32, FN=39, FP=8, TN=1493`, `n=1,572`) and point out the explicit **2012–2014 EMSCAD / synthetic / V2 shadow separation** disclosure footer.

---

## 8. Troubleshooting

| Issue | Likely Cause | Fix |
| --- | --- | --- |
| `Missing required production secret(s)` on startup | `FLASK_ENV=production` without `SECRET_KEY` / `JWT_SECRET_KEY` | Generate two 64-hex secrets and set them in runtime env. |
| `Redis rate-limit storage is unavailable` | `RATE_LIMIT_REQUIRE_REDIS=true` and Redis unreachable | Start Redis 7+ or use `RATE_LIMIT_STORAGE_URI=memory://` with `RATE_LIMIT_REQUIRE_REDIS=false` in single-process local dev only. |
| `GET /api/health/db` returns `503` | `MONGO_URI` missing, wrong credentials, or IP not allowlisted | Verify Atlas URI, DB user permissions, and IP allowlist in Atlas. |
| Browser shows **CORS error** | Frontend origin not in `CORS_ORIGINS` | Add exact origin (`http://localhost:5173`) to `CORS_ORIGINS` in `backend/.env` and restart Flask. |
| Firebase Google login returns **`401 Invalid or expired Google ID token`** | Project ID mismatch (`VITE_FIREBASE_PROJECT_ID` ≠ `FIREBASE_PROJECT_ID`), wrong service-account key, or system clock skew | Confirm matching project IDs, valid credentials path/JSON, Google provider enabled, `localhost` authorized, and synced OS clock. |
| Playwright `smoke.spec.js` hangs or runs live specs | Passing no file arg executes live specs requiring port `5055` / Windows `webServer` teardown hang | Always specify `tests/e2e/smoke.spec.js` and manage `vite preview` via PowerShell `try/finally` (Command #4 above). |
| `npm ci` / `npm install` prints `EBADENGINE` warnings | Node `22.x` vs `@firebase/*` advisory engine `>=24.12.0` | Expected non-blocking warning in current environment; app builds and passes all tests. |

---

## 9. Important Safety & Handover Notes

- **Do NOT** activate experimental V2 shadow models (`backend/ml/artifacts/v2_shadow/`, `phase6j3/`) in production until validated on independent modern real-world data.
- **Do NOT** present `ml_probability` as a calibrated real-world fraud probability.
- **Do NOT** claim company verification checks official government registries or WHOIS ownership.
- **Do NOT** commit `.env` files, service-account JSON keys, or MongoDB/Redis credentials.
- For full architectural/feature audit status, see [phase6j23_final_project_completion_report.md](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/reports/phase6j23_final_project_completion_report.md) and [phase6j23_feature_traceability_matrix.md](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/reports/phase6j23_feature_traceability_matrix.md).
