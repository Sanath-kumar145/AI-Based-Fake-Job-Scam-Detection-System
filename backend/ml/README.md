# JobShield AI — Machine Learning & NLP Pipeline

This directory contains the offline ML dataset location, shared text preprocessing, training script, evaluation reports, and saved model artifacts for **JobShield AI** (`model_version: emscad-tfidf-v1.0`, generated `2026-12-29T08:36:07.982223+00:00`).

> **Scope & Readiness Notice:** All ML outputs are **uncalibrated statistical model scores** trained on an EMSCAD dataset subset — **not** verified real-world fraud probabilities. End-to-end performance of the combined hybrid (ML + rules) pipeline has not yet been evaluated on a labeled benchmark. Do not treat this system as validated for autonomous production blocking.

---

## 1. Folder Structure & Saved Artifacts

- **`dataset/`** — Stores raw training CSV (`job_postings_train.csv`). Ignored by Git.
- **`training/`**
  - `preprocess.py` — Shared HTML stripping, placeholder normalization, and text builders reused identically during offline training and online Flask inference.
  - `train.py` — End-to-end offline training, validation comparison, threshold tuning, test evaluation, and artifact export.
- **`evaluation/`**
  - `evaluation_report.json` — Complete validation & test metrics and split metadata.
  - `evaluation_summary.md` — Human-readable evaluation report.
  - `top_features.json` — Top positive/negative Logistic Regression n-gram weights.
- **`artifacts/`** *(ignored by Git)*
  - `serving_aligned_pipeline.joblib` (~1.53 MB) — **ACTIVE API MODEL.** Trained on `title`, `salary_range`, and `description` to match the live `POST /api/analyses` text payload.
  - `job_scam_pipeline.joblib` (~2.49 MB) — **OFFLINE BENCHMARK ONLY.** Trained on all 6 `full_text` columns; **not** used in live API inference.
  - `metadata.json` (~3.0 KB) — Saved model version, TF-IDF config, validation-tuned thresholds, test metrics, split stats, and library versions (`scikit-learn 1.10.0`, `pandas 2.3.3`, `numpy 2.6.0`, `joblib 1.6.0`).

---

## 2. Dataset Description & Limitations

- **File:** `backend/ml/dataset/job_postings_train.csv` (EMSCAD subset, **12,000** raw rows, binary target `fraudulent` ∈ `{0: genuine, 1: fraudulent}`).
- **Excluded columns:** `id` (surrogate key) and unavailable binary flags (`telecommuting`, `has_company_logo`, `has_questions`).
- **Known dataset limitations:**
  - **Strong class imbalance:** Only **4.52%–4.58%** of deduplicated records are fraudulent (only **71–72** positive examples in validation/test splits), which increases metric variance.
  - **Domain shift / age:** EMSCAD predates modern job scams using Telegram, WhatsApp, cryptocurrency, and instant-payment rails.
  - **Dataset-specific artifacts:** `top_features.json` contains corpus-specific high-weight terms (e.g., `"subsea"`, `"offshore"`, `"accion"`, `"timejob"`).

---

## 3. Preprocessing & Duplicate Handling (`training/preprocess.py`)

Both offline training and live inference (`app/services/ml_service.py`) import `clean_text()` and `build_combined_text()` directly from `ml.training.preprocess` to prevent train/serving drift:

1. Safely converts `None` / `NaN` values to empty strings.
2. Unescapes HTML entities and strips HTML tags (`<[^>]+>`).
3. Normalizes EMSCAD placeholders (`#URL_...#`, `#EMAIL_...#`, `#PHONE_...#`) and live URLs/emails to shared tokens (`__url__`, `__email__`, `__phone__`).
4. Lowercases text and collapses repeated whitespace.

**Dataset cleaning results (`metadata.json`):**
- Raw rows: **12,000**
- Empty-text rows removed: **0**
- Conflicting-label rows removed: **0**
- Duplicate `full_text` rows removed (kept first): **995**
- Deduplicated rows remaining: **11,005** (**10,864** unique `serving_text` groups)

