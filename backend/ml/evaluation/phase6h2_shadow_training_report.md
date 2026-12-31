# JobShield AI — Phase 6H-2: Shadow V2 Calibrated Training & Gate Evaluation

> **Generated:** `2026-12-30T09:26:15.450008+00:00`  
> **Dataset:** `emscad-v2-cand-1.0.0` (`sha256=5FB3712034BC7870B448D5CCB80462FC20DD00150F8FF5A66E53C7889B5AAB35`)  
> **Scope:** Shadow training ONLY. **V1 remains the active production model.** Production artifacts, thresholds, weights, and `ml_service.py` were **not** modified.

---

## 1. V1 vs. V2 Data Overlap Verification (Mandatory)

- **V2 test rows that appeared in V1 train:** **`1124`**
- **Fair V1-vs-V2 held-out comparison possible on V2 test?** **`False`**
- **Finding:** V1 trained on rows that appear inside the V2 test split — therefore V2 test CANNOT be used as an unseen comparison benchmark for V1. V1 historical metrics must be reported separately.

| V2 Split \ V1 Split (rows) | `v1_train` | `v1_val` | `v1_test` |
| --- | ---: | ---: | ---: |
| `v2_train` | 5625 | 1123 | 1113 |
| `v2_validation` | 1111 | 242 | 219 |
| `v2_test` | 1124 | 208 | 240 |

---

## 2. Validation-Only Operating-Point Selection

| Candidate | Scale | Advisory Thr | Floor Thr | F1-Oriented (`thr / P / R / F1`) | Precision-Oriented (`>=0.85`) | Recall-Oriented (`>=0.70`) |
| --- | --- | ---: | ---: | --- | --- | --- |
| `candidate_a_raw` | `raw` | `0.47` | `0.66` | `0.47` / 0.6761 / 0.6761 / 0.6761 | `0.67` (P=0.8571, R=0.507) | `0.40` (P=0.5319, R=0.7042) |
| `candidate_b_sigmoid` | `calibrated` | `0.20` | `0.38` | `0.20` / 0.64 / 0.6761 / 0.6575 | `0.51` (P=0.9189, R=0.4789) | `0.19` (P=0.6098, R=0.7042) |

---

## 3. Final Untouched V2 Test Results *(Evaluated Once — Zero Tuning)*

| Candidate | Thr | Acc | Prec | Rec | F1 | Spec | FPR | FNR | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Prev | Mean Pred | CM `(TN,FP,FN,TP)` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `candidate_a_raw` | 0.66 | 0.9695 | 0.7727 | 0.4722 | 0.5862 | 0.9933 | 0.0067 | 0.5278 | 0.6557 | 0.9425 | 0.0348 | 0.153 | 0.083 | 0.0458 | 0.1288 | `(1490,10,38,34)` |
| `candidate_b_sigmoid` | 0.38 | 0.9669 | 0.7 | 0.4861 | 0.5738 | 0.99 | 0.01 | 0.5139 | 0.6388 | 0.9438 | 0.0252 | 0.0957 | 0.0078 | 0.0458 | 0.0471 | `(1485,15,37,35)` |

### Latency Check (Single-Case Warm CPU Inference, Synthetic Samples)

| Candidate | Samples | p50 (ms) | p95 (ms) | Mean (ms) |
| --- | ---: | ---: | ---: | ---: |
| `candidate_a_raw` | 33 | 0.536 | 0.595 | 0.544 |
| `candidate_b_sigmoid` | 33 | 4.361 | 6.16 | 4.632 |

---

## 4. Separate Synthetic Benchmark Diagnostics *(NOT Real-World Accuracy)*

| Candidate | Suite | Scored | Acc | Prec | Rec | F1 | Exact 3-Class | FP IDs | FN IDs |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `candidate_a_raw` | `phase6b_synthetic` | 39 | 0.8462 | 0.9 | 0.8182 | 0.8572 | `30/39` | AD-01, AD-04 | WT-03, RF-04, EW-01, EW-02 |
| `candidate_a_raw` | `phase6f_modern_synthetic` | 27 | 0.8889 | 1.0 | 0.8125 | 0.8966 | `18/27` | none | M2-RA-02, M2-MA-02, M2-ID-02 |
| `candidate_b_sigmoid` | `phase6b_synthetic` | 39 | 0.8462 | 0.9 | 0.8182 | 0.8572 | `30/39` | AD-01, AD-04 | WT-03, RF-04, EW-01, EW-02 |
| `candidate_b_sigmoid` | `phase6f_modern_synthetic` | 27 | 0.8519 | 1.0 | 0.75 | 0.8571 | `17/27` | none | M2-FR-02, M2-RA-02, M2-MA-02, M2-ID-02 |

---

## 5. Shadow Artifacts & SHA-256 Hashes *(Gitignored under `v2_shadow/`)*

- **`candidate_a_raw`:** `ml\artifacts\v2_shadow\v2_shadow_raw_lr_v1.0.0.joblib` (`94716439A55F433FA4CDFAFB6AA576D80009CE27F54F1F08DF3EBA201B348AB0`), metadata `ml\artifacts\v2_shadow\v2_shadow_raw_lr_v1.0.0_metadata.json` (`8377845F16F557FEBFB61A6054207FEF8FA53EF0BA5E0864BA93DD44B1B9069F`)
- **`candidate_b_sigmoid`:** `ml\artifacts\v2_shadow\v2_shadow_sigmoid_lr_v1.0.0.joblib` (`CB606ABCC8FF3642E83C80D10FD7569AF240AC2E4B39AFACB3E0C84B36BCF804`), metadata `ml\artifacts\v2_shadow\v2_shadow_sigmoid_lr_v1.0.0_metadata.json` (`BE15DEE5703FAAB1A6092306FAA8556CDBFFF1FD95D176D2EAA43B06974C2497`)

---

## 6. Readiness Verdict & Limitations

- **Readiness status:** **Shadow candidates are ready for further offline review / integration engineering (explanation extraction + metadata-driven threshold loading), NOT yet ready to replace V1 for production real-world scam detection.**
- **Why:** Candidate B (`v2_shadow_sigmoid_lr`) cleanly validates Platt calibration (`ECE-10`, `Brier`, `LogLoss`), group-disjoint inner folds, and piecewise risk-score mapping — **but** it is still trained purely on 2012–2014 EMSCAD text without modern Telegram/WhatsApp/crypto/UPI scams or `company_name`/URL/email features.
- **Production V1 artifacts:** untouched and remain active.
