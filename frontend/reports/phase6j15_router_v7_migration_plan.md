# Phase 6J-15 — React Router v7 Migration Planning & Compatibility Audit

**Date:** 2026-12-30  
**Scope:** Audit & Planning Only — zero installs, zero code/package/config edits, zero backend/ML changes.  
**Recommendation:** **`GO`** *(controlled two-step migration to `react-router-dom@^7.18.8` in a dedicated next milestone)*

## 1. Compatibility Matrix (Verified Against Registry & Local Environment)

| Requirement | Current / Installed | React Router `7.18.8` Requirement | Status |
| --- | --- | --- | --- |
| Node.js | `v22.20.0` (npm `10.9.3`) | `>=20.0.0` | **Compatible** |
| React / React-DOM | `^18.3.1` | `react >= 18`, `react-dom >= 18`, `@types/react >= 18` | **Compatible** |
| Vite | `^6.0.5` (`6.4.6` resolved) | Declarative `BrowserRouter` SPA (no RR Vite plugin needed) | **Compatible** |
| Firebase peer dep | `firebase@13.5.1` → `@firebase/crashlytics@0.2.1` | `react-router-dom >= 6.0.0` | **Compatible** *(keep `react-router-dom` installed)* |
| `React.lazy()` placement | All `13` declarations at module scope in [App.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/App.jsx#L10-L22) | Module scope required for `v7_startTransition` | **Compatible** |
| Multi-segment splats & relative links | `0` multi-segment splats (`path="*"` fallback only); `0` relative `to="..."` targets | Affects `v7_relativeSplatPath` | **Compatible** |
| SSR / Data-Router APIs | None (`0` loaders, actions, `redirect()`, `deserializeErrors()`) | N/A | **No breaking impact** |
| `react-router` transitive deps | `@remix-run/*` in v6 | `cookie@^1.0.1`, `set-cookie-parser@^2.6.0` (no `@remix-run/*`) | **Update `vite.config.js` chunk rule** |

## 2. Current Routing Architecture

- **Router:** `BrowserRouter` wrapping `RouteErrorBoundary` + `Suspense` + `Routes` in [App.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/App.jsx).
- **Routes (`13` + `*` fallback):**
  - Public: `/`, `/login`, `/register`, `/forgot-password`, `/reset-password`
  - Protected user: `/dashboard`, `/analyze`, `/results/:id`, `/history`, `/reports`, `/notifications`, `/profile`
  - Protected admin: `/admin` (`requireAdmin` + server-side `checkAdminAccess()`)
  - Fallback: `<Route path="*" element={<Navigate to="/" replace />} />`
- **Usage footprint:** `14` source files and `3` test files import `react-router-dom` (`73` total navigation/hook call sites). APIs used: `BrowserRouter`, `MemoryRouter`, `Routes`, `Route`, `Navigate`, `Link`, `NavLink`, `useNavigate`, `useLocation`, `useParams`, `useSearchParams`.

## 3. Security Benefit

Upgrading to `react-router-dom@^7.18.8` (which installs `react-router@7.18.8`) resolves all **4** advisories currently flagged by `npm audit`:

- `GHSA-wrjc-x8rr-h8h6` (moderate, CWE-601, patched `>=7.18.0`)
- `GHSA-337j-9hxr-rhxg` (moderate, CWE-470, CVSS 6.1, patched `>=7.18.0`)
- `GHSA-7m2v-44vx-v55w` (moderate, CWE-601, patched `>=7.18.3`)
- `GHSA-x8j4-g9rr-8j87` (high, CWE-400/1333, patched `>=7.18.3`)

## 4. Risks & Required Targeted Changes

1. **`v7_startTransition` & tests:** Wraps navigation updates in `React.startTransition`. Low risk because all `13` `React.lazy()` declarations are already hoisted at module scope, and tests can verify async redirects immediately.
2. **`v7_relativeSplatPath`:** Zero risk — no multi-segment splat routes and no relative `<Link to="...">` targets exist.
3. **Dynamic login redirect ([LoginPage.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/pages/LoginPage.jsx#L34-L51)):** Currently passes `location.state?.from` to `navigate(intendedPath, { replace: true })`. Add a strict internal-path allowlist (`['/dashboard', '/analyze', '/history', '/reports', '/notifications', '/profile', '/admin']` or `/^\/results\/[A-Za-z0-9_-]+$/`) rejecting backslashes, `//`, and control characters.
4. **Vite `manualChunks` ([vite.config.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/vite.config.js#L17-L23)):** Remove stale `node_modules/@remix-run/` matcher once on v7; keep `node_modules/react-router-dom/` and `node_modules/react-router/` in `react-vendor`.
5. **Firebase peer dependency:** Retain `react-router-dom` as a direct dependency so `@firebase/crashlytics@0.2.1` (`>= 6.0.0`) remains satisfied without peer conflicts.

## 5. Recommended Migration Sequence

1. **Flag prep on v6.30.6:** Enable `future={{ v7_startTransition: true, v7_relativeSplatPath: true }}` on `BrowserRouter` (and test `MemoryRouter`s); verify all `31` Vitest tests pass without v7 warnings.
2. **Redirect hardening:** Add internal-path allowlist helper to `LoginPage.jsx` `redirectAfterAuth()` with unit coverage.
3. **Package upgrade:** Run `npm install react-router-dom@^7.18.8` (no `--force`); confirm `npm ls react-router react-router-dom` dedupes cleanly and `npm audit` reports **`0` vulnerabilities**.
4. **Config cleanup:** Remove v6-only `future` flags if unnecessary on v7 and remove `node_modules/@remix-run/` from `vite.config.js`.
5. **Full regression verification:**
   - Vitest (`npm run test` — baseline `31` + redirect allowlist tests)
   - Playwright Phase 6J-11 `smoke.spec.js` (confirm lazy chunk separation intact)
   - Playwright Phase 6J-12 live E2E (`12/12`, covering auth, hydration, logout sync, protected/admin routes, analysis, reports, notifications, profile, timeouts)
   - Production build (`npm run build`, verify `react-vendor`, `firebase-vendor`, `charts-vendor` chunks)
   - Backend Pytest (`415` passed)

## 6. Rollback Procedure

1. Restore `frontend/package.json` and `frontend/package-lock.json` to `react-router-dom@^6.30.6`.
2. Revert `frontend/src/App.jsx`, `frontend/src/pages/LoginPage.jsx` (optional), and `frontend/vite.config.js`.
3. Run `npm ci` inside `frontend/` and re-verify Vitest (`31`), Playwright (`3` smoke + `12` live E2E), `vite build`, and backend pytest (`415`).

## 7. Why `GO` Is Recommended

Every technical prerequisite is already satisfied (Node `22.20.0`, React `18.3.1`, Vite `6.4.6`, Firebase peer `>=6.0.0`, hoisted `React.lazy()`, zero data-router/SSR APIs, zero multi-segment splats), the code surface is small and clean, and upgrading eliminates all `2` reported dependency vulnerabilities (`1 high, 1 moderate`) with low migration risk and a trivial rollback path.

## 8. Integrity Confirmation

- `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/*`, `backend/*`, Firebase/MongoDB configs, ML artifacts ([serving_aligned_pipeline.joblib](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/artifacts/serving_aligned_pipeline.joblib) SHA-256 `E0D04C5CD38A1B660CAB2147CA55058C35B2A16F206E2B9A957BC27F06DEBF55`), and Git history: **unchanged**.

Stopped here after audit and report generation — migration has **not** been started.
