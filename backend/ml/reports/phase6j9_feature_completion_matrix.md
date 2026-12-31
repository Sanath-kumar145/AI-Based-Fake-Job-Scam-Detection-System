# Phase 6J-9 — Feature Completion Matrix

> Status definitions: `COMPLETE` (implemented & automated-verified), `PARTIAL` (implemented, missing verification/capability), `MOCKED` (placeholder/demo only), `NOT IMPLEMENTED` (missing), `BLOCKED` (external dependency/config unavailable).

| Module / Feature | Status | Priority | Evidence / Remaining Work |
|---|---|---|---|
| Email/password register, login, logout, `/api/auth/me` | `COMPLETE` | — | `auth_routes.py`, `test_auth.py`; wired to `AuthContext.jsx` |
| Forgot & Reset Password (SMTP) | `COMPLETE` | — | `email_service.py`, `ForgotPasswordPage.jsx`, `ResetPasswordPage.jsx` |
| Firebase Google Sign-In / Sign-Up | `COMPLETE` | — | `firebase_auth_service.py`, `GoogleSignInButton.jsx`, `test_firebase_auth.py` |
| JWT revocation & `token_version` invalidation | `COMPLETE` | — | `auth_middleware.py`, `token_model.py`, `test_auth.py` |
| Session timeout (backend enforcement) | `COMPLETE` | — | `session_service.py`, `session_model.py`, `test_sessions.py` |
| Session timeout (browser UX & cross-tab sync) | `PARTIAL` | **Medium** | Postponed manual browser tests: 2-tab logout, 30m idle, 2m warning, Stay Signed In, 8h absolute expiry |
| User profile & alert preferences | `COMPLETE` | — | `user_routes.py`, `ProfilePage.jsx`, `userService.js` |
| Text-based job analysis (V1 hybrid + fallback) | `COMPLETE` | — | `analysis_routes.py`, `analysis_service.py`, `ml_service.py`, `test_analyses.py`, `test_ml_service.py` |
| URL-based analysis (metadata-only, rules-only) | `COMPLETE` | — | `rules_engine.py`, `analysis_validators.py`, `AnalyzePage.jsx` |
| Standalone email-only analysis mode | `NOT IMPLEMENTED` | Low | Email credibility is evaluated inside text/URL payloads only |
| External webpage fetching in URL mode | `NOT IMPLEMENTED` | Low | Intentionally excluded for security/SSRF safety |
| Analysis history, filtering, pagination, delete | `COMPLETE` | — | `analysis_service.py` (MongoDB pushdown), `HistoryPage.jsx`, `DashboardPage.jsx` |
| Autofill sample job buttons | `MOCKED` | Low | Intentional UX helper using `SAMPLE_GENUINE_JOB` / `SAMPLE_SCAM_JOB` in `AnalyzePage.jsx` |
| Reports (submit, list, detail, pagination, status filter, 409 dedup) | `COMPLETE` | — | `report_routes.py`, `report_service.py`, `ReportsPage.jsx`, `ResultPage.jsx`, `test_reports.py` |
| Notifications (list, unread count, read, read-all, delete, auto-create) | `COMPLETE` | — | `notification_routes.py`, `notification_service.py`, `NotificationsPage.jsx`, `test_notifications.py` |
| Admin analytics, user management, report queue, model eval | `COMPLETE` | — | `admin_routes.py`, `admin_service.py`, `AdminDashboardPage.jsx`, `adminService.js`, `test_admin.py` |
| Rate limiting (single-process `memory://`) | `PARTIAL` | **Medium** | Works single-process (`test_rate_limits.py`); multi-worker prod requires Redis via `RATE_LIMIT_STORAGE_URI` |
| Security headers, CORS, 1 MB payload limit, sanitized logs | `COMPLETE` | — | `backend/app/__init__.py`, `config.py` |
| Independent modern real-world ML benchmark & V2 promotion | `BLOCKED` | **High** | Phase 6I-7 `READY_FOR_RESEARCH_ONLY` / 6J-8 `READY_FOR_RESEARCH_AND_OFFLINE_SHADOW_ONLY` (no cleared dataset) |
| Live first-party opt-in feedback collection | `NOT IMPLEMENTED` | Medium | Isolated prototype only (`first_party_feedback_schema.py`); requires consent UI, encrypted quarantine, RBAC |
| Legacy GIS cleanup (`google_auth_service.py`) | `PARTIAL` | Low | Unused legacy code retained during Firebase migration |
| Frontend bundle code-splitting | `PARTIAL` | Low | `vite build` passes; `index-PfNMM4qg.js` is `1,014.83 kB` (`> 500 kB` warning) |
