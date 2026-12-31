# JobShield AI — Phase 6G Unified Evaluation Harness Summary

> **Generated:** `2026-12-30T09:12:19.399770+00:00`  
> **Scope:** Evaluation infrastructure only. V1 production code, artifacts, thresholds, and weights remain **unchanged**.
> **Benchmark Separation:** EMSCAD Group-CV, Phase 6B synthetic, and Phase 6F synthetic results are reported **strictly separately** and are **never** combined into a single accuracy number.

---

## 1. Separate Suite Overview (Untouched V1 Hybrid Pipeline)

| Suite | Kind | Synthetic? | Total | Acc | Prec | Rec | F1 | Spec | FPR | FNR | Exact 3-Class | FP IDs | FN IDs |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `jobshield_hybrid_synthetic_benchmark` | `phase6b_synthetic` | `True` | 39 | 0.8718 | 0.9048 | 0.8636 | 0.8837 | 0.8824 | 0.1176 | 0.1364 | `31/39` | AD-01, AD-02 | WT-03, RF-04, EW-01 |
| `jobshield_modern_scam_benchmark_v2_diagnostic` | `phase6f_modern_synthetic` | `True` | 27 | 0.8889 | 1.0 | 0.8125 | 0.8966 | 1.0 | 0.0 | 0.1875 | `18/27` | none | M2-RA-02, M2-MA-02, M2-ID-02 |

---

## 2. EMSCAD Dual-Gate 5-Fold Group-CV Reference *(from Phase 6D-2, separate)*

- **Source:** `group_cv_calibration_report.json` (`5` folds, `100` fraud/fold, `dual_gate_grouped`)
- **V1 `lr_balanced_raw_0.50`:** PR-AUC `0.6599±0.0511`, ROC-AUC `0.9197±0.0201`, F1 `0.6238±0.0438`, ECE-10 `0.0837`
- **Candidate B `lr_balanced_sigmoid_0.50`:** PR-AUC `0.6537±0.0494`, ROC-AUC `0.9184±0.0213`, Brier `0.0243`, LogLoss `0.0988`, ECE-10 `0.0088`

---

## 3. Phase 6F Category Diagnostics *(Synthetic — Quarantined 3 Cases Excluded)*

| Category | Total | Genuine | Scam | Exact 3-Class | FP IDs | FN IDs | Avg Risk | Avg Rules | Avg ML |
| --- | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| `fake_recruitment_agencies` | 3 | 1 | 2 | 2/3 | — | — | 41.0 | 30.7 | 31.0 |
| `registration_application_fee_demands` | 3 | 1 | 2 | 1/3 | — | M2-RA-02 | 30.7 | 27.3 | 12.0 |
| `training_placement_fee_scams` | 3 | 1 | 2 | 2/3 | — | — | 52.0 | 49.3 | 11.3 |
| `fake_remote_work_opportunities` | 3 | 1 | 2 | 3/3 | — | — | 46.3 | 39.0 | 41.3 |
| `messaging_app_recruitment_scams` | 3 | 1 | 2 | 2/3 | — | M2-MA-02 | 41.0 | 36.7 | 26.3 |
| `crypto_payment_job_scams` | 3 | 1 | 2 | 3/3 | — | — | 59.0 | 57.3 | 30.7 |
| `identity_document_harvesting` | 3 | 1 | 2 | 1/3 | — | M2-ID-02 | 37.3 | 35.3 | 12.3 |
| `fake_interview_offer_letters` | 3 | 1 | 2 | 1/3 | — | — | 50.0 | 47.3 | 13.0 |
| `genuine_unusual_legitimate_wording` | 3 | 3 | 0 | 3/3 | — | — | 11.0 | 6.3 | 14.7 |
