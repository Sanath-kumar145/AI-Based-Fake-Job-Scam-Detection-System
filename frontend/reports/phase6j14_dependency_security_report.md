# Phase 6J-14 — Frontend Dependency Security Audit & Safe Remediation

**Date:** 2026-12-30  
**Review Status:** **Pending Review (NOT marked accepted)**  
**Dependencies Changed:** None (no patch/minor fix exists; v7 upgrade is a breaking major migration excluded per scope)

## 1. Initial Audit & Installed Dependency Tree

Fresh `npm audit`, `npm audit --json`, and `npm ls react-router react-router-dom` confirmed:

- **Total dependencies scanned:** `426` (`178` prod, `249` dev)
- **Vulnerabilities reported:** **`2` total (`1 moderate, 1 high`, `0 critical`, `0 low`)**
- **Installed versions:**
  - `react-router-dom@6.30.6` (direct `^6.30.6`; also deduped peer of `firebase@13.5.1` → `@firebase/crashlytics@0.2.1`, which requires `react-router-dom >= 6.0.0`)
  - `react-router@6.30.6` (transitive via `react-router-dom@6.30.6`)
  - `react` / `react-dom`: `^18.3.1`

## 2. Vulnerability Breakdown & Real-World Exposure in JobShield AI

| Package | Type | Installed | Severity | Advisory | Patched | Actual Exposure in JobShield AI |
| --- | --- | --- | --- | --- | --- | --- |
| `react-router` | Transitive | `6.30.6` | **High** | `GHSA-x8j4-g9rr-8j87` (CWE-400/1333: Polynomial ReDoS in `matchPath`/`matchRoutes` trailing-slash handling) | `>=7.18.3` | **Low (client-only):** Pure `BrowserRouter` SPA; no SSR/server routing. Worst case is local tab slowdown on a crafted trailing-slash URL. |
| `react-router` | Transitive | `6.30.6` | Moderate | `GHSA-wrjc-x8rr-h8h6` (CWE-601: Open redirect via backslash in `<Link>`/`useNavigate`) | `>=7.18.0` | **Low:** Almost all `<Link>`/`navigate()` targets are hardcoded internal routes. One dynamic site ([LoginPage.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/pages/LoginPage.jsx#L46-L47)) passes in-memory `location.state?.from` (not URL query input). Recommend allowlist check in future hardening. |
| `react-router` | Transitive | `6.30.6` | Moderate | `GHSA-337j-9hxr-rhxg` (CWE-470, CVSS 6.1: `deserializeErrors()` SSR hydration) | `>=7.18.0` | **Not applicable:** No SSR hydration or data-router loaders/actions. |
| `react-router` | Transitive | `6.30.6` | Moderate | `GHSA-7m2v-44vx-v55w` (CWE-601: Tab char in `redirect()`) | `>=7.18.3` | **Not applicable:** `redirect()` is never imported or called in `frontend/src/`. |
| `react-router-dom` | Direct (`^6.30.6`) | `6.30.6` | Moderate | Transitive via `react-router` | `>=7.18.8` | Same as above. |

## 3. Remediation Options Evaluated

1. **Patch / minor upgrade within React Router v6:** **Not available.** `6.30.6` is already the latest `6.x` release on npm; every advisory requires `>=7.18.3`.
2. **Major upgrade to `react-router-dom@7.18.8` (`isSemVerMajor: true`):** **Deferred per Phase 6J-14 scope** (`npm audit fix --force` was NOT run). Requires a dedicated migration phase covering:
   - Upgrading `react-router-dom` (`^6.30.6` → `^7.18.8`) and verifying React 18 compatibility (`peerDependencies: react >= 18, react-dom >= 18` — compatible) and `@firebase/crashlytics@0.2.1` peer (`>= 6.0.0` — compatible).
   - Validating React Router v7 behavioral changes flagged by existing warnings (`v7_startTransition`, `v7_relativeSplatPath`).
   - Updating [vite.config.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/vite.config.js) `manualChunks` (removing stale `@remix-run/` matcher if dropped in v7).
   - Adding an explicit internal-path allowlist to `redirectAfterAuth()` in [LoginPage.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/pages/LoginPage.jsx#L34-L51) as defense-in-depth.
3. **Retain `6.30.6` and document migration plan (Applied):** Zero breaking changes, zero unrelated refactoring, full regression baseline preserved.

## 4. Regression Verification vs Accepted Baseline (Phase 6J-13)

| Check | Baseline (6J-13) | Phase 6J-14 Result | Status |
| --- | --- | --- | --- |
| Frontend Vitest (`npm run test`) | `31 passed` (`4` files) | **`31 passed`** (`4` files, `10.93s`) | **PASSED** |
| Playwright Phase 6J-12 Live E2E | `12 passed` | **`12 passed, 0 failed`** (`34.6s`, exit `0`) | **PASSED** |
| Frontend Production Build (`npm run build`) | Successful (`51.74 kB` entry) | Successful (`51.74 kB` entry, `15.36s`) | **PASSED** |
| Backend Pytest (`pytest -q`) | `415 passed, 4 warnings` | **`415 passed, 4 warnings`** (`99.83s`) | **PASSED** |

Confirmed working across tests: login/registration, protected routes & redirects, page refresh & session hydration, logout & cross-tab synchronization, dashboard navigation, and analysis/reports/notifications/admin workflows. *(Note: Firebase Google OAuth popup remains outside automated headless test scope.)*

## 5. Integrity & Unchanged Scope Confirmed

- `frontend/package.json` & `frontend/package-lock.json`: **Unchanged**
- Backend auth, API behavior, Firebase config, MongoDB schemas/config: **Unchanged**
- `BUG-6J12-02` (`backend/tests/test_reports.py`): **Unchanged**
- Git commits/pushes: **None performed**
- Active V1 artifact [serving_aligned_pipeline.joblib](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/artifacts/serving_aligned_pipeline.joblib): **Unchanged** (`1,532,733` bytes, SHA-256 `E0D04C5CD38A1B660CAB2147CA55058C35B2A16F206E2B9A957BC27F06DEBF55`); V2 shadow artifacts unchanged.

Stopped here for your review — **Phase 6J-14 is NOT marked accepted.**
