# Phase 6J-1 — Comprehensive ML Model Performance & Improvement Audit

- **Generated:** `2026-12-30`
- **Active Production Model:** `emscad-tfidf-v1.0` (`serving_aligned_pipeline.joblib`) — **unchanged**
- **Mode:** Offline audit only (no model training, no artifact/dataset changes, no external downloads, no real user reports, no production inference or threshold changes)
- **Key Caveat:** Synthetic benchmark metrics (`Phase 6B`, `Phase 6F`) are **diagnostic only** and MUST NOT be reported as real-world detection accuracy.

---

## 1. Current Model Architecture & V1 vs. V2 Differences

| Component | Active V1 (`serving_aligned_pipeline.joblib`) | Offline V1 Benchmark (`job_scam_pipeline.joblib`) | Shadow V2 Raw (`candidate_a_raw`) | Shadow V2 Sigmoid (`candidate_b_sigmoid`) |
|---|---|---|---|---|
| **Role** | **Active production ML** | Offline benchmark only | Shadow experiment (inactive) | Shadow experiment (inactive) |
| **Algorithm** | `LogisticRegression(class_weight="balanced")` | Calibrated `LinearSVC` | `LogisticRegression(class_weight="balanced", C=2.0)` | Platt/sigmoid `CalibratedClassifierCV` (`4` inner group-disjoint folds) wrapping balanced LR |
| **Features** | `title`, `salary_range`, `description` | `full_text` (6 cols incl. `company_profile`, `requirements`, `benefits`) | `title`, `salary_range`, `description` | `title`, `salary_range`, `description` |
| **TF-IDF Config** | `ngram=(1,2)`, `max_features=30000`, `min_df=2`, `max_df=0.95`, `sublinear_tf=True`, `stop_words="english"` | Same | Same | Same (per inner estimator) |
| **Dataset / Split** | EMSCAD `12,000` raw / `11,005` dedup (`serving_hash` split: `7860/1573/1572`) | Same | `emscad-v2-cand-1.0.0` (`11,005` rows, `9,393` dual-gate groups: `7861/1572/1572`) | Same |
| **Advisory / Floor Thr** | `0.50` / `0.69` (val F1-opt) | `0.65` (offline) | `0.47` / `0.66` (val) | `0.20` / `0.38` (val, calibrated scale) |
| **Score Scale** | Uncalibrated balanced LR (`mean_pred ≈ 0.129` vs. `0.045` prev) | Calibrated | Uncalibrated (`mean_pred=0.1288`) | Calibrated (`mean_pred=0.0471` vs. `0.0458` prev) |
| **Top-Term Extraction** | Works directly in `ml_service.py` | Offline | Compatible | **Incompatible** with V1 `_extract_top_contributing_terms()` (fixed in Phase 6H-3 prototype) |
| **Rules Integration** | `rules_engine.py` + `_combine_hybrid_result()` max-anchored shared text budget (`max(ml_score, keyword_score)`) | Not used in API | Shadow prototype only | Shadow prototype only |

### Experimental Hybrid Weights (Active V1 API — Not Scientifically Validated)
- `text: 0.45` (shared max-anchored budget: `max(ml_score, keyword_score)`), `url: 0.25`, `email: 0.15`, `salary: 0.07`, `contact: 0.08`
- Classification bands: `0–39` Potentially Genuine, `40–69` Suspicious, `70–100` High Risk
- Safeguards: corroboration cap (ML alone cannot push to High Risk when rules < `40`); critical payment safeguards; `source_type == "url"` or `< 25` cleaned chars bypass ML (`rules-only`).
- Fields **not** seen by ML: `company_name`, `website`, `contact_email`, `application_link`, `job_url`.

---

## 2. Consolidated Evaluation Results

> **Comparability Warning:**
> - **NOT comparable:** V1 single-split test (`1,572` rows) vs. V2 test (`1,572` rows) — **`1,124` V2 test rows (`71.5%`) appeared inside V1 train**, making V2 test invalid as an unseen comparison for V1.
> - **NOT comparable:** EMSCAD real-world historical metrics (`4.5%` fraud prevalence, `2012–2014`) vs. synthetic benchmarks (`Phase 6B`: `56.4%`, `Phase 6F`: `59.3%` scam prevalence).

### A. EMSCAD Historical Held-Out & Group-CV Evaluations