---

## 4. Leakage-Aware Split Strategy

`train.py` uses two-stage `StratifiedGroupKFold` (`random_state=42`):
- **Outer split:** `n_splits=7` (dev vs. untouched final test).
- **Inner split:** `n_splits=6` (train vs. validation).
- **Grouping:** Grouped by SHA-256 `serving_hash` (normalized `title + salary_range + description`). Explicit assertions confirm **0 overlapping `serving_hash` and 0 overlapping `full_hash`** across train, validation, and test splits.
- Thresholds are tuned strictly on **validation** data; the **test** set is evaluated once at the end.

| Split | Total | Genuine (0) | Fraudulent (1) | Fraud % |
| --- | ---: | ---: | ---: | ---: |
| `train` | 7,860 | 7,503 | 357 | 4.54% |
| `validation` | 1,573 | 1,501 | 72 | 4.58% |
| `test` | 1,572 | 1,501 | 71 | 4.52% |

---

## 5. Feature Extraction & Models

### TF-IDF Vectorizer (shared across candidates)
- `ngram_range`: `(1, 2)`
- `max_features`: `30000`
- `min_df`: `2`
- `max_df`: `0.95`
- `sublinear_tf`: `true`
- `strip_accents`: `"unicode"`
- `stop_words`: `"english"`
- `token_pattern`: `(?u)\b[a-zA-Z0-9_]{2,}\b`

### Candidate Models Compared
1. **`logistic_regression` (Active Serving Model — `serving_aligned_pipeline.joblib`):**
   - Inputs: `title`, `salary_range`, `description` (matches live `POST /api/analyses`).
   - Parameters: `class_weight="balanced"`, `C=2.0`, `solver="liblinear"`, `max_iter=2000`, `random_state=42`.
2. **`linear_svc_calibrated` (Offline Benchmark — `job_scam_pipeline.joblib`):**
   - Inputs: `full_text` (`title`, `company_profile`, `description`, `requirements`, `benefits`, `salary_range`).
   - Parameters: `CalibratedClassifierCV(LinearSVC(class_weight="balanced", C=0.5, random_state=42), cv=5, method="sigmoid")`.
3. **`complement_nb` (Candidate baseline, not selected):**
   - Parameters: `ComplementNB(alpha=0.5)`.

**Selection criterion:** Validation PR-AUC, tie-broken by validation fraudulent-class F1, then recall (never accuracy alone).

---

## 6. Evaluation Results

### Validation Comparison (Validation-Tuned Thresholds)

| Feature Set | Model | Threshold | Precision (Fraud) | Recall (Fraud) | F1 (Fraud) | Macro F1 | PR-AUC | ROC-AUC | Accuracy* |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `full_text` | `logistic_regression` | 0.53 | 0.8493 | 0.8611 | 0.8552 | 0.9241 | 0.8908 | 0.9854 | 0.9866 |
| `full_text` | `linear_svc_calibrated` | 0.65 | 0.9661 | 0.7917 | 0.8702 | 0.9323 | 0.9010 | 0.9865 | 0.9892 |
| `full_text` | `complement_nb` | 0.39 | 0.3814 | 0.5139 | 0.4379 | 0.7030 | 0.4825 | 0.9179 | 0.9396 |
| `serving_aligned` | `logistic_regression` | 0.69 | 0.8980 | 0.6111 | 0.7273 | 0.8582 | 0.6992 | 0.9346 | 0.9790 |
| `serving_aligned` | `linear_svc_calibrated` | 0.40 | 0.8364 | 0.6389 | 0.7244 | 0.8564 | 0.6905 | 0.9332 | 0.9777 |
| `serving_aligned` | `complement_nb` | 0.83 | 0.7308 | 0.2639 | 0.3878 | 0.6840 | 0.3818 | 0.8265 | 0.9619 |

