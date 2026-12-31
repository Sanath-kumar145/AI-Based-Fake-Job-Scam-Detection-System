# JobShield AI — Phase 6D-3 V2 Candidate Exploration Report

> **Generated:** `2026-12-30T08:27:55.205368+00:00`  
> **Dataset:** `job_postings_train.csv` (`11005` rows, `9393` dual-gate groups)  
> **Scope:** Strictly offline experiment. Production `serving_aligned_pipeline.joblib`, `metadata.json`, thresholds, and weights were **not** modified.

---

## 1. Candidate Summary & Feature Availability

| Candidate | Status | Features | Calibration |
| --- | --- | --- | --- |
| `A_lr_balanced_raw` | Evaluated | `serving_text` TF-IDF (`30k`, `(1,2)`-grams) | None (balanced raw) |
| `B_lr_balanced_sigmoid` | Evaluated | Same as A | Platt/sigmoid (`inner StratifiedGroupKFold(4)`) |
| `C_text_plus_company_name` | **Blocked / Skipped** | `company_name` does **not** exist in `job_postings_train.csv` | n/a |
| `D_text_plus_struct_raw` | Evaluated | `serving_text` TF-IDF + 12 serving-compatible structured features (`StandardScaler` per fold) | None (balanced raw) |
| `D_cal_text_plus_struct_sigmoid` | Evaluated | Same as D | Platt/sigmoid (`inner StratifiedGroupKFold(4)`) |

---

## 2. 5-Fold Dual-Gate Group-CV Results (Mean ± Std)

| Candidate | Thr | Acc | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Prev | Mean Pred | CM Sum `(TN,FP,FN,TP)` |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: | --- |
| `A_raw@0.50` | 0.50 | 0.9671±0.0037 | 0.6519±0.0530 | 0.6020±0.0653 | 0.6238±0.0438 | 0.6599±0.0511 | 0.9197±0.0201 | 0.0348±0.0020 | 0.1542±0.0060 | 0.0837±0.0052 | 0.0454 | 0.1277 | `(10342,163,199,301)` |
| `A_raw@0.69` | 0.69 | 0.9711±0.0032 | 0.8346±0.0877 | 0.4580±0.0444 | 0.5899±0.0460 | 0.6599±0.0511 | 0.9197±0.0201 | 0.0348±0.0020 | 0.1542±0.0060 | 0.0837±0.0052 | 0.0454 | 0.1277 | `(10458,47,271,229)` |
| `B_sigmoid@0.20` | 0.20 | 0.9651±0.0043 | 0.6189±0.0568 | 0.6180±0.0597 | 0.6166±0.0439 | 0.6537±0.0494 | 0.9184±0.0213 | 0.0243±0.0019 | 0.0988±0.0080 | 0.0088±0.0021 | 0.0454 | 0.0453 | `(10312,193,191,309)` |
| `B_sigmoid@0.25` | 0.25 | 0.9677±0.0032 | 0.6713±0.0487 | 0.5700±0.0534 | 0.6150±0.0400 | 0.6537±0.0494 | 0.9184±0.0213 | 0.0243±0.0019 | 0.0988±0.0080 | 0.0088±0.0021 | 0.0454 | 0.0453 | `(10364,141,215,285)` |
| `B_sigmoid@0.50` | 0.50 | 0.9711±0.0026 | 0.8632±0.0819 | 0.4360±0.0385 | 0.5779±0.0387 | 0.6537±0.0494 | 0.9184±0.0213 | 0.0243±0.0019 | 0.0988±0.0080 | 0.0088±0.0021 | 0.0454 | 0.0453 | `(10469,36,282,218)` |
| `D_struct_raw@0.50` | 0.50 | 0.9634±0.0047 | 0.5957±0.0559 | 0.6180±0.0680 | 0.6049±0.0497 | 0.6586±0.0567 | 0.9274±0.0162 | 0.0353±0.0017 | 0.1515±0.0049 | 0.0815±0.0048 | 0.0454 | 0.1258 | `(10293,212,191,309)` |
| `D_struct_raw@0.69` | 0.69 | 0.9718±0.0036 | 0.8157±0.0804 | 0.4940±0.0467 | 0.6142±0.0496 | 0.6586±0.0567 | 0.9274±0.0162 | 0.0353±0.0017 | 0.1515±0.0049 | 0.0815±0.0048 | 0.0454 | 0.1258 | `(10448,57,253,247)` |
| `D_cal_sigmoid@0.20` | 0.20 | 0.9620±0.0039 | 0.5791±0.0442 | 0.6100±0.0628 | 0.5928±0.0429 | 0.6447±0.0568 | 0.9253±0.0172 | 0.0246±0.0022 | 0.0984±0.0088 | 0.0106±0.0029 | 0.0454 | 0.0454 | `(10282,223,195,305)` |
| `D_cal_sigmoid@0.25` | 0.25 | 0.9662±0.0046 | 0.6442±0.0605 | 0.5760±0.0559 | 0.6075±0.0526 | 0.6447±0.0568 | 0.9253±0.0172 | 0.0246±0.0022 | 0.0984±0.0088 | 0.0106±0.0029 | 0.0454 | 0.0454 | `(10345,160,212,288)` |
| `D_cal_sigmoid@0.50` | 0.50 | 0.9712±0.0021 | 0.8579±0.0562 | 0.4400±0.0324 | 0.5810±0.0339 | 0.6447±0.0568 | 0.9253±0.0172 | 0.0246±0.0022 | 0.0984±0.0088 | 0.0106±0.0029 | 0.0454 | 0.0454 | `(10468,37,280,220)` |

