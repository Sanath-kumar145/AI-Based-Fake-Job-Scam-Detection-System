# JobShield AI — Fake Job Scam Detection System

Full-stack web application that analyzes job postings and URLs using a hybrid **Rules Engine + serving-aligned Machine Learning pipeline (`emscad-tfidf-v1.0`)**, with JWT + server-enforced session management, Firebase Google Sign-In, user reports, notifications, and role-protected admin analytics.

## 1. Project Overview

JobShield AI helps job seekers identify suspicious job offers by combining deterministic scam-signal rules (payment demands, off-platform contact channels, domain mismatch, suspicious TLDs/shorteners) with a serving-aligned TF-IDF + Logistic Regression model (`serving_aligned_pipeline.joblib`). Users can save/search history, report suspicious listings, receive status notifications, and manage profiles. Admins review analytics, user statuses, reported job queues, and offline evaluation metrics.

> **Important ML note:** The active V1 ML score is a model output (not a calibrated real-world fraud probability); `confidence` is intentionally returned as `null`. Experimental V2 shadow models are not active in production.

## 2. Technology Stack

- **Frontend:** React 18, Vite 6, React Router v7 (`7.18.8`), Tailwind CSS, Recharts, Firebase Auth SDK (Google Sign-In/Sign-Up only)
- **Backend:** Python 3.13, Flask 3.1, Flask-JWT-Extended, Flask-Limiter, Waitress (Windows/cross-platform WSGI), Gunicorn (Linux/Docker WSGI)
- **Database:** MongoDB Atlas (`pymongo[srv]`)
- **Rate-Limit Store:** Redis 7 (`redis://` or `rediss://`) for multi-worker production; `memory://` for isolated tests
- **ML:** scikit-learn, pandas, numpy, joblib (`serving_aligned_pipeline.joblib`)
- **Testing:** Pytest (backend), Vitest + React Testing Library + Playwright (frontend)

## 3. Repository Structure

```text
Fake-Job-Scam-Detection/
├── backend/
│   ├── app/                  # Flask factory, config, routes, services, models, middleware
│   ├── ml/                   # Training, preprocessing, artifacts (V1 active + V2 shadow), evaluation
│   ├── tests/                # Pytest regression suite (422 tests)
│   ├── wsgi.py               # Production WSGI entry point (Waitress / Gunicorn)
│   ├── gunicorn.conf.py      # Gunicorn config (Linux / Docker)
│   ├── Dockerfile            # Production backend container
│   ├── .env.example          # Backend environment template
│   └── requirements.txt
├── frontend/
│   ├── src/                  # React pages (13 lazy-loaded routes), components, contexts, services
│   ├── tests/                # Vitest unit/component tests + Playwright E2E specs
│   ├── reports/              # Phase verification & audit reports
│   ├── Dockerfile            # Multi-stage Vite build -> Nginx static server
│   ├── nginx.conf            # SPA fallback, gzip, security headers, /api proxy
│   ├── .env.example          # Frontend public environment template
│   └── package.json
├── docker-compose.yml        # Local production-like stack (frontend + backend + internal Redis)
└── README.md
```

## 4. Prerequisites

- **Node.js:** `>= 20` (recommended `22.x`; note some `@firebase/*` packages log `EBADENGINE` warnings below `24.12.0`)
- **Python:** `3.11+` (verified on `3.13.3`)
- **MongoDB Atlas** cluster (or isolated local `mongod` for live persistence testing)
- **Redis 7+** (required when `RATE_LIMIT_REQUIRE_REDIS=true` in multi-worker production)
- **Docker Desktop** (optional, for containerized production-like verification)

## 5. Local Development Setup

Clone the repository and copy the environment templates (never commit real `.env` files):

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

## 6. Backend Setup (Local Dev)

```bash
cd backend
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# macOS / Linux:
# source venv/bin/activate

pip install -r requirements.txt
python run.py
```

Backend dev server runs on `http://127.0.0.1:5000` (health check: `GET /api/health`, DB check: `GET /api/health/db`).

## 7. Frontend Setup (Local Dev)

```bash
cd frontend
npm ci
npm run dev
```

Frontend dev server runs on `http://localhost:5173` and proxies `/api` to `http://127.0.0.1:5000` (or uses `VITE_API_BASE_URL`).

## 8. MongoDB Configuration

Set `MONGO_URI` and `MONGO_DB_NAME` in `backend/.env` using a **least-privilege database user** scoped only to your application database. Required unique, TTL, and pagination indexes are created idempotently on startup via `ensure_mongo_indexes()`. Never run automated tests against production data.

## 9. Firebase Configuration (Google Sign-In Only)

- **Frontend (`frontend/.env`):** Set public web app config (`VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_APP_ID`, `VITE_FIREBASE_MESSAGING_SENDER_ID`).
- **Backend (`backend/.env`):** Set `FIREBASE_PROJECT_ID` and **either** `FIREBASE_CREDENTIALS_PATH` (local JSON path outside Git) **or** `FIREBASE_CREDENTIALS_JSON` (cloud/CI secret env var). Never put Admin SDK credentials in `VITE_` variables.

## 10. Redis Setup (Production Rate Limiting)