*\*Accuracy is reported for transparency only and was not used for model selection.*

### Final Untouched Test Set (`n = 1,572`: `1,501` genuine, `71` fraudulent)

| Metric | Active API Model (`serving_aligned`, LR) | Offline Benchmark (`full_text`, Calibrated LinearSVC) |
| --- | ---: | ---: |
| Validation-tuned threshold | `0.69` | `0.65` |
| Precision (fraudulent = 1) | `0.8000` | `0.9149` |
| Recall (fraudulent = 1) | `0.4507` | `0.6056` |
| F1-score (fraudulent = 1) | `0.5766` | `0.7288` |
| Macro F1 | `0.7805` | `0.8591` |
| PR-AUC | `0.6606` | `0.8629` |
| ROC-AUC | `0.9404` | `0.9815` |
| Accuracy | `0.9701` | `0.9796` |
| Confusion Matrix (`TN, FP, FN, TP`) | `1493, 8, 39, 32` | `1497, 4, 28, 43` |
| False-Positive Rate (`FP / (TN + FP)`) | `0.53%` (`8 / 1,501`) | `0.27%` (`4 / 1,501`) |
| False-Negative Rate (`FN / (TP + FN)`) | `54.93%` (`39 / 71`) | `39.44%` (`28 / 71`) |

**Class-wise Test Breakdown — Active API Model (`serving_aligned`, threshold `0.69`):**
- **Genuine (0):** Precision `0.9745`, Recall/Specificity `0.9947`, F1 `0.9845`, Support `1,501` *(derived from confusion matrix)*
- **Fraudulent (1):** Precision `0.8000`, Recall `0.4507`, F1 `0.5766`, Support `71`

### Threshold Selection Rationale
`train.py` sweeps thresholds from `0.05` to `0.95` (step `0.01`) on the **validation set** and selects the threshold maximizing fraudulent-class F1 (tie-broken by recall).
- For `serving_aligned` Logistic Regression, `0.69` maximized validation F1 (`0.7273`, precision `0.8980`, recall `0.6111`).
- On the untouched test set, fraud F1 dropped to `0.5766` and recall to `0.4507` (54.93% FNR), illustrating high sensitivity to the small positive class count (`71–72` rows) and reinforcing why ML is combined with deterministic rules.
- At serving time, `0.50` is used as the initial **advisory warning threshold** (`ML_THRESHOLD`), while `0.69` (loaded from `metadata.json`) acts as the soft `Suspicious` classification floor.

---

## 7. Inference, Hybrid Detection & Fallback Workflow

### Online Inference (`app/services/ml_service.py`)
1. Lazily loads **only** `serving_aligned_pipeline.joblib` and `metadata.json` under a thread-safe lock.
2. Runs **only** on `source_type == "text"` when cleaned combined text length is at least `25` characters.
3. Extracts `ml_probability = round(predict_proba([combined])[0][1], 4)`, `ml_score = round(raw_prob * 100)`, and up to 3 top positive TF-IDF n-grams contributing to the linear score.
4. Keeps `confidence = None` and labels outputs explicitly as statistical model scores.

### Experimental Hybrid Combination (`app/services/analysis_service.py`)
- Uses a single max-anchored text budget so overlapping text detectors are not double-counted: `text_risk = max(ml_score, keyword_score)`.
- Experimental weights *(not scientifically validated)*:
  `text 0.45 + url 0.25 + email 0.15 + salary 0.07 + contact 0.08 + payment_bonus (12)`.
- Classification ranges: `0–39` **Potentially Genuine**, `40–69` **Suspicious**, `70–100` **High Risk**.
- **Soft floor (`>= 0.69`):** `max(raw_score, 40 + (ml_score - 69) * 0.60)`.
- **Corroboration cap:** ML alone cannot push postings to **High Risk (`>= 70`)** when independent `rules_score < 40`.
- **Advisory (`>= 0.50`):** Emits `"ML Model Score Advisory"` without forcing `Suspicious`.
- **Note:** Combined hybrid (ML + rules) accuracy/precision/recall have **not** yet been benchmarked on a labeled test set.