| Evaluation | Model / Thr | Acc | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | FPR | FNR |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| V1 Primary (`full_text`, single split, `n=1572`) | Calib LinearSVC `@0.65` | 0.9796 | 0.9149 | 0.6056 | 0.7288 | 0.8629 | 0.9815 | n/r | n/r | n/r | 0.0027 | 0.3944 |
| V1 Serving (`serving_hash`, single split, `n=1572`) | Balanced LR `@0.69` | 0.9701 | 0.8000 | 0.4507 | 0.5766 | 0.6606 | 0.9404 | 0.0349 | 0.1532 | 0.0847 | 0.0053 | 0.5493 |
| V1 Serving (`serving_hash`, single split, `n=1572`) | Balanced LR `@0.50` | 0.9637 | 0.6061 | 0.5634 | 0.5839 | 0.6606 | 0.9404 | 0.0349 | 0.1532 | 0.0847 | 0.0173 | 0.4366 |
| 5-Fold CV `exact_serving_hash` (`n=11005`) | Raw LR `@0.50` | 0.9684 | 0.6500 | 0.6620 | 0.6546 | 0.7311 | 0.9435 | 0.0319 | 0.1449 | 0.0851 | 0.0170 | 0.3380 |
| 5-Fold CV `dual_gate_grouped` (`n=11005`) | Raw LR `@0.50` | 0.9671 | 0.6519 | 0.6020 | 0.6238 | 0.6599 | 0.9197 | 0.0348 | 0.1542 | 0.0837 | 0.0155 | 0.3980 |
| 5-Fold CV `dual_gate_grouped` (`n=11005`) | Sigmoid LR `@0.50` | 0.9711 | 0.8632 | 0.4360 | 0.5779 | 0.6537 | 0.9184 | 0.0243 | 0.0988 | 0.0088 | 0.0034 | 0.5640 |
| 5-Fold CV `dual_gate_grouped` (`n=11005`) | Prior-adj LR `@0.50` | 0.9607 | 0.9682 | 0.1380 | 0.2396 | 0.6599 | 0.9197 | 0.0326 | 0.1296 | 0.0301 | 0.0002 | 0.8620 |
| V2 Shadow Test (`dual_gate`, `n=1572`, untouched) | Raw LR `@0.66` | 0.9695 | 0.7727 | 0.4722 | 0.5862 | 0.6557 | 0.9425 | 0.0348 | 0.1530 | 0.0830 | 0.0067 | 0.5278 |
| V2 Shadow Test (`dual_gate`, `n=1572`, untouched) | Sigmoid LR `@0.38` | 0.9669 | 0.7000 | 0.4861 | 0.5738 | 0.6388 | 0.9438 | 0.0252 | 0.0957 | 0.0078 | 0.0100 | 0.5139 |

*(Note: `n/r` = not recorded in `metadata.json`. Sigmoid calibration reduces `ECE-10` by ~10×: `0.0830 → 0.0078`, `Brier: 0.0348 → 0.0252`, `LogLoss: 0.1530 → 0.0957`.)*

### B. Warm Single-Case CPU Inference Latency (`Phase 6H-2`, `33` samples)

| Candidate | p50 (ms) | p95 (ms) | Mean (ms) |
|---|---:|---:|---:|
| `v2_shadow_raw_lr` | `0.536` | `0.595` | `0.544` |
| `v2_shadow_sigmoid_lr` (4 inner calibrated estimators) | `4.361` | `6.160` | `4.632` |

*(~8× slower than raw LR due to 4 inner pipelines, still well under typical web-API latency budgets.)*

### C. Synthetic Diagnostic Benchmarks *(NOT Real-World Performance)*