---

## 3. Synthetic Phase 6B Benchmark Diagnostics *(NOT real-world accuracy)*

> Models below were fit in-memory on all `11,005` EMSCAD rows solely to compare behavior on the 39 synthetic cases (`33` ML-eligible text cases, `6` rules-only) using the untouched `_combine_hybrid_result()` (`advisory=0.50`, `floor=0.69`). Calibrated models use un-remapped `0.50`/`0.69` thresholds here to isolate raw score behavior.

| Candidate | Bin Acc | Prec | Rec | F1 | FP | FN | Exact 3-Class | AD-01 (risk/ml) | AD-02 (risk/ml) | WT-03 (risk/ml) | RF-04 (risk/ml) | HR-01 (risk/ml) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- |
| `A_lr_balanced_raw` | 0.8718 | 0.9048 | 0.8636 | 0.8837 | 2 | 3 | 31/39 | 45/78 | 49/84 | 37/35 | 15/11 | 93/90 |
| `B_lr_balanced_sigmoid` | 0.8462 | 1.0000 | 0.7273 | 0.8421 | 0 | 6 | 30/39 | 32/61 | 33/63 | 31/12 | 15/2 | 93/78 |
| `D_text_plus_struct_raw` | 0.8974 | 0.8750 | 0.9545 | 0.9130 | 3 | 1 | 32/39 | 49/84 | 53/91 | 44/49 | 15/21 | 93/95 |
| `D_cal_text_plus_struct_sigmoid` | 0.8205 | 0.8947 | 0.7727 | 0.8293 | 2 | 5 | 29/39 | 40/69 | 45/77 | 31/21 | 15/5 | 93/84 |

---

## 4. Structured Feature Means (Genuine vs. Fraudulent, Diagnostic Only)

| Feature | Genuine Mean | Fraud Mean |
| --- | ---: | ---: |
| `has_salary` | 0.1681 | 0.2680 |
| `log_desc_chars` | 6.8846 | 6.7249 |
| `log_desc_words` | 4.9474 | 4.7650 |
| `log_title_words` | 1.4805 | 1.4826 |
| `exclam_count` | 0.3329 | 0.1760 |
| `uppercase_ratio` | 0.0453 | 0.0607 |
| `url_token_count` | 0.2364 | 0.3680 |
| `email_token_count` | 0.0304 | 0.0580 |
| `phone_token_count` | 0.0131 | 0.0580 |
| `digit_ratio` | 0.0121 | 0.0253 |
| `has_list_format` | 0.0025 | 0.0120 |
| `has_structured_headings` | 0.4132 | 0.4800 |