### Rules-Only Fallback
If `ML_ENABLED` is `False`, the submission is URL metadata-only (`source_type == "url"`), cleaned text is shorter than `25` characters, or loading/prediction fails, the API logs only the exception class name and returns the deterministic `rules-only` result (`analysis_engine="rules-only"`, `model_version=None`, `ml_probability=None`, `confidence=None`) without failing the request.

---

## 8. NLP Job Description Extraction (`app/services/job_parser.py`)

A dedicated, deterministic, pure-Python parser extracts display entities independently of ML scoring:
- **Job title / Company name:** Explicit form fields take priority; conservative fallback from labeled lines (`Job Title:`, `Company:`, `Organization:`, `Employer:`), standalone role headings, and `About <Company>` headings.
- **Salary (display-only):** Explicit `salary_range` first; fallback supports multi-currency/period patterns (`₹8–12 LPA`, `₹12,00,000 per year`, `$60k–$80k/year`, `£45,000/year`, `€3,000/month`, `$25/hour`, `INR`, `USD`, `CTC`). Never fed into `_analyze_salary()` or the ML model.
- **Skills:** Boundary-safe matching across 46 canonical skills (preventing `Go`/`good`/`Google`, `Java`/`JavaScript`, and `C`/`C++`/`C#` false positives); prefers Requirements/Skills sections; deduplicates and caps at 20.
- **Experience:** Years/yrs/months ranges, qualifiers (`Minimum of 2 years`, `At least 3 years`), `Fresher`/`Freshers`, `Entry-level`, `No experience required`, ignoring company-history phrases (`20 years in business`, `Founded 15 years ago`).
- **Responsibilities:** Detects section headings and bullet/numbered lists, stops at Requirements/Qualifications/Benefits/How to Apply, with conservative action-verb fallback.
- **Employment type:** Word-boundary detection for `Full-Time`, `Part-Time`, `Internship`, `Contract`, `Freelance`, and `Temporary` (returns `None` when unspecified).
- **URL mode:** Returns `None`/`[]` for all text-derived fields.

---

## 9. Limitations & Unmeasured Metrics

- **Uncalibrated scores:** `class_weight="balanced"` distorts predicted probabilities upward relative to the ~4.5% fraud base rate (visible in short/generic texts).
- **High standalone ML FNR (`54.93%` at `0.69`):** More than half of test-set scams are missed by the serving-aligned ML model alone without rule corroboration.
- **Validation → Test variance:** Fraud F1 dropped from `0.7273` → `0.5766` (serving-aligned) and `0.8702` → `0.7288` (offline `full_text`) due to small positive sample sizes (`71–72`).
- **Missing evaluation outputs:** Brier score, Expected Calibration Error (ECE), reliability curves, cross-validation confidence intervals, and an end-to-end **hybrid** benchmark are not currently computed.
- **Out-of-domain risk:** Modern scams (Telegram, WhatsApp, crypto, UPI) are underrepresented in EMSCAD and rely primarily on rule checks today.

---

## 10. Running Offline Training & Evaluation

Place `job_postings_train.csv` inside `backend/ml/dataset/`, then run from `backend/` using the project virtual environment:

```powershell
# Re-run full training, validation comparison, threshold tuning, test evaluation, and artifact export
# (preferred package-module invocation; direct `ml\training\train.py` is also supported)
.\venv\Scripts\python.exe -m ml.training.train

# Run isolated ML, parser, and rules regression tests
.\venv\Scripts\python.exe -m pytest tests\test_ml_service.py tests\test_job_parser.py tests\test_analyses.py -q
```

> Re-running `train.py` overwrites `ml/artifacts/*` and `ml/evaluation/*`. Generated artifacts and dataset files remain excluded from Git.
