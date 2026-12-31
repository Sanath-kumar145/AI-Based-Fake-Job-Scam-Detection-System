# JobShield AI — Phase 6E: V2 Data Expansion & Calibration Readiness Plan

> **Document Type:** Design and Audit Only (No Implementation)  
> **Prepared:** `2026-12-30`  
> **Current Active Model:** `emscad-tfidf-v1.0` (`backend/ml/artifacts/serving_aligned_pipeline.joblib`, uncalibrated balanced Logistic Regression)  
> **Status:** Production code, datasets, artifacts, thresholds, weights, database schemas, and API contracts were **not** modified. No external datasets were downloaded and no user report contents were accessed.

---

## 1. Executive Summary

Phases 6A through 6D-3 established that JobShield AI's active `v1.0` ML model has three primary limitations:

1. **Modern scam blind spot (dataset limitation):** EMSCAD (`2012–2014`) contains `0` fraudulent examples mentioning `telegram`, `whatsapp`, `crypto`, `bitcoin`, `usdt`, `gift card`, `zelle`, or `cashier check`, and exhibits clerical/admin role bias (`AD-01`, `AD-02` false positives with `rules=5`, `ML=72–84`).
2. **Severe probability miscalibration (model limitation):** Balanced Logistic Regression inflates mean predicted probability to **`0.1277`** (~2.8× the true **`0.0454`** prevalence; `ECE-10 = 0.0837`).
3. **Near-duplicate leakage & single-split variance (evaluation limitation):** Moving from exact `serving_hash` to dual-gate grouping (`token_cosine >= 0.95 AND word_jaccard >= 0.75`) lowered 5-fold Group-CV `PR-AUC` from `0.7311 ± 0.0271` to **`0.6599 ± 0.0511`**.

**Core findings of this readiness plan:**
- **Architecture baseline for V2:** **Candidate B (`B_lr_balanced_sigmoid`)** — text-only `serving_text` TF-IDF + sigmoid/Platt calibration — cuts `ECE-10` by **89%** (`0.0837 → 0.0088`), `Brier` by **30%** (`0.0348 → 0.0243`), and `LogLoss` by **36%** (`0.1542 → 0.0988`) with full API compatibility. Candidate D (12 structured features) showed flat/lower `PR-AUC` (`0.6586`) and worse calibration/modern-scam generalization. Candidate C (`company_name`) is **blocked** because `company_name` does not exist in EMSCAD.
- **Data expansion conclusion:** Adding more 2012–2014 EMSCAD rows (~5,880 remaining records) can reduce split variance marginally but **cannot** close the modern-scam gap. Sustainable modern recall requires **first-party privacy-safe human-verified feedback** plus rigorously audited external modern datasets (once licensing/provenance is verified).
- **Integration readiness blocker:** Candidate B cannot drop directly into `serving_aligned_pipeline.joblib` without (a) **remapping advisory and floor thresholds** to the calibrated probability scale strictly via validation CV, and (b) **updating `_extract_top_contributing_terms()`** in `ml_service.py` to traverse `CalibratedClassifierCV.calibrated_classifiers_[i].estimator`.

---

## 2. Existing Dataset Audit (`job_postings_train.csv`)

### 2.1 Size, Distribution & Schema Coverage

Verified via `ml.training.train._prepare_dataset()` and raw CSV inspection:
- **Raw rows:** `12,000` (`18` columns: `id, title, location, department, salary_range, company_profile, description, requirements, benefits, telecommuting, has_company_logo, has_questions, employment_type, required_experience, required_education, industry, function, fraudulent`).
- **Deduplication:** `0` empty-text rows removed, `0` `full_hash` conflicting-label rows removed, `995` exact `full_hash` duplicates removed → **`11,005` deduplicated rows** (`500` fraudulent = **`4.54%`**, `10,505` genuine = `95.46%`).
- **Missing-value rates (post `full_hash` dedup):**
  - Low missingness: `title` (`0.0%`), `description` (`0.02%` empty), `location` (`2.0%`), `requirements` (`14.4%`), `company_profile` (`19.0%`), `employment_type` (`20.0%`).
  - Moderate/high missingness: `industry` (`28.2%`), `function` (`33.6%`), `required_experience` (`37.2%`), `benefits` (`41.3%`), `required_education` (`46.5%`), `department` (`61.5%`), **`salary_range` (`82.7%` missing)**.
  - **Missing from CSV entirely:** `company_name`, `website`, `contact_email`, `application_link`, `job_url`.
  - **Excluded intentionally from serving model:** `id` (surrogate key) and binary missingness flags (`telecommuting`, `has_company_logo`, `has_questions`) not supplied by `POST /api/analyses`.

