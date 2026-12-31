# Phase 6J-22 — Final Three Feature Verification Report

**Date:** 2026-12-30  
**Repository:** `D:\shnoor\Fake-Job-Scam-Detection`  
**Active Model:** `emscad-tfidf-v1.0` ([serving_aligned_pipeline.joblib](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/artifacts/serving_aligned_pipeline.joblib), SHA-256 `E0D04C5CD38A1B660CAB2147CA55058C35B2A16F206E2B9A957BC27F06DEBF55` — unchanged; V2 shadow inactive)  
**Secrets Handling:** No `.env` files, credentials, tokens, API keys, or personal data were read, logged, or included.

## Summary Status Table

| Feature | Status | Summary |
| --- | --- | --- |
| 1. Company Verification | **`PARTIALLY IMPLEMENTED`** | Rule-based company, website, domain, trusted ATS, and recruiter-email signals are complete and verified (`+0` unverified-evidence warnings, no fabricated verification). Official external company-registry, WHOIS, and live DNS ownership checks are not performed. |
| 2. Model Performance Evaluation | **`COMPLETE AND VERIFIED`** | Displays real saved held-out EMSCAD test metrics via `GET /api/admin/model-evaluation` (`metadata.json`). Added explicit disclosure in `AdminDashboardPage.jsx` covering EMSCAD's `2012–2014` origin and separation from synthetic benchmarks and inactive V2 shadow models. |
| 3. Responsive Design | **`COMPLETE AND VERIFIED`** | Verified at Desktop (`1440×900`), Tablet (`768×1024`), and Mobile (`390×844`) in Chromium via new Playwright suite `responsive.spec.js` (`6/6` passed, zero horizontal overflow, mobile sidebar drawer toggle verified). |

---

## 1. Company Verification — `PARTIALLY IMPLEMENTED`

Inspected [rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py).

### What Is Implemented & Verified
- **Company-name completeness ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L920-L945)):** Missing or very short company names (`< 3` characters) emit an `"Incomplete / Unverified Job Information"` notice strictly as unverified evidence (`+0` score penalty), never as confirmed fraud.
- **Organizational domain normalization ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L315)):** `_extract_org_domain()` handles subdomains and multi-part public suffixes safely so legitimate subdomains (e.g., `jobs.company.com` vs `company.com`) match the same organization.
- **Trusted ATS domain matching ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L116)):** `TRUSTED_ATS_DOMAINS` matches exact domains or legitimate subdomains (preventing lookalikes) and avoids mismatch penalties for recognized third-party recruiting platforms.
- **Domain mismatch checks ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L852-L883)):** Flags application links and job URLs whose organizational domain differs from the submitted company website and is not a trusted ATS.
- **Supporting URL metadata signals ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L85-L115), [#L310](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L310), [#L884-L895)):**
  - `URL_SHORTENERS` matched by exact domain or legitimate subdomain (`_is_shortener_host()`).
  - `SUSPICIOUS_TLDS` treated as supporting signals.
  - Punycode / IDN (`xn--`) detection (`_has_punycode_label()`) emits a low-severity verification warning standalone and only escalates when corroborated on the same URL (`_PUNYCODE_SUPPORTING_PENALTY = 20`).
  - Raw IP URLs, embedded userinfo credentials, and non-standard ports checked via metadata only (no external HTTP fetching).
- **Recruiter email checks ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L74)):** Distinguishes `FREE_EMAIL_DOMAINS` from corporate email domains matched against the company website.
- **Honest verification checklist ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L998-L1030)):** Reports `pass` / `warn` / `fail` for submitted metadata signals without claiming any company is officially registered or verified.

### Why Status Is `PARTIALLY IMPLEMENTED` (Honest Gap)
- The application **does not** query official government corporate registries, WHOIS domain-age/ownership records, or live DNS/TLS certificate chains, and **does not** fabricate verification results.
- This aligns with the Phase 6J-22 requirement not to claim official verification or add paid external APIs without a genuine requirement. No speculative company-verification code was added.

---

## 2. Model Performance Evaluation — `COMPLETE AND VERIFIED`