| Suite | Adapter | Scored | Acc | Prec | Rec | F1 | FPR | FNR | Exact 3-Class | FP IDs | FN IDs |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `phase6b_synthetic` | V1 Hybrid (`6B-1` & `6B-2`) | 39 | 0.8718 | 0.9048 | 0.8636 | 0.8837 | 0.1176 | 0.1364 | 31/39 | `AD-01, AD-02` | `WT-03, RF-04, EW-01` |
| `phase6b_synthetic` | V2 Raw Shadow (`@0.47/0.66`) | 39 | 0.8462 | 0.9000 | 0.8182 | 0.8572 | 0.1176 | 0.1818 | 30/39 | `AD-01, AD-04` | `WT-03, RF-04, EW-01, EW-02` |
| `phase6b_synthetic` | V2 Sigmoid Shadow (`@0.20/0.38`) | 39 | 0.8462 | 0.9000 | 0.8182 | 0.8572 | 0.1176 | 0.1818 | 30/39 | `AD-01, AD-04` | `WT-03, RF-04, EW-01, EW-02` |
| `phase6f_modern_synthetic` | V1 Hybrid | 27 | 0.8889 | 1.0000 | 0.8125 | 0.8966 | 0.0000 | 0.1875 | 18/27 | none | `M2-RA-02, M2-MA-02, M2-ID-02` |
| `phase6f_modern_synthetic` | V2 Raw Shadow | 27 | 0.8889 | 1.0000 | 0.8125 | 0.8966 | 0.0000 | 0.1875 | 18/27 | none | `M2-RA-02, M2-MA-02, M2-ID-02` |
| `phase6f_modern_synthetic` | V2 Sigmoid Shadow | 27 | 0.8519 | 1.0000 | 0.7500 | 0.8571 | 0.0000 | 0.2500 | 17/27 | none | `M2-FR-02, M2-RA-02, M2-MA-02, M2-ID-02` |