### 2.2 Preprocessing, Splits & Dual-Gate Grouping Limitations

- **Preprocessing (`backend/ml/training/preprocess.py`):** HTML unescaping/stripping, placeholder normalization (`#URL_...#`, `#EMAIL_...#`, `#PHONE_...#` + live URLs/emails → `__url__`, `__email__`, `__phone__`), lowercasing, whitespace collapse. Shared identically between training and `ml_service.py`.
- **Current V1 split (`train.py:_make_splits`):** Two-stage `StratifiedGroupKFold(n_splits=7 / 6, random_state=42)` grouped by SHA-256 `serving_hash` (`10,864` unique groups): `train=7,860 (357 fraud, 4.54%)`, `val=1,573 (72 fraud, 4.58%)`, `test=1,572 (71 fraud, 4.52%)`.
- **Confirmed Phase 6D-1 / 6D-2 grouping findings:**
  - `377` dual-gate near-duplicate groups crossed the original `v1.0` split (`293` val rows / `6` fraud and `243` test rows / `6` fraud matched a row in `train`).
  - Dual-gate grouping (`serving_hash` + `alnum_norm` + `token_cosine >= 0.95 AND word_jaccard >= 0.75`) with `MAX_GROUP_SIZE=50` produced **`9,393` groups** (`762` multi-row, `0` groups `> 50`).
  - **Limitation:** `1,326` edges were blocked by `MAX_GROUP_SIZE=50` inside the largest recurring employer cluster (~`94` rows uncapped), meaning a small subset of siblings can still cross folds.
  - **Conflicting-label groups:** `3` groups kept (`size=6: 5g/1f`, `size=6: 5g/1f`, `size=2: 1g/1f`) — must be manually audited before V2 training.

### 2.3 Modern Scam Coverage Gaps in EMSCAD

Across all `11,005` deduplicated EMSCAD rows:
- `telegram`: `0` fraud / `0` genuine
- `whatsapp`: `0` fraud / **`21` genuine** (inverted vs. modern scams)
- `crypto`: `0` fraud / `7` genuine; `bitcoin`: `0` fraud / `8` genuine; `usdt`: `0` / `0`
- `gift card`: `0` fraud / `2` genuine; `zelle`: `0` / `0`; `cashier check`: `0` / `0`
- `wire transfer`: `0` fraud / **`26` genuine** (inverted)
- `registration fee`: `1` fraud / `0` genuine; `training fee`: `0` / `0`
- `upi`: `1` fraud / `24` genuine (consistent with substring noise)

### 2.4 Assessment of the Remaining ~5,880 EMSCAD Records

The full public EMSCAD release holds `17,880` rows (`866` fraud, `4.84%`). Our local `job_postings_train.csv` contains `12,000` rows (~`67%`), leaving **`~5,880` uningested rows** (~`300+` raw fraud rows before deduplication).
- **Safe to expand?** **Conditionally yes — for variance reduction only, NOT for modern scam coverage.**
  - Any expansion must be deduplicated against the existing `12,000` rows using `full_hash`, `serving_hash`, and dual-gate grouping **before** splitting.
  - Verify whether the remaining `~5,880` rows originate from the same Kaggle release and share identical schema/preprocessing.
  - Hold out an **unchanged EMSCAD V1 regression benchmark** so V2 comparisons remain apples-to-apples.
  - **Expected impact:** Tighter CV confidence intervals (more positive folds), *no* improvement on WhatsApp/Telegram/crypto/UPI scams or 2020s clerical-role distribution shifts.

---

## 3. External Dataset Comparison *(No Datasets Downloaded)*

> **Rights Verification Warning:** Displayed platform licenses (e.g., Kaggle/Hugging Face dataset cards) do **not** automatically guarantee clearance for every underlying scraped job posting, trademark, or third-party text snippet. Legal/licensing provenance must be verified before any commercial or production training use.

