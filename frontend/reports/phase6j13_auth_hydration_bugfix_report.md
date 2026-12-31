# Phase 6J-13 — Authentication Hydration Bug Fix & Regression Verification

**Date:** 2026-12-30  
**Bug Fixed:** `BUG-6J12-01` (High — Frontend)  
**Review Status:** **Pending Review (NOT marked accepted)**

## 1. Root Cause Analysis

On page reload with an expired or revoked JWT:

1. `AuthContext.hydrateSession({ showLoading: true })` incremented `hydrateSeqRef.current` (e.g., `seq = 1`) and called `authService.getCurrentUser()` (`GET /api/auth/me`).
2. The backend correctly returned `HTTP 401`.
3. `apiClient` ran the global `unauthorizedHandler` → `clearSession(notice)` **before** throwing `ApiError(401)`.
4. `clearSession()` incremented `hydrateSeqRef.current += 1` (`1 → 2`), clearing `user`/`sessionMeta`/token, **without calling `setLoading(false)`**.
5. Back in `hydrateSession()`, the `finally` check `if (showLoading && seq === hydrateSeqRef.current)` evaluated `false` (`1 === 2`), so `setLoading(false)` was never called and `ProtectedRoute` remained permanently stuck on `"Verifying session..."`.

Two related stale-request race paths were also closed in the same minimal fix:
- Cross-tab logout/expiry arriving mid-hydration called `clearSession()` without resetting `loading` to `false`.
- `login()` / `googleLogin()` did not invalidate in-flight hydration requests, and `getCurrentUser()` passed through the global 401 handler before sequence checking — meaning a delayed `200` or `401` from an older token could interfere with a newer login.

## 2. Files Inspected & Modified

### Inspected
- [AuthContext.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/context/AuthContext.jsx)
- [authService.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/services/authService.js)
- [ProtectedRoute.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/components/ProtectedRoute.jsx)
- [auth.test.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/tests/auth.test.jsx)

### Modified (Minimal Production Fix — 2 Files)
- [AuthContext.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/context/AuthContext.jsx):
  - Added `setLoading(false)` inside `clearSession()`.
  - Broadcast cross-tab `{ type: 'expired', reason: 'unauthorized', notice }` inside `hydrateSession()`'s `catch` block when `seq === hydrateSeqRef.current` and status is `401`/`403`.
  - Added `hydrateSeqRef.current += 1; setLoading(false);` in `login()` and `googleLogin()` before committing the new session.
- [authService.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/services/authService.js):
  - Added `skipUnauthorizedHandler: true` to `getCurrentUser()` so `AuthContext.hydrateSession()` handles `401`/`403` strictly after verifying `seq === hydrateSeqRef.current`.

### Created (Tests & Reports)
- [authHydration.test.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/tests/authHydration.test.jsx) — 8 regression tests covering expired `401`, revoked `401`, invalid `403`, stale `200` after login, stale `401` after login, normal login/refresh/logout, cross-tab logout mid-hydration, and cross-tab token removal.
- [phase6j13_auth_hydration_bugfix_report.md](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/reports/phase6j13_auth_hydration_bugfix_report.md)
- [phase6j13_auth_hydration_bugfix_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/reports/phase6j13_auth_hydration_bugfix_report.json)

## 3. Verification Results vs Baseline

| Check | Baseline (Phase 6J-12) | Phase 6J-13 Result | Delta / Status |
| --- | --- | --- | --- |
| Frontend Vitest (`npm run test`) | `23 passed` (`3` files) | **`31 passed`** (`4` files, `17.97s`) | `+8` new regression tests (**PASSED**) |
| Phase 6J-12 Live Playwright E2E | `10 passed, 2 failed` | **`12 passed, 0 failed`** (`29.8s`, exit `0`) | Tests 11 & 12 now pass (**PASSED**) |
| Frontend Production Build (`npm run build`) | Successful (`51.61 kB` entry) | Successful (`51.74 kB` entry, `23.62s`) | `+0.13 kB` (**PASSED**) |
| Backend Pytest (`pytest -q`) | `415 passed, 4 warnings` | **`415 passed, 4 warnings`** (`95.31s`) | Unchanged (**PASSED**) |

### Previously Failing E2E Tests Now Passing
- `session-timeout.spec.js` Test 4 — 30-minute idle timeout (`401`) clears session and redirects cleanly to `/login` (`1.3s`).
- `session-timeout.spec.js` Test 5 — 8-hour absolute expiry (`401`) clears session and redirects cleanly to `/login` (`1.4s`).

### Stale Hydration Safety Confirmed
- Stale `/api/auth/me` returning `200` after a newer `login()` does **not** overwrite the new session (`authHydration.test.jsx`).
- Stale `/api/auth/me` returning `401` after a newer `login()` does **not** clear the new token or trigger a session-expired notice (`authHydration.test.jsx`).
- Cross-tab logout arriving during initial hydration resolves `loading = false` and ignores the late `200` response (`authHydration.test.jsx`).

## 4. Constraints & Integrity Confirmation

- Backend authentication logic: **Unchanged**
- JWT / session expiry settings: **Unchanged**
- MongoDB schemas / database config: **Unchanged**
- Firebase authentication config: **Unchanged**
- Dependencies / `npm audit fix`: **Unchanged**
- `BUG-6J12-02` (`backend/tests/test_reports.py`): **Unchanged**
- Git commit / push: **None performed**
- Active V1 artifact [serving_aligned_pipeline.joblib](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/artifacts/serving_aligned_pipeline.joblib): **Unchanged** (`1,532,733` bytes, SHA-256 `E0D04C5CD38A1B660CAB2147CA55058C35B2A16F206E2B9A957BC27F06DEBF55`); V2 shadow artifacts unchanged.

## 5. Remaining Limitations & Blocked Items

- **BLOCKED:** Dedicated live MongoDB test DB persistence/indexes/TTLs (`E2E_TEST_MONGO_URI`, `E2E_TEST_DB_NAME`, and local `mongod` unavailable; isolated in-memory harness used).
- **BLOCKED:** Real elapsed 30m idle and 8h absolute wall-clock timeout tests (simulated clock & server timestamp backdating used).
- **BLOCKED:** Firebase Google popup OAuth flow in headless Playwright.
- **OPEN (unchanged per scope):** React Router dependency vulnerabilities (`1 moderate, 1 high`; major breaking v7 upgrade required).
- **OPEN (unchanged per scope):** `BUG-6J12-02` (`Phase4FakeCollection.update_many` missing `doc[k] = v` in `backend/tests/test_reports.py`).

Stopped here pending review — Phase 6J-14 has not been started.
