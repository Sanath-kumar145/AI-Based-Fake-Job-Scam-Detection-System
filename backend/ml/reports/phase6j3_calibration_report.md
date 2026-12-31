# Phase 6J-3 — Negation Candidate Calibration & Threshold Evaluation Report

- **Generated:** `2026-12-30T10:38:48.437932+00:00`
- **Candidate:** `exp04_negation_w12_m2_c2_bal_40k` (raw & Platt sigmoid-calibrated)
- **Dataset:** `emscad-v2-cand-1.0.0` (`sha256=5FB3712034BC7870B448D5CCB80462FC20DD00150F8FF5A66E53C7889B5AAB35`)
- **Random State:** `42` | **Inner Calibration Folds:** `4` (group-disjoint `StratifiedGroupKFold`)
- **Phase 6J-2 Reproducibility Match:** `True`
- **Test Set Isolation:** Held-out `test` split (`1,572` rows) was untouched until calibration, threshold selection, error analysis, and candidate decision were completed.
- **Production Status:** Active V1 model and Phase 6H-2 shadow artifacts **unchanged**. Zero candidates activated.

---

## 1. 5-Fold `dual_gate_grouped` CV (`train ∪ validation`, `n=9,433`)

| Model | PR-AUC | ROC-AUC | F1@0.50 | Brier | LogLoss | ECE-10 | Mean Pred | FP / FN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_v2_raw (6J-2 ref)` | 0.6445±0.0251 | 0.9211 | 0.5921 | 0.0354 | 0.1582 | 0.0861 | n/r | 126 / 195 |
| `baseline_v2_sigmoid (6J-2 ref)` | 0.6378±0.0260 | 0.9194 | 0.5576 | 0.0250 | 0.1008 | 0.0078 | n/r | 31 / 250 |
| `neg40k_raw` | 0.6499±0.0284 | 0.9224 | 0.6053 | 0.0348 | 0.1573 | 0.0859 | 0.1298 | 109 / 195 |
| `neg40k_sigmoid` | 0.6394±0.0255 | 0.9200 | 0.5614 | 0.0249 | 0.1002 | 0.0081 | 0.0453 | 29 / 249 |

---

## 2. Validation-Only Threshold Selection (`n_val=1,572`)

| Model | Objective | Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Mean Pred | Prev | FP / FN |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_v2_raw_ref_066` | — | `0.66` | 0.8409 | 0.5211 | 0.6435 | 0.7283 | 0.9592 | 0.0330 | 0.1504 | 0.0918 | 0.1342 | 0.0452 | 7 / 34 |
| `baseline_v2_sigmoid_ref_038` | — | `0.38` | 0.8043 | 0.5211 | 0.6325 | 0.7177 | 0.9579 | 0.0220 | 0.0853 | 0.0120 | 0.0477 | 0.0452 | 9 / 34 |
| `neg40k_raw_ref_066` | — | `0.66` | 0.8409 | 0.5211 | 0.6435 | 0.7385 | 0.9608 | 0.0321 | 0.1488 | 0.0921 | 0.1334 | 0.0452 | 7 / 34 |
| `neg40k_raw_balanced` | — | `0.48` | 0.6912 | 0.6620 | 0.6763 | 0.7385 | 0.9608 | 0.0321 | 0.1488 | 0.0921 | 0.1334 | 0.0452 | 21 / 24 |
| `neg40k_raw_hi_recall` | — | `0.43` | 0.6049 | 0.6901 | 0.6447 | 0.7385 | 0.9608 | 0.0321 | 0.1488 | 0.0921 | 0.1334 | 0.0452 | 32 / 22 |
| `neg40k_raw_hi_prec` | — | `0.73` | 0.9444 | 0.4789 | 0.6355 | 0.7385 | 0.9608 | 0.0321 | 0.1488 | 0.0921 | 0.1334 | 0.0452 | 2 / 37 |
| `neg40k_sigmoid_ref_038` | — | `0.38` | 0.8085 | 0.5352 | 0.6441 | 0.7274 | 0.9591 | 0.0216 | 0.0840 | 0.0146 | 0.0479 | 0.0452 | 9 / 33 |
| `neg40k_sigmoid_balanced` | — | `0.20` | 0.6447 | 0.6901 | 0.6667 | 0.7274 | 0.9591 | 0.0216 | 0.0840 | 0.0146 | 0.0479 | 0.0452 | 27 / 22 |
| `neg40k_sigmoid_hi_recall` | — | `0.19` | 0.6250 | 0.7042 | 0.6623 | 0.7274 | 0.9591 | 0.0216 | 0.0840 | 0.0146 | 0.0479 | 0.0452 | 30 / 21 |
| `neg40k_sigmoid_hi_prec` | — | `0.57` | 0.9444 | 0.4789 | 0.6355 | 0.7274 | 0.9591 | 0.0216 | 0.0840 | 0.0146 | 0.0479 | 0.0452 | 2 / 37 |

---

## 3. Reliability Table — `neg40k_raw` vs. `neg40k_sigmoid` (Validation)

