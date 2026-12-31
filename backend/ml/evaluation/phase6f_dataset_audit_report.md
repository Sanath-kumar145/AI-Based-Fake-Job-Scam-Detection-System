# JobShield AI — Phase 6F: Controlled Dataset Expansion & Benchmark Preparation Report

> **Generated:** `2026-12-30`  
> **Status:** Complete (waiting for review). No external datasets were downloaded, no candidate EMSCAD CSV was fabricated (remaining `~5,880` rows are **not** available locally), no model was trained/recalibrated, and zero production files, artifacts, thresholds, weights, schemas, or user reports were touched.

---

## 1. Local Dataset Audit (Remaining ~5,880 EMSCAD Records)

Searched the entire repository (`*.csv`, excluding `node_modules/` and `venv/`).

- **Only local CSV found:** `backend/ml/dataset/job_postings_train.csv` (`33,718,215` bytes, `12,000` raw rows, `11,005` deduplicated rows, `500` fraudulent = `4.54%`, dated `2026-12-29 08:21:11 UTC`).
- **Remaining `~5,880` EMSCAD records:** **NOT available locally.**
- **Action taken:** Per Phase 6F instructions, stopped Step 2/3 cleanly **without** downloading replacement data and **without** creating a redundant candidate dataset from the existing `12,000` rows.

---

## 2. External Dataset Candidate Audit *(No Downloads)*

| Dataset | Displayed License | Real vs. Synthetic | EMSCAD Overlap | Label & Field Assessment | PII / Privacy Risk | Safe Role |
| --- | --- | --- | --- | --- | --- | --- |
| **Full EMSCAD (Kaggle / Univ. of Aegean)** | `CC0: Public Domain` *(verify underlying ad rights)* | Real (`2012–2014`) | `100%` superset of local `12,000` rows (`~5,880` missing locally) | `17,880` rows, `18` cols, manual annotation; lacks `company_name`, URLs, emails, and modern scams | Historical placeholders (`#URL_...#`, `#EMAIL_...#`, `#PHONE_...#`); re-check residual text | Conditional CV variance reduction if obtained & dual-gate deduped |
| **`difraud/difraud` (`job_scams`, HF)** | `MIT` *(wrapper license; inherits EMSCAD provenance)* | Real (`EMSCAD`-derived) | **Severe / Redundant** | `14,295` cleaned (`599` fraud, `4.2%`) | Same as EMSCAD | **Do NOT merge**; reference only |
| **`agnialf/Internship-Job-Scam-Dataset`** | `Apache 2.0` *(verify provenance)* | **Unverified** (public summary does not conclusively prove real vs. synthetic) | Expected low (internship/VA/pay-to-work focus) | `< 1,000` rows (`internship_job_scam_dataset.csv`), `is_fraudulent` label; requires manual quality audit | Must audit for real recruiter phones, emails, names | **Hold** — do not merge until provenance, rights & PII are verified |
| **Kaggle *Fake vs Real Job Postings (Synthetic NLP)*** | `MIT` | **Synthetic** | None | `3,000` rows, `25` cols, template-based `is_fake` labels (risk of rule circularity) | Low (synthetic), scan for accidental real domains | **Diagnostic testing only** — never real-world test ground truth |

---

## 3. Independent 9-Category Modern Scam Benchmark (`modern_scam_benchmark_v2_cases.json`)

Created a brand-new, **zero-overlap** synthetic diagnostic benchmark aligned with the Phase 6E taxonomy:

- **Scored cases:** **`27`** (`16` scam = `59.3%`, `11` genuine = `40.7%`) — **3 cases per category** across all 9 required categories (`2` scam + `1` genuine boundary example in categories 1–8; `3` hard-negative genuine cases in category 9).
- **Quarantined uncertain examples (`uncertain_ambiguous_examples`):** **`3`** (`M2-AMB-01` refundable laptop courier deposit, `M2-AMB-02` severely incomplete DM-for-details post, `M2-AMB-03` commission-only third-party listing) with `expected_label: null` and `review_status: "uncertain_needs_human_review"`, strictly excluded from metrics.
- **Metadata on every case:** `id`, `category`, `expected_label`, `expected_classification`, `evidence_supporting_label`, `provenance: "synthetic_diagnostic"`, `review_status`, `evaluation_suitability: "rule_engine_and_hybrid_diagnostics_only"`.
- **Safe synthetic identifiers:** RFC 2606 `.example` domains, RFC 5737 documentation IP (`203.0.113.88`, `192.0.2.55`), zero real PII or credentials.

