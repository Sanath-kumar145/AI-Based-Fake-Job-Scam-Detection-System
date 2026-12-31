# Phase 6J-9 — Ordered Remaining Work Roadmap

> Targeted, non-destructive changes only — no rewrites required.

### 1. Critical Functionality Gaps
- None blocking core user/admin demonstration workflows (`auth`, `analysis`, `history`, `reports`, `notifications`, and `admin` are all implemented and backed by MongoDB APIs).

### 2. Backend Completion
1. Configure Redis via `RATE_LIMIT_STORAGE_URI` before multi-worker production deployment (`backend/app/config.py`, `backend/app/__init__.py`).
2. Remove or archive legacy GIS code (`backend/app/services/google_auth_service.py`, `GOOGLE_CLIENT_ID`) once Firebase Google Auth completes manual sign-off.
3. Optional hygiene: silence/migrate deprecated `C` / `liblinear` args in `backend/ml/evaluation/run_phase6j2_ablation.py` ahead of scikit-learn `1.12`/`1.14`.

### 3. Frontend Integration & Optimization
1. Add route-level `React.lazy()` + `Suspense` splitting in `frontend/src/App.jsx` to reduce the `1,014.83 kB` main Vite bundle below `500 kB`.
2. Keep `SAMPLE_GENUINE_JOB` / `SAMPLE_SCAM_JOB` clearly labeled as autofill helpers (`frontend/src/pages/AnalyzePage.jsx`).

### 4. Authentication & Security Verification
1. Complete the 5 postponed manual browser tests against a live local/staging server (`AuthContext.jsx`, `SessionTimeoutModal.jsx`, `session_service.py`):
   - Two-tab logout synchronization.
   - 30-minute idle timeout expiration.
   - 2-minute warning modal display & countdown.
   - "Stay Signed In" keepalive behavior.
   - 8-hour absolute session expiry.
2. Run a dependency vulnerability check (`pip-audit` / `npm audit`) prior to public deployment.

### 5. End-to-End Browser Testing
1. Walk through full user journey: Register/Google login → Analyze (text + URL) → Result page (hybrid label & ML advisory) → History filter/pagination → Submit report (plus duplicate 409) → My Reports → Notifications → Profile/preferences persistence.
2. Walk through full admin journey: Admin dashboard overview → Users search/status toggle → Report review queue (`Reviewed` / `Confirmed Scam` / `Dismissed`) → verify user notification created.

### 6. Independent Modern ML Evaluation (Post-Demo / Future V2)
1. Manual non-automated permission/licensing outreach for *Anansi* (`arXiv:2602.24223`) and BBB Scam Tracker (`phase6j8_data_acquisition_checklist.md`).
2. If opting into first-party feedback: build standalone consent UI, encrypted quarantined store, RBAC distinct-human reviewer workflow, and retention/TTL purge jobs before enabling collection.
3. Re-evaluate V1 vs. V2 raw/sigmoid & hybrid `H1`/`H5` using `shadow_runner.py` / `evaluation_harness.py` only after cleared independent modern data exists.

### 7. Final Project Demonstration & Handover Readiness
1. Verify clean `.env.example` setup instructions in `README.md` / `backend/ml/README.md`.
2. Freeze demo build after completing the manual browser checklist above; document known V1 EMSCAD (`2012–2014`) limitations clearly in presentation materials.