Inspected [admin_service.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/admin_service.py#L535-L586), [metadata.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/artifacts/metadata.json), and [AdminDashboardPage.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/pages/AdminDashboardPage.jsx#L1440-L1475).

### Verified Live Artifact Values (`serving_aligned_model`)
- **Model Version / Name:** `emscad-tfidf-v1.0` · `logistic_regression`
- **Dataset:** `job_postings_train.csv` (splits: train `7,860`, validation `1,573`, test `1,572` — `1,501` genuine, `71` fraudulent)
- **Input Columns:** `title`, `salary_range`, `description`
- **Validation Threshold:** `0.69`
- **Held-Out Test Metrics:**
  - Accuracy: **`97.0%`** (`0.9701`)
  - Precision (Fraud): **`80.0%`** (`0.8`) · PR-AUC: **`0.6606`**
  - Recall (Fraud): **`45.1%`** (`0.4507`) · ROC-AUC: **`0.9404`**
  - F1 (Fraud): **`57.7%`** (`0.5766`) · Macro F1: **`78.1%`** (`0.7805`)
  - Binary Confusion Matrix (`n = 1,572`): `TP = 32`, `FN = 39`, `FP = 8`, `TN = 1,493`
- **Primary Offline Reference (`primary_model` in `metadata.json`):** `job_scam_pipeline.joblib` (`linear_svc_calibrated`, threshold `0.65`, Precision `0.9149`, Recall `0.6056`, F1 `0.7288`, ROC-AUC `0.9815`) — kept separate from the active serving model.

### Confirmed Gap Closed
- Updated [AdminDashboardPage.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/pages/AdminDashboardPage.jsx#L1457-L1463) (1 sentence added to the Model Evaluation footer) to explicitly disclose:
  > *"Historical dataset limitation: EMSCAD originates from 2012–2014; synthetic diagnostic benchmarks and experimental V2 shadow models are kept separate and are not included here."*
- Verified visible in the rendered Admin Model Evaluation tab across all 3 viewports in [responsive.spec.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/tests/e2e/responsive.spec.js#L92-L94).

---

## 3. Responsive Design — `COMPLETE AND VERIFIED`

Created Playwright viewport suite [responsive.spec.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/tests/e2e/responsive.spec.js).

### Viewports & Routes Tested in Real Chromium
- **Desktop:** `1440×900`
- **Tablet:** `768×1024`
- **Mobile:** `390×844`
- **Public routes:** `/`, `/login`, `/register`, `/forgot-password`, `/reset-password`
- **Authenticated user routes:** `/dashboard`, `/analyze`, `/history`, `/reports`, `/notifications`, `/profile`
- **Admin routes:** `/admin` (Overview tab) and `/admin` (Model Evaluation tab)
- **Assertions:**
  - `document.documentElement.scrollWidth <= window.innerWidth + 1` (zero horizontal overflow on every tested route and viewport).
  - Mobile sidebar navigation toggle button opens cleanly and reveals navigation links (`Dashboard`, `Sign Out`).
  - Admin Model Evaluation tab displays the `2012–2014` historical dataset limitation disclosure.
- **Note on `/results/:id`:** `/results/:id` was not navigated directly inside `responsive.spec.js`; it remains covered functionally in the Phase 6J-12/6J-21 live E2E suite ([analysis.spec.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/tests/e2e/analysis.spec.js)).

### Test Fix During Verification
- Initial mobile (`390×844`) run passed `5/6` and failed only because the test clicked `Sign Out` while the mobile sidebar drawer was collapsed. Updating the test to open the mobile navigation menu button first resolved it (`6/6 passed, 24.6s`).

---

## 4. Files Changed in Phase 6J-22

| Action | File | Purpose |
| --- | --- | --- |
| Modified | [AdminDashboardPage.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/pages/AdminDashboardPage.jsx#L1457-L1463) | Added 1-sentence EMSCAD `2012–2014` and synthetic/V2 separation disclosure |
| Created | [responsive.spec.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/tests/e2e/responsive.spec.js) | Automated Desktop, Tablet, and Mobile responsive overflow + mobile drawer suite |
| Created | [phase6j22_final_three_features_report.md](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/reports/phase6j22_final_three_features_report.md) | This verification report |
| Created | [phase6j22_final_three_features_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/reports/phase6j22_final_three_features_report.json) | Machine-readable verification summary |

---

## 5. Regression & Build Verification vs Phase 6J-21 Baseline

| Suite | Baseline (6J-21) | Phase 6J-22 Result | Status |
| --- | --- | --- | --- |
| Targeted Backend (`test_rules_engine.py`, `test_admin.py`, `test_analyses.py`) | — | **`97 passed`** (`23.22s`) | **PASSED** |
| Full Backend Pytest (`pytest -q`) | `422 passed` | **`422 passed, 4 warnings`** (`72.26s`) | **PASSED** |
| Frontend Vitest (`npm run test`) | `37 passed` | **`37 passed`** (`5/5` files, `11.15s`) | **PASSED** |
| Playwright Live E2E (`run_phase6j12.ps1`) | `13 passed` | **`13 passed`** (`21.3s`) | **PASSED** |
| Playwright Responsive (`responsive.spec.js`) | — | **`6 passed`** (`24.6s`) | **PASSED** |
| Playwright Smoke (`smoke.spec.js` vs rebuilt `dist/`) | `3 passed, 3 skipped` | **`3 passed, 3 skipped`** (`2.7s`) | **PASSED** |
| Frontend Production Build (`npm run build`) | PASSED | **PASSED** (`8.00s`, `AdminDashboardPage` `43.80 kB`, `index-zdpI003y.js` `51.82 kB`) | **PASSED** |
| Dependency Security (`npm audit --json`) | `0 vulnerabilities` | **`0 vulnerabilities`** (`427` deps) | **PASSED** |

---

## 6. Integrity Confirmation & Remaining Limitations

- **Active V1 ML artifact unchanged:** [serving_aligned_pipeline.joblib](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/artifacts/serving_aligned_pipeline.joblib) SHA-256 confirmed **`E0D04C5CD38A1B660CAB2147CA55058C35B2A16F206E2B9A957BC27F06DEBF55`**.
- **V2 shadow artifacts:** Untouched and inactive.
- **No external deployments, Git commits, or pushes performed.**
- **Remaining honest limitations:**
  1. Company verification is metadata/heuristic-based only; no official corporate registry, WHOIS, or live DNS ownership lookup is performed.
  2. Serving ML evaluation reflects historical EMSCAD (`2012–2014`) data; real-world modern job-scam performance requires independently sourced, verified modern data.
  3. `/results/:id` was not directly visited inside `responsive.spec.js` (covered functionally in live E2E).
  4. External live integrations (isolated Atlas test DB, live Firebase token exchange, live SMTP mailbox) remain documented as blocked from Phase 6J-19 when credentials/isolated environments are unavailable.