*(ML-only on `phase6b_synthetic` `n=33` text cases: V1 raw LR `PR-AUC=0.7218, ROC-AUC=0.7030, F1=0.1740, Recall=0.1053, ECE-10=0.3435`; V2 raw LR `PR-AUC=0.6490, ROC-AUC=0.5752, F1=0.2500, Recall=0.1579, ECE-10=0.3589` — clearly illustrating how heavily the rules engine compensates for EMSCAD's lack of modern scam vocabulary.)*

---

## 3. Error Analysis — Confirmed Evidence vs. Hypotheses

### Confirmed Findings (Grounded in Existing Reports)
1. **Genuine admin/clerical false positives (ML-driven):**
   - `AD-01` (Administrative Assistant) and `AD-02` (Data Entry Specialist) scored `risk=42/48` on V1 (`rules=5`, **`ML=72/82`**); `AD-01` and `AD-04` (Customer Service & Operations Assistant) triggered FPs on V2 shadow (`rules=5`, avg category `ML=65.2`). EMSCAD associates routine admin/data-entry wording with 2012–2014 fraud templates.
2. **Template-cluster blind spot in EMSCAD test:**
   - In `phase6h2_shadow_training_report.json`, **4 of the 5 lowest-scoring V2 test false negatives** (`emscad_v2_08674`, `emscad_v2_00892`, `emscad_v2_00994`, `emscad_v2_04893`) share a **single near-duplicate fraud cluster (`dg_00994`)** (~`1,272–1,284` chars, `has_salary=True`), scoring `0.0786–0.0877` (raw) / `0.0121–0.0129` (sigmoid).
3. **Long ordinary-language fraud missed:**
   - `emscad_v2_07802` (`2,697` chars, `has_salary=False`) is the single lowest-scoring FN (`0.0574` raw / `0.0072` sigmoid) — ordinary professional phrasing without strong lexical fraud tokens.
4. **Short salary-bearing genuine false positive:**
   - `emscad_v2_02255` (`361` chars, `has_salary=True`, `label_conflict_flag=False`) is the highest-scoring FP (`0.9763` raw / `0.9817` sigmoid).
5. **Modern scam false negatives due to EMSCAD vocabulary gap + hybrid dilution:**
   - `WT-03` (Telegram + immediate start, `risk=34, rules=30, ML=27`), `RF-04` (Field Sales w/ registration fee, `risk=15, rules=15, ML=12`), `EW-01` (ID photo + bank account, `risk=35, rules=35, ML=30`), `M2-MA-02` (WhatsApp + Gmail, `risk=39, rules=31, ML=28`), `M2-ID-02` (ID photo + bank account + Outlook, `risk=35, rules=35, ML=14`).
6. **Mixed-clause negation + fee dilution:**
   - `M2-RA-02` (`"we never charge for interviews, but an activation fee applies"`) dropped to `risk=13, rules=13, ML=7` because matching corporate domain/email diluted the single fee trigger.
7. **Confirmed strengths:**
   - Genuine payment disclaimers (`PD-01`–`PD-04`) and unusual legitimate wording (`M2-GL-01`–`M2-GL-03`) achieved **`0` false positives** after Phase 6B-2 word-boundary & clause-scoped negation fixes.
   - `crypto_task_scams` and `high_risk_corroborated` achieved **`100%` binary accuracy** on synthetic diagnostics (rules-driven).

### Hypotheses Requiring Further Real-World Testing (NOT Confirmed)
- True false-positive rate on genuine remote/entry-level job postings in live traffic.
- Real-world prevalence of company impersonation and cloned-ATS links not represented in text alone.
- Real-world impact of missing/incomplete `contact_email` and `salary_range` fields on legitimate startups vs. scammers.
- Real-world performance difference between raw LR and Platt-calibrated LR once modern scam data exists.

---

## 4. Improvement Opportunities Evaluation

| # | Area | Existing Limitation | Proposed Change | Expected Benefit | Possible Downside | Evaluation Method | Modern Data Required? |
|---|---|---|---|---|---|---|---:|
| 1 | Text preprocessing & features | `stop_words="english"` strips negation tokens (`no`, `not`, `never`); `company_name`, email, URL absent from ML | Preserve negation tokens in vectorizer; keep separate lexical vs. metadata channels | Better context on disclaimers/mixed clauses | Slightly larger vocabulary; minor overfitting risk on `n=500` fraud | Dual-gate 5-fold Group-CV + Phase 6B/6F diagnostics | No (for ablation) / Yes (to validate) |
| 2 | Negation & mixed-clause handling | `M2-RA-02` diluted when disclaimer precedes `"but ... fee"` | Clause-level contrast/adversative weighting (`but`, `however`, `except`) in rules engine | Higher recall on disguised fee demands | Possible FPs on poorly phrased genuine disclaimers | Synthetic + targeted unit tests | No (unit) / Yes (real) |
| 3 | TF-IDF tuning | Fixed `ngram=(1,2)`, `max_features=30000`, `min_df=2`, `C=2.0` | Nested group-CV tuning of `ngram_range`, `min_df`, `char_wb`, and `C` | Modest PR-AUC/F1 gains & reduced template overfitting | Risk of overfitting `11k` historical rows | Nested `dual_gate_grouped` Group-CV | No (offline) |
| 4 | Class imbalance | `class_weight="balanced"` inflates raw `mean_pred` (`0.129` vs `0.045`); prior-adj crushed recall (`0.138`) | Keep balanced weights + Platt calibration (avoid naive prior-adj) | Stable ranking + trustworthy probabilities | Slightly lower precision at low thresholds | Group-CV `PR-AUC`, `ECE-10`, `Brier` | No |
| 5 | Probability calibration | Active V1 outputs uncalibrated balanced scores | Deploy Platt/sigmoid calibration once V2 data exists + prototype top-term extractor | `~10×` lower `ECE-10` (`0.083→0.008`) | `~8×` latency increase (`0.54ms→4.36ms` p50) | Held-out reliability bins, `Brier`, `LogLoss`, `ECE-10` | Partially (modern priors differ) |
| 6 | Threshold selection | V1 `0.50/0.69` hardcoded; calibrated scale requires remapping | Load `advisory`/`floor` thresholds strictly from validation-derived metadata | Scale-safe switching without silent drift | Wrong metadata breaks scoring | Unit tests + contract validation | No (infra) / Yes (final values) |
| 7 | Hybrid ML + rules integration | Rules-vs-ML weights are experimental; `max()` lets EMSCAD false ML (`72–82`) trigger `AD-01/AD-02` | Evidence-calibrated fusion trained on independent labeled data (not ad-hoc weights) | Fewer admin FPs & fewer single-signal FNs | Cannot be validly fit on EMSCAD-only (no modern rules variance) | End-to-end held-out independent benchmark | **Yes** |
| 8 | False-positive reduction | `AD-01/AD-02/AD-04` pushed to Suspicious by ML alone (`rules=5`) | Audit EMSCAD high-weight admin tokens; test corroboration damping or metadata signals | Lower FPR on genuine clerical roles | Could suppress recall on genuinely subtle scams | Dual-gate Group-CV FPR + independent benchmark | Partially |
| 9 | False-negative reduction | Modern Telegram/WhatsApp/crypto/ID-harvesting scams rely solely on rules | Train V2 on modern independent corpus + enrich URL/email/domain signals | Dramatic recall lift on modern scams | Requires cleared, privacy-safe dataset | Independent modern holdout (`Phase 6I` QC) | **Yes** |
| 10 | Inference performance | `CalibratedClassifierCV` averages 4 inner TF-IDF pipelines (`4.36ms` p50) | Fit a single shared vectorizer or cache vectorized features if latency grows | Lower CPU/memory per call | Small architectural refactor | Warm/cold latency benchmark | No |

*(Note: Phase 6D-3 already tested `+12` EMSCAD structured features (`D_struct`) and found **flat/worse** `PR-AUC` (`0.6586` vs `0.6599`) and worsened `AD-01/AD-02` — do not prioritize those 12 features without new data.)*

---

## 5. Evaluation Gaps (Aligned with Phase 6I-7)

1. **Dataset age & modern scam gap:** Local EMSCAD is from `2012–2014` with **`0` fraud hits** for `telegram`, `whatsapp`, `crypto`, `bitcoin`, `usdt`, `gift_card`, `zelle`, `cashier_check`, and `wire_transfer` (`1` for `registration_fee`).
2. **Duplicate & near-duplicate leakage:** V1 single split had `377` cross-split dual-gate groups (`val=293`, `test=243` overlapping `train`). `dual_gate_grouped` fixes this internally (dropping PR-AUC realistically from `0.7311` to `0.6599`).
3. **Label noise:** `3` conflicting-label groups (`14` rows) remain preserved and flagged in `emscad-v2-cand-1.0.0`.
4. **Class imbalance:** `4.54%` fraud prevalence (`500` positive rows total across `11,005` rows) yields high fold variance (`PR-AUC ±0.0511`).
5. **No fair V1-vs-V2 real-world test:** `1,124` V2 test rows (`71.5%`) were in V1 train.
6. **Independent modern benchmark unavailable:** Per Phase 6I-7 (`READY_FOR_RESEARCH_ONLY`), `ready_independent_dataset_available` is `false`; *Anansi* licensing and BBB access are pending.
7. **Synthetic benchmark limitations:** Phase 6B (`39` cases) and Phase 6F (`27` scored) are high-prevalence (`56–59%`), author-written diagnostics — useful for regression tests, **never** real-world accuracy estimates.

---

## 6. Prioritized Improvement Roadmap

- **Priority 1 — Existing Verified Data (Safe Now, No New Data):**
  - Negation-preserving TF-IDF ablation and nested `dual_gate_grouped` Group-CV tuning (`C`, `ngram_range`, `min_df`, `char_wb`).
  - Targeted mixed-clause adversative rule fix test (`M2-RA-02`: `"never charge ..., but ... fee"`).
  - Error inspection of `AD-01/AD-02` high-weight lexical terms in balanced LR (diagnostic only).
- **Priority 2 — Additional Offline Engineering (No New Data):**
  - Metadata-driven threshold loader design (Phase 6H-3 follow-up) & shared-vectorizer latency optimization for `CalibratedClassifierCV`.
  - Keep `CalibratedClassifierCV` top-term extraction prototype isolated until V2 promotion criteria exist.
- **Priority 3 — Independent Modern Real-World Data Required:**
  - Manual licensing/permission outreach for *Anansi* (`arXiv:2602.24223`) and BBB Scam Tracker.
  - True V1-vs-V2 head-to-head benchmark evaluation using Phase 6I QC framework & `evaluation_harness.py`.
  - Data-driven retraining of V2 text model and hybrid fusion weights (eliminating experimental weights).
- **Priority 4 — Production Infrastructure Changes:**
  - Standalone opt-in feedback consent UI, encrypted quarantined storage, RBAC distinct-human reviewer identity service, automated withdrawal/TTL purge, and human privacy review operations.
  - Feature/shadow-mode serving pipeline (`ml_service.py`) gated by metadata contract checks and rollback safety.

### Safest Recommended Next Milestone
**Phase 6J-2 — Offline Feature, Negation & Regularization Ablation (Read-Only / Experimental Only):** Run controlled, reproducible `dual_gate_grouped` nested Group-CV ablations on the existing `emscad-v2-cand-1.0.0` dataset comparing negation-preserving TF-IDF, `ngram_range`, `char_wb`, and `C` — keeping V1 completely active and untouched, with zero arbitrary weight changes.