In single-process local dev/testing, `RATE_LIMIT_STORAGE_URI=memory://` works out of the box. In multi-worker production:

1. Provision a private Redis 7+ instance (prefer TLS `rediss://` in cloud deployments).
2. Set `RATE_LIMIT_STORAGE_URI=redis://<host>:6379/0` (or `rediss://...`).
3. Set `RATE_LIMIT_REQUIRE_REDIS=true` so startup **fails closed** if Redis is misconfigured or unreachable (never silently falls back to per-process memory limits; credentials are never logged).

## 11. Production Startup

Generate strong secrets first:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

- **Linux / Docker (Gunicorn):**
  ```bash
  cd backend
  FLASK_ENV=production gunicorn -c gunicorn.conf.py wsgi:app
  ```
- **Windows / cross-platform (Waitress):**
  ```powershell
  cd backend
  $env:FLASK_ENV = "production"
  .\venv\Scripts\python.exe wsgi.py
  ```
- **Containerized stack (local production-like verification):**
  ```bash
  docker compose up --build
  ```
  Serves frontend + proxied `/api` on `http://127.0.0.1:8080`. Redis port `6379` stays internal-only.

## 12. Key Environment Variables

| Variable | Side | Required in Prod | Description |
| --- | --- | --- | --- |
| `FLASK_ENV` | Backend | Yes | Set to `production` (disables debug, enables fail-closed checks) |
| `SECRET_KEY` | Backend | Yes | Random 64-hex app secret |
| `JWT_SECRET_KEY` | Backend | Yes | Dedicated random 64-hex JWT signing key |
| `MONGO_URI` / `MONGO_DB_NAME` | Backend | Yes | MongoDB Atlas URI and DB name |
| `CORS_ORIGINS` | Backend | Yes | Exact comma-separated allowed frontend origins |
| `RATE_LIMIT_STORAGE_URI` | Backend | Yes (multi-worker) | `redis://` or `rediss://` URI |
| `RATE_LIMIT_REQUIRE_REDIS` | Backend | Recommended (`true`) | Fail closed if Redis is missing/unreachable |
| `TRUSTED_PROXY_COUNT` | Backend | If behind proxy | Trusted reverse-proxy hop count (e.g. `1`) |
| `FIREBASE_PROJECT_ID` + credentials | Backend | For Google Auth | Service-account path or JSON secret |
| `MAIL_*` + `FRONTEND_RESET_PASSWORD_URL` | Backend | For reset emails | SMTP settings and reset URL |
| `VITE_API_BASE_URL` | Frontend build | Yes | Backend API URL (use `/api` behind Nginx proxy) |
| `VITE_FIREBASE_*` | Frontend build | For Google Auth | Public Firebase web config only |

See `backend/.env.example` and `frontend/.env.example` for the complete list.

## 13. Testing Commands

```bash
# Backend Pytest suite
cd backend
.\venv\Scripts\python.exe -m pytest -q

# Frontend Vitest unit/component tests
cd frontend
npm run test

# Frontend production build & security audit
npm run build
npm audit

# Playwright smoke tests (built dist/)
# Note: start vite preview on 127.0.0.1:5173 or run:
npx playwright test tests/e2e/smoke.spec.js

# Playwright Phase 6J-12 live React + Flask + V1 ML E2E (isolated in-memory DB)
powershell -ExecutionPolicy Bypass -File tests/e2e/support/run_phase6j12.ps1
```

## 14. Deployment Architecture

```text
Browser ──HTTPS──► Static Frontend (Nginx / Vercel / Netlify)
                         │
                         ▼ /api/* (CORS allowlisted)
                   Flask Backend (Gunicorn / Waitress, wsgi:app)
                     ├──► Active V1 ML Pipeline (serving_aligned_pipeline.joblib)
                     ├──► MongoDB Atlas (TLS, least-privilege user)
                     ├──► Redis (private network / TLS, rate-limit counters)
                     ├──► Firebase Admin (Google ID token verification)
                     └──► SMTP (password reset emails)
```

## 15. Troubleshooting

- **Startup fails with `Missing required production secret(s)`:** Set both `SECRET_KEY` and `JWT_SECRET_KEY` in the runtime environment.
- **Startup fails with `Redis rate-limit storage is unavailable`:** Confirm Redis is running, reachable from the backend container/host, and `RATE_LIMIT_STORAGE_URI` uses `redis://` or `rediss://`.
- **CORS blocked in browser:** Ensure the exact frontend origin (scheme + host + port) is listed in `CORS_ORIGINS`.
- **`GET /api/health/db` returns `503`:** Verify `MONGO_URI`, Atlas IP allowlist, and database user permissions.

## 16. Security Considerations

- Never commit `.env` files, service-account JSON keys, or Redis/MongoDB URIs.
- Never place backend secrets in `VITE_*` variables (they are embedded in the public JS bundle).
- Always run behind HTTPS in production so `Strict-Transport-Security` is active.
- Set `TRUSTED_PROXY_COUNT` accurately (e.g. `1` behind Nginx) to prevent `X-Forwarded-For` spoofing of rate limits.
- Keep `RATE_LIMIT_REQUIRE_REDIS=true` in multi-worker production.
- Active V1 model probabilities are advisory scores, not verified real-world fraud probabilities.