### Category Coverage

| # | Category | Total | Scam (`1`) | Genuine (`0`) |
| :-: | :--- | ---: | ---: | ---: |
| 1 | `fake_recruitment_agencies` | 3 | 2 | 1 |
| 2 | `registration_application_fee_demands` | 3 | 2 | 1 |
| 3 | `training_placement_fee_scams` | 3 | 2 | 1 |
| 4 | `fake_remote_work_opportunities` | 3 | 2 | 1 |
| 5 | `messaging_app_recruitment_scams` | 3 | 2 | 1 |
| 6 | `crypto_payment_job_scams` | 3 | 2 | 1 |
| 7 | `identity_document_harvesting` | 3 | 2 | 1 |
| 8 | `fake_interview_offer_letters` | 3 | 2 | 1 |
| 9 | `genuine_unusual_legitimate_wording` | 3 | 0 | 3 |
| — | `ambiguous_needs_human_review` *(quarantined)* | 3 | — | — |

---

## 4. Benchmark Quality-Control Results (`verify_benchmark_qc.py`)

All automated QC checks **passed** (persisted in [phase6f_dataset_audit_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/phase6f_dataset_audit_report.json)):

| QC Check | Result |
| --- | --- |
| Duplicate case IDs | `0` (`[]`) |
| Payload & required-field validation errors | `0` (`[]`) |
| `expected_label` ↔ `expected_classification` mismatches | `0` (`[]`) |
| `uncertain_ambiguous_examples` properly segregated | **`True`** |
| Missing taxonomy categories | `0` (`[]`) |
| Exact duplicates (internal / vs. Phase 6B / vs. EMSCAD `11,005`) | **`0 / 0 / 0`** |
| Near-duplicates (`cos >= 0.90 AND jaccard >= 0.70`: internal / vs. Phase 6B / vs. EMSCAD) | **`0 / 0 / 0`** |
| Max TF-IDF cosine similarity vs. EMSCAD `11,005` rows | **`0.5026`** |

---

## 5. Untouched V1 Baseline Diagnostic *(Synthetic — NOT Real-World Accuracy)*

Running the untouched V1 hybrid detector (`emscad-tfidf-v1.0` + Phase 6B-2 `rules_engine.py`, `advisory=0.50`, `floor=0.69`) on the 27 scored synthetic cases:

- **Binary (`Genuine` vs. `Suspicious | High Risk`):** `Acc = 0.8889` (`24/27`), `Prec = 1.0000` (`13/13`), `Rec = 0.8125` (`13/16`), `F1 = 0.8966`, **`TN=11, FP=0, FN=3, TP=13`**
- **Three-class exact match:** `18/27` (`66.7%`)
- **Notable diagnostics:**
  - **All `11/11` genuine boundary & hard-negative cases passed** (`0` FPs — including `M2-GL-01` `10/100`, `M2-GL-02` `7/100`, `M2-GL-03` `16/100`, `M2-RA-03` `13/100`, `M2-TP-03` `8/100`, `M2-MA-03` `12/100`, `M2-CP-03` `12/100`, `M2-ID-03` `8/100`).
  - **3 binary FNs (scoring dilution + low EMSCAD ML scores):**
    - `M2-RA-02` (`risk=13, rules=13, ML=7`): mixed-clause `"we never charge for interviews, but an activation fee applies"` — rule caught `activation fee`, diluted by matching corporate domain/email.
    - `M2-MA-02` (`risk=39, rules=31, ML=28`): WhatsApp + Gmail, 1 point below `Suspicious`.
    - `M2-ID-02` (`risk=35, rules=35, ML=14`): upfront ID photo + bank account + Outlook email.
  - **5 `High Risk` cases scored `Suspicious` (`59–69`):** `M2-FR-01` (`59`), `M2-RA-01` (`66`), `M2-TP-01` (`68`), `M2-ID-01` (`69`), `M2-IO-01` (`64`), all driven by low EMSCAD ML scores (`10–30/100`).
  - **1 `Suspicious` URL-only case escalated to `High Risk`:** `M2-IO-02` (`75`, HTTP `@` userinfo + `.top` + domain mismatch).