| Bin | Raw Count | Raw Mean Pred | Raw Emp Rate | Sigmoid Count | Sigmoid Mean Pred | Sigmoid Emp Rate |
|---|---:|---:|---:|---:|---:|---:|
| `[0.0, 0.1]` | 929 | 0.0534 | 0.0011 | 1429 | 0.0164 | 0.0098 |
| `[0.1, 0.2]` | 387 | 0.1403 | 0.0129 | 67 | 0.1392 | 0.1194 |
| `[0.2, 0.3]` | 107 | 0.2387 | 0.0748 | 19 | 0.2398 | 0.4737 |
| `[0.3, 0.4]` | 60 | 0.3453 | 0.1333 | 13 | 0.3541 | 0.2308 |
| `[0.4, 0.5]` | 24 | 0.4458 | 0.1667 | 5 | 0.4381 | 0.6000 |
| `[0.5, 0.6]` | 19 | 0.5493 | 0.3684 | 4 | 0.5575 | 0.2500 |
| `[0.6, 0.7]` | 7 | 0.6535 | 0.5714 | 5 | 0.6437 | 0.8000 |
| `[0.7, 0.8]` | 8 | 0.7394 | 0.3750 | 9 | 0.7381 | 0.8889 |
| `[0.8, 0.9]` | 15 | 0.8456 | 1.0000 | 8 | 0.8343 | 1.0000 |
| `[0.9, 1.0]` | 16 | 0.9545 | 1.0000 | 13 | 0.9504 | 1.0000 |

---

## 4. Warm Single-Case CPU Latency

| Model | Samples | p50 (ms) | p95 (ms) | Mean (ms) |
|---|---:|---:|---:|---:|
| `baseline_v2_raw` | 40 | 1.622 | 2.340 | 1.711 |
| `baseline_v2_sigmoid` | 40 | 6.197 | 9.395 | 6.504 |
| `neg40k_raw` | 40 | 1.085 | 1.697 | 1.135 |
| `neg40k_sigmoid` | 40 | 7.941 | 13.367 | 8.413 |

---

## 5. Candidate Decision (Finalized Before Held-Out Test Evaluation)

- **Decision:** **`RETAIN_EXISTING_V2_CANDIDATES`**
- **Improves probability reliability over raw?** `True`
- **Beats existing V2 sigmoid baseline on CV (`>= +0.005 PR-AUC`)?** `False` (`Δ=+0.0016`)
- **Rationale:** Platt sigmoid calibration reduces ECE-10 from 0.0859 to 0.0081 (CV) and Brier from 0.0321 to 0.0216 (val). Compared to baseline V2 sigmoid CV PR-AUC (0.6378), neg40k_sigmoid achieved 0.6394 (delta=+0.0016). Difference vs existing V2 sigmoid baseline is below the +0.005 CV PR-AUC gate; retain existing V2 candidates without activation.

---

## 6. Post-Selection Untouched Held-Out Test Evaluation (`n=1,572`, Evaluated Once)

| Evaluation | Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Mean Pred | FP / FN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_v2_raw_ref_066` | `0.66` | 0.7727 | 0.4722 | 0.5862 | 0.6557 | 0.9425 | 0.0348 | 0.1530 | 0.0830 | 0.1288 | 10 / 38 |
| `baseline_v2_sigmoid_ref_038` | `0.38` | 0.7000 | 0.4861 | 0.5738 | 0.6388 | 0.9438 | 0.0252 | 0.0957 | 0.0078 | 0.0471 | 15 / 37 |
| `neg40k_raw_balanced` | `0.48` | 0.6000 | 0.5833 | 0.5915 | 0.6595 | 0.9420 | 0.0341 | 0.1519 | 0.0826 | 0.1278 | 28 / 30 |
| `neg40k_sigmoid_balanced` | `0.20` | 0.5455 | 0.6667 | 0.6000 | 0.6433 | 0.9428 | 0.0249 | 0.0951 | 0.0120 | 0.0468 | 40 / 24 |
| `neg40k_sigmoid_ref_038` | `0.38` | 0.7143 | 0.4861 | 0.5785 | 0.6433 | 0.9428 | 0.0249 | 0.0951 | 0.0120 | 0.0468 | 14 / 37 |

---

## 7. Validation Error Profile (`neg40k_sigmoid`, `thr=0.20`)

- **False Positives (`27`):** admin/data-entry=`12`, remote=`2`, salary=`5`, long>1500=`5`, negation/mixed-clause=`0`, label_conflict=`0`
- **False Negatives (`22`):** admin/data-entry=`0`, remote=`0`, salary=`3`, long>1500=`4`, negation/mixed-clause=`0`, label_conflict=`0`

---

## 8. Limitations

- All metrics are computed on `2012–2014` EMSCAD data (`4.54%` fraud prevalence) without modern Telegram/WhatsApp/crypto/UPI scams.
- Calibration improves EMSCAD probability reliability, **not** out-of-distribution modern scam recall.
- V1 remains active in production; no Phase 6J-3 candidate was activated.