| Candidate | Source & Displayed License | Real vs. Synthetic | EMSCAD Overlap | Label Reliability | Available Fields & Size | PII / Privacy Concerns | Recommended Role |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **1. Full EMSCAD release** | Univ. of Aegean / Kaggle — `CC0: Public Domain` *(verify original terms for underlying job ads)* | Real (2012–2014 job board listings) | **100% superset** of current `12,000` rows (`~5,880` extra) | High (manual annotation, though `3` near-dup label conflicts found) | `17,880` rows, `18` cols (`866` fraud, `4.8%`); no `company_name` / URLs / emails | Historical ads use `#URL_...#`, `#EMAIL_...#`, `#PHONE_...#` placeholders; still verify residual names/addresses | **Training & CV variance reduction** *(after strict dedup; historical benchmark only)* |
| **2. `difraud/difraud` (`job_scams` subset)** | Hugging Face / ACL — `MIT` *(multi-domain wrapper license; underlying job subset inherits EMSCAD provenance)* | Real (cleaned EMSCAD subset) | **Severe / Redundant** — derived from EMSCAD | Same as EMSCAD | `14,295` cleaned (`599` fraud, `4.2%`) | Same as EMSCAD; re-check any unmasked text | **Do NOT merge** with EMSCAD (duplicates existing data); reference benchmark only |
| **3. `agnialf/Internship-Job-Scam-Dataset`** | Hugging Face / Kaggle — `Apache 2.0` *(verify provenance & whether records are scraped or LLM-generated)* | **Unverified** (mixed/potentially synthetic — requires manual audit) | Expected low (targets internship/VA/pay-to-work scams) | **Unverified** — needs schema, labeling rubric, and sample quality audit | `1,000` rows (`is_fraudulent`, structured indicators + text) | Verify no real recruiter phones, emails, names, or IDs remain | **Hold for audit / candidate diagnostic benchmark** *(do not train on blindly)* |
| **4. Kaggle *Fake vs Real Job Postings (Synthetic NLP)*** | Kaggle — `MIT` *(creator's synthetic generation license)* | **Synthetic** | None (generated independently) | Synthetic rule/template labels — **high risk of circularity** if scored alongside rules engine | `3,000` rows, `25` cols (`is_fake`, includes metadata fields) | Low (synthetic), still scan for accidental real domains/emails | **Diagnostic testing only** — **never** use as real-world validation/test ground truth |

---

## 4. First-Party Verified Feedback Design *(Design Only — Zero DB Changes)*

### 4.1 Existing Structures Inspected (Read-Only)

From [report_model.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/models/report_model.py), [report_service.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/report_service.py), and [report_routes.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/routes/report_routes.py):
- Collection: `reports` with snapshotted job fields (`job_title`, `company_name`, `job_description`, `job_url`, `risk_score`), user reporter metadata (`user_id`, `reported_by`, `reporter_email` — **PII!**), submission context (`reason`, `details`), and admin triage fields (`status`, `admin_notes`, `reviewed_by`, `reviewed_at`).
- Valid statuses (Title Case): **`Pending`**, **`Reviewed`**, **`Confirmed Scam`**, **`Dismissed`**.
- **Strength:** Reports already snapshot job details independently of protected user `analyses`, isolating admin review from user analysis access.
- **Gap:** Reports do **not** currently snapshot `website`, `contact_email`, `salary_range`, `application_link`, `ml_probability`, `model_version`, or explicit user ML-training consent.

### 4.2 Candidate Eligibility & Label Policy

| Report Status | Eligibility | Treatment |
| --- | --- | --- |
| **`Confirmed Scam`** | Eligible candidate (`label = 1`) | Require non-empty `job_description` (or `job_url` for metadata-only slices), completed PII redaction, and **secondary human verification** (or independent confirmation criterion) before promotion to training |
| **`Dismissed`** | Eligible **only with caution** (`label = 0`) | Distinguish *"legitimate job posting"* from *"insufficient evidence to confirm scam"*! **Do not** treat *"insufficient evidence"* dismissals as verified genuine postings (prevents label noise). Require an explicit future review subtype (e.g., `verified_legitimate` vs. `inconclusive`). |
| **`Pending`** | **Excluded** | Never enter training, validation, or test sets |
| **`Reviewed`** | **Excluded** | Intermediate/non-final triage state — exclude until finalized |

### 4.3 Privacy, Redaction, Consent & Retention

1. **Zero reporter PII in ML datasets:** Never export `user_id`, `reported_by`, `reporter_email`, `analysis_id`, `reviewed_by`, IP addresses, or free-text `details`/`admin_notes` (which may cite personal contacts or user identities).
2. **Mandatory automated + manual PII redaction pipeline** (offline, before dataset freezing):
   - Strip/replace emails (`__email__`), phone numbers (`__phone__`), URLs with query tokens (`__url__` / normalized domain-only metadata), crypto wallet addresses (`__wallet__`), social handles (`@handle`, `t.me/...`, `wa.me/...` → `__handle__`), bank/SSN/ID patterns (`__redacted_id__`), and human reviewer/candidate names.
   - Run automated regex audit + manual spot-check verifying **0** unredacted PII patterns before versioning.
3. **Consent & governance:**
   - Add an **explicit opt-in / notice policy** (privacy policy update + user terms review) covering anonymized ML quality improvement *before* exporting any real user submissions.
   - Honor user deletion / opt-out requests by propagating removals into future dataset versions (rebuild snapshots cleanly from eligible consented records).
4. **Retention:** Keep frozen ML snapshot archives separate from live MongoDB with documented retention TTL, restricted read-only access, and **never** commit dataset snapshots to Git.

### 4.4 Deduplication, Verification & Versioning

- **Deduplication:** Apply `full_hash` + `alnum_norm` + dual-gate grouping (`token_cosine >= 0.95 AND word_jaccard >= 0.75`) across **combined** EMSCAD + first-party records so repeated user reports of the same viral scam stay inside a **single group/fold** (no train/test leakage!).
- **Disagreement resolution:** When two admins or two reports on the same near-duplicate group disagree (`0` vs `1`), quarantine the group in a `needs_adjudication` queue requiring tie-break review by a lead reviewer; record rationale outside the model features.
- **Dataset versioning & audit trail:** Version each immutable snapshot (e.g., `dataset_v2.0.0`, SHA-256 checksum, source composition counts, redaction tool version, schema version, split seed, reviewer sign-off log, and `excluded_pending` / `excluded_inconclusive` counts).

---

## 5. Modern Scam Category Taxonomy

> **Labeling Principle:** A **single keyword or unusual job condition** (e.g., remote work, urgency, missing salary, Telegram mention in a disclaimer, or cryptocurrency engineering role) is **never** automatic proof of fraud. Labelers must evaluate **corroborating evidence across text, payment requests, contact channels, and domain/metadata consistency**.

| # | Category | Key Evidence Fields | Positive (`1`) Labeling Guidance | Negative (`0`) Boundary Example |
| :-: | :--- | --- | --- | --- |
| 1 | **Fake recruitment agencies** | `company_name`, `website`, `contact_email`, `job_description`, `application_link` | Impersonates a known brand via lookalike/unrelated domain, free consumer email, vague role template, no verifiable agency identity | Legitimate staffing firm with matching corporate domain, verifiable ATS link (`greenhouse.io`/`lever.co`), and transparent client process |
| 2 | **Registration & application fee demands** | `job_description`, `contact_email`, `application_link` | Requires upfront candidate payment (registration, processing, activation, background check fee) before employment or onboarding | Explicit anti-scam disclaimer (`"no registration fee"`), or standard employer-paid background check |
| 3 | **Training & placement fee scams** | `job_description`, `salary_range`, `company_name` | Charges paid training fee/bond paired with `"guaranteed employment"` / placement promises and unverified entity | Legitimate paid onboarding, accredited university/bootcamp clearly labeled as **education** (not a job offer) |
| 4 | **Fake remote-work opportunities** | `job_title`, `salary_range`, `job_description`, `website` | High guaranteed daily/hourly pay for trivial `"no experience"` remote tasks (e.g., order clicking, ad rating, reshipping parcels) | Genuine remote engineering, support, admin, or data-entry role with realistic market pay and concrete responsibilities |
| 5 | **Messaging-app recruitment scams** | `job_description`, `contact_email`, `job_url` | Directs applicants to WhatsApp/Telegram/Signal for interviews/onboarding *bypassing* corporate ATS/email, especially with vague details or free email | Genuine employer warning `"never interview via WhatsApp/Telegram"`, or legitimate community manager role citing platform familiarity |
| 6 | **Cryptocurrency & payment-related job scams** | `job_description`, `salary_range`, `application_link` | Demands deposits in USDT/BTC/gift cards/wire transfer, cashier-check overpayment refunds, or `"crypto wallet"` unlocking fees | Legitimate fintech/blockchain engineering role discussing cryptography/settlement systems with matching corporate domain |
| 7 | **Identity & document harvesting** | `job_description`, `contact_email`, `application_link` | Requests SSN, passport/ID photos, bank routing numbers, or OTPs prior to verified formal interview/offer via unsecured email/form | Legitimate role noting standard post-offer I-9/background verification handled through encrypted HR portal |
| 8 | **Fake interview & offer letters** | `job_description`, `contact_email`, `website`, `job_url` | Instant/text-only `"same day offer"` / `"no interview required"`, pressure deadlines, forged corporate headers with mismatched email/domain | Fast legitimate hiring for urgent retail/seasonal shifts with in-person/video interview and matching verified corporate domain |
| 9 | **Genuine jobs with unusual legitimate wording** *(hard negatives)* | All fields | — *(Target label `0`)* — Includes clerical/data-entry jobs, `"direct deposit"` payroll, payment disclaimers, startup roles omitting salary, valid Unicode/IDN domains, and ATS subdomain links | Collect explicitly as **hard negatives** to reduce EMSCAD clerical role bias and false-positive warnings |

---

## 6. Calibrated Hybrid Scoring Design (Candidate B — Design Only)

> **Status:** Design specification only. Existing V1 `ML_THRESHOLD=0.50`, `floor=0.69`, and `_HYBRID_WEIGHTS` in `analysis_service.py` remain **unchanged**.

### 6.1 Raw Balanced Output vs. Calibrated Output

| Property | Current V1 (`A_lr_balanced_raw`) | Planned V2 (`B_lr_balanced_sigmoid`) |
| --- | --- | --- |
| Model output meaning | Uncalibrated `class_weight="balanced"` score (mean **`0.1277`** vs. `0.0454` prevalence) | Platt/sigmoid-calibrated probability estimate **on EMSCAD-era distribution** (mean **`0.0453`** vs. `0.0454` prevalence, `ECE-10 = 0.0088`) |
| Score scale interpretation | `0.50` / `0.69` correspond to ~`60%` / `46%` recall | `0.20`–`0.25` correspond to ~`57%–62%` recall; `0.50` corresponds to ~`44%` recall (`86%` precision) |
| Risk label disclaimer | *"statistical model score, not a verified probability"* | Continue cautioning users: **in-domain calibrated estimate only**, not guaranteed real-world fraud probability under domain shift |

### 6.2 Probability-to-Risk-Score Mapping (Design Requirement)

Direct multiplication `round(p_cal * 100)` **cannot** be dropped into the existing hybrid formula unchanged because calibrated probabilities cluster near `0.01–0.40` (evidenced in Phase 6D-3 where `B_lr_balanced_sigmoid` under un-remapped `0.50`/`0.69` caused FNs to double from `3 → 6`!).

**Recommended mapping for V2 integration:**
- Store **both**:
  - `ml_probability`: the genuine calibrated probability $p_{\text{cal}} \in [0, 1]$ (rounded to 4 decimals).
  - `ml_score` (internal `0–100` risk-index component): mapped via a **piecewise-linear monotone anchor** defined strictly by **validation-CV thresholds** $(t_{\text{adv}}, t_{\text{floor}})$:
    - `[0, t_adv)` → `[0, 49]`
    - `[t_adv, t_floor)` → `[50, 68]`
    - `[t_floor, 1.0]` → `[69, 100]`
  - This preserves full separation between **statistical probability calibration** (`ml_probability`, verified by Brier/LogLoss/ECE) and **operational risk-index scaling** (`text_risk = max(ml_score, keyword_score)`), keeping the existing hybrid bands (`0–39` Genuine, `40–69` Suspicious, `70–100` High Risk) and corroboration cap (`rules_score < 40 → max 69`) intact!

### 6.3 Threshold Selection Protocol (Validation-Only)

- **Advisory threshold ($t_{\text{adv}}$):** Selected strictly on **validation folds** of the 5-fold `dual_gate_grouped` CV targeting a recall-oriented operating point (for reference in Phase 6D-3, `B_sigmoid@0.20` achieved `Rec=0.618, Prec=0.619, F1=0.617` — matching `A_raw@0.50`!).
- **Classification floor threshold ($t_{\text{floor}}$):** Selected strictly on **validation folds** maximizing F1 subject to precision/FPR guardrails (for reference, `B_sigmoid@0.25–0.50` spans `Prec=0.671–0.863, Rec=0.570–0.436` — exact values **must** be chosen on V2's expanded validation folds, **never** on the final held-out test set!).
- Store both `advisory_threshold` and `classification_floor_threshold` inside `metadata.json` so `ml_service.py` loads them dynamically from the active artifact metadata.

### 6.4 Compatibility, Missing Fields & Top-Term Explanation Fix

- **Rules & metadata compatibility:** `rules_engine.py` remains completely independent; `url_score`, `email_score`, `salary_score`, `contact_score`, `payment_bonus`, and the corroboration cap remain unchanged.
- **Missing-field behavior:** Identical to V1 (`source_type == "url"`, `< 25` cleaned chars, `ML_ENABLED=False`, or load/predict error → clean `rules-only` fallback with `ml_probability=None`).
- **Critical compatibility fix required in `ml_service.py`:**
  - Currently `_extract_top_contributing_terms()` checks `pipeline.named_steps.get("tfidf")` and `pipeline.named_steps.get("clf")`.
  - **`CalibratedClassifierCV` has NO `.named_steps`!** It wraps inner estimators inside `calibrated_classifiers_[i].estimator`.
  - **Planned V2 fix:** Inspect `pipeline.named_steps` first (preserving V1 compatibility); if absent and `hasattr(pipeline, "calibrated_classifiers_")`, aggregate normalized positive `data * coef` contributions across the inner estimators' `tfidf` + `clf` steps, returning the top 3 n-grams. Add unit tests verifying both V1 `Pipeline` and V2 `CalibratedClassifierCV` artifacts.
- **API backward compatibility:** **100% preserved.** Every response field (`risk_score`, `classification`, `confidence: null`, `ml_probability`, `analysis_engine`, `model_version`, `warnings`, `feature_breakdown`, `entities`) keeps its exact name and type. Add `calibration_method` only inside `metadata.json` (no breaking API schema changes).
- **Inference latency:** `CalibratedClassifierCV(cv=4)` averages 4 inner TF-IDF+LR estimators (~4× V1 cost, still a few milliseconds per request in CPU memory). Benchmark p95 latency during V2 verification.

---

## 7. Calibration Methodology Verification (`evaluate_v2_candidates.py`)

Inspected [evaluate_v2_candidates.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/evaluate_v2_candidates.py#L290-L629) line-by-line against every leakage requirement:

| Audit Question | Result | Evidence & Notes |
| --- | :---: | --- |
| **Do inner calibration splits receive group identifiers?** | **PASS** | Lines `515–520`: `StratifiedGroupKFold(n_splits=N_INNER_CAL_FOLDS, shuffle=True, random_state=RANDOM_STATE + fold_idx).split(texts_arr[tr], y[tr], groups[tr])`, passed directly as `cv=inner` to `CalibratedClassifierCV`. |
| **Can overlapping `group_id`s cross inner calibration folds?** | **PASS** *(with chaining caveat)* | Disjoint by `StratifiedGroupKFold` on `groups[tr]`. **Gap noted:** unlike outer folds (`assert set(groups[tr]).isdisjoint(set(groups[va]))` at line `512`), inner folds lack an explicit `assert`. Also, `MAX_GROUP_SIZE=50` blocked `1,326` edges in the largest cluster, so split siblings from that cluster may carry distinct `group_id`s. |
| **Is preprocessing fitted ONLY inside training folds?** | **PASS** | Both `_build_text_pipeline()` (`TfidfVectorizer`) and `_build_text_struct_pipeline()` (`ColumnTransformer` + `StandardScaler`) sit **inside** the `Pipeline` passed to `CalibratedClassifierCV`, so vectorizers, scalers, and classifiers refit strictly on each inner training split. **Minor hygiene note:** `build_dual_gate_groups()` fits an unsupervised TF-IDF vectorizer across all `11,005` texts (no target labels!) prior to splitting. |
| **Does outer validation/test data influence calibration?** | **PASS** | Outer CV fits `cal_b` / `cal_d` exclusively on `(tr, y[tr])`. Full-data fits (`full_b`, `full_d_cal`) are used solely on the separate 39 synthetic benchmark cases (0 overlap with EMSCAD). |
| **Are calibration metrics genuinely out-of-fold?** | **PASS** | `Brier`, `LogLoss`, `ECE-10`, and `mean_pred_prob` are computed strictly on held-out outer validation fold `va`, then aggregated (`mean ± std`). |

**Required methodological corrections before V2 training:**
1. Add explicit `assert set(groups[tr][itr]).isdisjoint(set(groups[tr][iva]))` checks inside the inner calibration loop.
2. Persist **per-bin reliability tables** (bin count, mean predicted probability, empirical fraud rate) alongside scalar `ECE-10` to detect sparse mid-range bins.
3. Log exact `chaining_blocked_merges` sensitivity (e.g., compare `MAX_GROUP_SIZE=50` vs. `100` vs. uncapped) so residual template exposure is quantified transparently.
4. Keep `full_data` benchmark scoring strictly for out-of-domain diagnostics — never mix with CV selection.
5. Note scikit-learn `1.10.0` deprecations (`solver="liblinear"`, `C` → `alpha`) and verify future sklearn compatibility before locking V2 dependencies.

---

## 8. V2 Acceptance Criteria *(No Invented Numeric Targets)*

Before replacing `emscad-tfidf-v1.0` in production, a V2 candidate must satisfy **all** gates below (specific numeric thresholds will be finalized **after** V2 training-data composition and class prevalence are locked, using Phase 6D-2/6D-3 `dual_gate_grouped` 5-fold CV as the reference baseline):

1. **Dual-gate grouped 5-fold CV:**
   - Match or improve upon V1 baseline (`A_lr_balanced_raw`: `PR-AUC 0.6599 ± 0.0511`, `ROC-AUC 0.9197 ± 0.0201`, `F1@0.50 0.6238 ± 0.0438`) without widening fold-to-fold variance excessively.
   - Verify inner- and outer-fold group disjointness via explicit assertions.
2. **Calibration reliability (out-of-fold & independent held-out set):**
   - Substantial reduction vs. V1 uncalibrated baseline (`Brier 0.0348`, `LogLoss 0.1542`, `ECE-10 0.0837`, `mean_pred 0.1277` vs. `0.0454` prevalence), backed by inspected reliability-bin counts (no hidden collapse in mid/high bins).
3. **Independent held-out evaluation (untouched until final gate):**
   - Evaluate **once** after all feature/model/calibration/threshold choices are locked on validation folds. Must contain zero overlap (exact or dual-gate) with training/validation.
4. **Expanded modern scam benchmark:**
   - Evaluate against an expanded version of the Phase 6B benchmark covering **all 9 taxonomy categories** (Section 5), including real anonymized held-out examples when available.
   - Must **not** regress on existing disclaimer/negation controls (`WT-05`, `PD-01`–`PD-04`), `direct deposit` (`AD-03`), incomplete postings (`IN-01`–`IN-04`), or corroborated `High Risk` scams (`HR-01`–`HR-04`).
5. **False-positive & false-negative error analysis:**
   - Quantify FP rate specifically on genuine clerical/admin/data-entry postings (target: meaningful reduction vs. V1 `AD-01`/`AD-02` bias) **without** causing unacceptable recall drops on real scams or disclaimer regressions.
   - Report per-category Precision/Recall/F1 across all taxonomy categories with adequate support.
6. **Operational & compatibility gates:**
   - **Inference latency:** Measure p50/p95 cold-load and warm-inference latency for `CalibratedClassifierCV` + piecewise mapping on representative lengths (up to `MAX_DESCRIPTION_LENGTH = 20,000`).
   - **Model explanations:** `_extract_top_contributing_terms()` verified to return meaningful terms for `CalibratedClassifierCV` (plus fallback unit tests).
   - **Regression suite:** Full backend Pytest suite (baseline **`326 passed`**) green, including rules-only fallback, API contract parity, and metadata loading tests.
   - **Rollback plan:** Retain `v1.0` artifact versioned alongside `v2.0` (`ML_MODEL_PATH` / `ML_METADATA_PATH` env-swappable) for instant rollback without code redeploy.

---

## 9. Risks & Dependencies

| Risk / Dependency | Impact | Mitigation |
| --- | --- | --- |
| **Insufficient modern scam data** | High — V2 calibrated on EMSCAD alone remains weak on Telegram/crypto/UPI scams | Prioritize privacy-safe first-party feedback & audited external data before training V2 |
| **Uncertain third-party dataset rights** | High — legal/compliance risk | Require provenance & license verification prior to downloading/ingesting external datasets |
| **Label noise in `"Dismissed"` reports** | Medium — degrades genuine class precision & calibration | Split future triage outcomes into `verified_legitimate` vs. `inconclusive`; exclude inconclusive |
| **PII leakage from user reports** | High — privacy/security breach | Zero export of reporter/admin IDs; mandatory automated + manual redaction before snapshot freeze |
| **Probability/hybrid score mismatch** | High — silent FN spike (seen in Phase 6D-3: `FN 3 → 6`) | Piecewise validation-mapped scaling (`ml_probability` kept distinct from `ml_score`) |
| **Chaining cap residual overlap** | Low–Medium — slight optimism in CV | Log cap sensitivity (`50` vs. `100` vs. uncapped) + explicit inner-fold disjointness asserts |
| **scikit-learn `1.10` deprecation drift** | Low — future upgrade breakage | Plan migration off `solver="liblinear"` / `C` during V2 training script work |

---

## 10. Recommended Implementation Sequence

1. **Phase 6F — Modern Data Governance & Audit (Prerequisites):**
   - Review/update user consent & privacy policy for anonymized report-feedback ML usage.
   - Audit licensing/provenance & sample quality of the remaining `~5,880` EMSCAD CC0 rows and `agnialf/Internship-Job-Scam-Dataset`.
   - Design redaction script + adjudication rubric for all 9 modern scam taxonomy categories.
2. **Phase 6G — V2 Evaluation Harness & Calibration Script Updates (Offline):**
   - Add explicit inner-fold disjointness assertions, per-bin reliability output, and expanded modern-scam benchmark cases (hard negatives + real anonymized slices).
   - Prototype piecewise calibrated `ml_probability → ml_score` mapping strictly on validation folds.
3. **Phase 6H — V2 Candidate Training & Gate Evaluation (Offline, Shadow Artifacts):**
   - Train `v2.0` **Candidate B (`sigmoid`-calibrated)** in a separate artifact path (`serving_aligned_pipeline_v2.joblib` + `metadata_v2.json`), keeping `v1.0` untouched.
   - Run full acceptance checklist (Section 8) including held-out test evaluated **once**, error analysis, latency, and explanation extraction tests.
4. **Phase 6I — Approved V2 Integration & Rollback Verification:**
   - Update `ml_service.py` to support `CalibratedClassifierCV` top-term extraction and metadata-driven piecewise threshold mapping (preserving `v1.0` compatibility).
   - Verify full regression suite + live shadow check before switching `ML_MODEL_PATH` / `ML_METADATA_PATH` with `v1.0` retained for instant rollback.

---

## 11. Files Inspected & Non-Modification Confirmation

### Files Inspected (Read-Only)
- [backend/ml/training/preprocess.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/training/preprocess.py)
- [backend/ml/training/train.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/training/train.py)
- [backend/ml/README.md](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/README.md)
- [backend/ml/artifacts/metadata.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/artifacts/metadata.json)
- [backend/ml/evaluation/evaluate_group_cv.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/evaluate_group_cv.py)
- [backend/ml/evaluation/group_cv_calibration_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/group_cv_calibration_report.json)
- [backend/ml/evaluation/evaluate_v2_candidates.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/evaluate_v2_candidates.py)
- [backend/ml/evaluation/v2_candidates_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/v2_candidates_report.json)
- [backend/ml/evaluation/hybrid_benchmark_cases.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/hybrid_benchmark_cases.json)
- [backend/app/services/ml_service.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/ml_service.py)
- [backend/app/services/analysis_service.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/analysis_service.py)
- [backend/app/services/rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py)
- [backend/app/models/report_model.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/models/report_model.py)
- [backend/app/services/report_service.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/report_service.py)
- [backend/app/routes/report_routes.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/routes/report_routes.py)

### Non-Modification Confirmation
Only `phase6e_v2_data_expansion_plan.md` and `phase6e_v2_data_expansion_plan.json` were created inside `backend/ml/evaluation/`. All production files, frontend files, API contracts, database schemas, original datasets, V1 thresholds/weights, model artifacts, and prior evaluation reports remain completely unchanged. No external datasets were downloaded, no live user reports were accessed, and no commits or pushes were performed.