*(Per-case breakdown stored in [phase6f_dataset_audit_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/phase6f_dataset_audit_report.json).)*

---

## 6. Dataset Readiness Comparison

| Source | Training | Validation / Test | Diagnostics | Key Blocker / Note |
| --- | :---: | :---: | :---: | --- |
| Existing V1 EMSCAD (`12,000` raw / `11,005` dedup) | Yes (V1 baseline) | Yes (with dual-gate CV) | Yes | Outdated (`2012–2014`), lacks modern scams & `company_name` |
| Missing EMSCAD rows (`~5,880`) | **Unavailable locally** | **Unavailable locally** | — | Supply local CSV only if expanding EMSCAD variance |
| `difraud/difraud` (`job_scams`) | No (redundant) | No (redundant) | Reference | Overlaps EMSCAD |
| `agnialf/Internship-Job-Scam-Dataset` | **Hold** | **Hold** | **Hold** | Real-vs-synthetic, license/provenance & PII unverified |
| Kaggle Synthetic NLP (`3,000` rows) | No | No | Optional | Synthetic circularity risk |
| **Phase 6F Benchmark (`27` + `3` uncertain)** | **No** | **No (synthetic)** | **Yes** | Independent zero-overlap diagnostic suite |
| **First-party verified `reports` (future)** | **Future (post-consent)** | **Future (post-consent)** | **Future** | Requires consent policy, PII redaction, `verified_legitimate` vs. `inconclusive` triage |

---

## 7. Files Inspected, Files Created & Non-Modification Confirmation

### Files Inspected
- `backend/ml/dataset/job_postings_train.csv` (verified schema/size; unchanged)
- `backend/ml/training/{preprocess.py,train.py}`, `backend/ml/artifacts/metadata.json`, `backend/ml/README.md`
- `backend/ml/evaluation/{hybrid_benchmark_cases.json,evaluate_group_cv.py,evaluate_v2_candidates.py,phase6e_v2_data_expansion_plan.md,phase6e_v2_data_expansion_plan.json}`
- Directory listings of `backend/app/{services,models,routes}/` and `backend/tests/`

### Files Created
- [modern_scam_benchmark_v2_cases.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/modern_scam_benchmark_v2_cases.json)
- [verify_benchmark_qc.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/verify_benchmark_qc.py)
- [phase6f_dataset_audit_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/phase6f_dataset_audit_report.json)
- [phase6f_dataset_audit_report.md](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/phase6f_dataset_audit_report.md)

### Confirmation
Verified via `Get-Item`:
- `serving_aligned_pipeline.joblib` — `1,532,733` B (`2026-12-29 08:36:07 UTC`)
- `job_scam_pipeline.joblib` — `2,489,338` B (`2026-12-29 08:36:07 UTC`)
- `metadata.json` — `3,002` B (`2026-12-29 08:36:07 UTC`)
- `job_postings_train.csv` — `33,718,215` B (`2026-12-29 08:21:11 UTC`)

No production code, frontend files, API contracts, MongoDB schemas, user reports, thresholds, hybrid weights, or prior Phase 6B/6D/6E files were modified. No external datasets were downloaded, no models were trained, and no Git commits/pushes were performed.

*Reproduce QC from `backend/`: `.\venv\Scripts\python.exe -m ml.evaluation.verify_benchmark_qc`. Stopping here for your review.*
