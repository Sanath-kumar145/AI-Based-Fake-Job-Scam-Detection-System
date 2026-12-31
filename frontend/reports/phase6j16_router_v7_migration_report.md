# Phase 6J-16 — React Router v7 Controlled Migration & Security Verification

**Date:** 2026-12-30  
**Review Status:** **Pending Review (NOT marked accepted)**  
**Upgrade:** `react-router-dom` `6.30.6` → **`7.18.8`** (`react-router` `6.30.6` → **`7.18.8`**, no `--force`)  
**Security Audit:** **`0` vulnerabilities** (down from `2`: `1 moderate, 1 high`)

## 1. Pre-Migration Baseline & Safeguards

- Confirmed `react-router-dom@6.30.6` / `react-router@6.30.6` installed (`@firebase/crashlytics@0.2.1` deduped peer).
- Confirmed accepted Phase 6J-13 fix present (`setLoading(false)` in `AuthContext.jsx` `clearSession()` / `login()` / `googleLogin()` and `skipUnauthorizedHandler: true` on `authService.getCurrentUser()`).
- Recorded active V1 artifact SHA-256: `E0D04C5CD38A1B660CAB2147CA55058C35B2A16F206E2B9A957BC27F06DEBF55`.

## 2. Files Changed & Created

### Created
- [safeRedirect.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/utils/safeRedirect.js) — strict allowlist validator for post-login `location.state?.from` redirects.
- [safeRedirect.test.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/tests/safeRedirect.test.js) — 5 security test groups covering allowlisted workspace routes, `/results/:id`, external URLs, protocol-relative `//`, backslashes, tabs/newlines/control chars, `javascript:`/`data:`, `/admin`, traversal, and non-string values.
- [phase6j16_router_v7_migration_report.md](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/reports/phase6j16_router_v7_migration_report.md)
- [phase6j16_router_v7_migration_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/reports/phase6j16_router_v7_migration_report.json)

### Modified
- [package.json](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/package.json) & `frontend/package-lock.json` — upgraded `react-router-dom` to `^7.18.8` via `npm install` (no `--force`).
- [LoginPage.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/pages/LoginPage.jsx) — uses `getSafeRedirectPath(intendedPath)` in `redirectAfterAuth()`.
- [AppLayout.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/components/AppLayout.jsx) — fixed real React Router v7 `startTransition` logout race (see Section 3).
- [vite.config.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/vite.config.js) — removed obsolete `node_modules/@remix-run/` matcher from `manualChunks`.
- *(Temporarily toggled during Step 2)* [App.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/App.jsx) — enabled `future={{ v7_startTransition: true, v7_relativeSplatPath: true }}` while verifying on `v6.30.6`, then removed once upgraded to `v7.18.8` (where both are built-in defaults).

## 3. React Router v7 Behavior Change Caught & Fixed

During Phase 6J-12 live E2E testing on `v7.18.8`, **3 logout flows failed** (`authentication`, `profile-admin`, `session-timeout` Test 1):

- **Cause:** In React Router v7, `navigate('/')` is scheduled inside `React.startTransition` by default, and `LandingPage` is `React.lazy()`. Calling `await logout(); navigate('/');` allowed `ProtectedRoute`'s urgent `<Navigate to="/login" replace />` (triggered synchronously when `user` becomes `null`) to preempt the transition to `/`, landing logged-out users on `/login`.
- **Fix:** In [AppLayout.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/components/AppLayout.jsx), replaced `navigate('/')` with `window.location.replace('/')` after `await logout()` (and removed the unused `useNavigate` import). This avoids transition preemption, flushes in-memory React state cleanly, and preserves cross-tab logout sync redirecting Tab 2 to `/login`.

## 4. Security Verification (`npm audit` & `npm ls`)

```text
jobshield-ai@1.0.0 D:\shnoor\Fake-Job-Scam-Detection\frontend
+-- firebase@13.5.1
| `-- @firebase/crashlytics@0.2.1
|   `-- react-router-dom@7.18.8 deduped
`-- react-router-dom@7.18.8
  `-- react-router@7.18.8
```

- **`npm audit --json`:** `total: 0` (`info: 0, low: 0, moderate: 0, high: 0, critical: 0`) across `427` audited dependencies (`179` prod, `249` dev).
- **All 4 previously reported advisories resolved:** `GHSA-wrjc-x8rr-h8h6`, `GHSA-337j-9hxr-rhxg`, `GHSA-7m2v-44vx-v55w`, `GHSA-x8j4-g9rr-8j87`.

## 5. Regression Verification Results

| Suite | Result | Details |
| --- | --- | --- |
| Vitest (pre-upgrade `v6.30.6` + v7 flags) | **PASSED** | `5/5` files, `36/36` tests (`12.39s`) |
| Vitest (post-upgrade `v7.18.8`) | **PASSED** | `5/5` files, **`36/36` tests** (`11.81s`), **`0` RR future-flag warnings** |
| Playwright Phase 6J-11 smoke (`smoke.spec.js` vs built v7 `dist/`) | **PASSED** | **`3 passed, 3 skipped`** (`4.0s`, exit `0`) |
| Playwright Phase 6J-12 live E2E (`run_phase6j12.ps1`) | **PASSED** | **`12 passed, 0 failed`** (`29.6s`, exit `0`) |
| Frontend production build (`npm run build`) | **PASSED** | `17.14s`; `index` `51.75 kB`, `react-vendor` `183.73 kB` (`60.48 kB` gz), `firebase-vendor` `169.31 kB`, `charts-vendor` `435.32 kB` |
| Backend Pytest (`pytest -q`) | **PASSED** | **`415 passed, 4 warnings`** (`115.37s`) |

## 6. Notes & Unchanged Scope

- Pre-existing `EBADENGINE` warnings were logged by `npm` for `@firebase/*` packages requesting Node `>= 24.12.0` (local is `v22.20.0`); unrelated to React Router v7 (`>= 20.0.0`).
- Running `playwright.config.js` without specifying `tests/e2e/smoke.spec.js` also executes Phase 6J-12 live specs that require port `5055`; running `smoke.spec.js` explicitly passes cleanly.
- Backend auth/APIs, MongoDB/Firebase configs, ML models/thresholds/scoring, V1/V2 artifacts ([serving_aligned_pipeline.joblib](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/artifacts/serving_aligned_pipeline.joblib) SHA-256 `E0D04C5CD38A1B660CAB2147CA55058C35B2A16F206E2B9A957BC27F06DEBF55`), and Git history: **unchanged**.
- Firebase Google popup OAuth, live MongoDB persistence, and real 30m/8h wall-clock timeout tests remain outside automated isolated scope as documented in Phase 6J-12.

## 7. Rollback Procedure

1. Restore `frontend/package.json` `react-router-dom` to `^6.30.6` and revert `frontend/package-lock.json`.
2. Revert `frontend/vite.config.js` (`@remix-run/` matcher) and `frontend/src/components/AppLayout.jsx` (if desired).
3. Run `npm ci` in `frontend/` and re-verify Vitest, Playwright smoke/live E2E, `vite build`, and backend pytest.

Stopped here pending review — **Phase 6J-16 is NOT marked accepted**, and Phase 6J-17 has not been started.
