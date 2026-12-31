# Phase 6J-2 — Offline Feature, Negation & Regularization Ablation Report

- **Generated:** `2026-12-30T10:30:33.790552+00:00`
- **Dataset:** `emscad-v2-cand-1.0.0` (`sha256=5FB3712034BC7870B448D5CCB80462FC20DD00150F8FF5A66E53C7889B5AAB35`)
- **Split Metadata SHA-256:** `9E83FBC4926941F7D2A3D4604097177F2008685267A005CBF44C713F1A9A6AAC`
- **Random State:** `42`
- **Test Set Isolation:** Held-out `test` split (`1,572` rows) was **never** used for CV, vectorization, calibration, threshold selection, error analysis, or candidate selection.
- **Production Status:** V1 active model and Phase 6H-2 shadow artifacts **unchanged**. Zero candidates activated.

---

## 1. Controlled Ablation Results — 5-Fold `dual_gate_grouped` CV (Strictly `train ∪ validation`, `n=9,433`)

| Experiment | Prep / Feat | ngram / min_df / C / wt | Cal | PR-AUC | ROC-AUC | F1@0.50 | Prec | Rec | Brier | LogLoss | ECE-10 | FP | FN | CV (s) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `exp01_baseline_existing_w12_m2_c2_bal` | existing / word_only | `(1, 2)` / `2` / `2.0` / `balanced` | raw | 0.6445±0.0251 | 0.9211 | 0.5921 | 0.6556 | 0.5445 | 0.0354 | 0.1582 | 0.0861 | 126 | 195 | 29.8 |
| `exp02_baseline_existing_sigmoid` | existing / word_only | `(1, 2)` / `2` / `2.0` / `balanced` | sig | 0.6378±0.0260 | 0.9194 | 0.5576 | 0.8573 | 0.4160 | 0.0250 | 0.1008 | 0.0078 | 31 | 250 | 196.6 |
| `exp03_negation_w12_m2_c2_bal` | negation_preserving / word_only | `(1, 2)` / `2` / `2.0` / `balanced` | raw | 0.6444±0.0260 | 0.9213 | 0.6015 | 0.6698 | 0.5515 | 0.0354 | 0.1582 | 0.0862 | 120 | 192 | 37.0 |
| `exp04_negation_w12_m2_c2_bal_40k` | negation_preserving / word_only | `(1, 2)` / `2` / `2.0` / `balanced` | raw | 0.6499±0.0284 | 0.9224 | 0.6053 | 0.6907 | 0.5445 | 0.0348 | 0.1573 | 0.0859 | 109 | 195 | 37.5 |
| `exp05_negation_w12_m2_c2_bal_sigmoid` | negation_preserving / word_only | `(1, 2)` / `2` / `2.0` / `balanced` | sig | 0.6373±0.0252 | 0.9194 | 0.5584 | 0.8608 | 0.4160 | 0.0250 | 0.1007 | 0.0070 | 30 | 250 | 96.9 |
| `exp06_negation_w11_m2_c2_bal` | negation_preserving / word_only | `(1, 1)` / `2` / `2.0` / `balanced` | raw | 0.6169±0.0323 | 0.9109 | 0.5614 | 0.5697 | 0.5609 | 0.0396 | 0.1682 | 0.0918 | 186 | 188 | 13.6 |
| `exp07_negation_w12_m1_c2_bal` | negation_preserving / word_only | `(1, 2)` / `1` / `2.0` / `balanced` | raw | 0.6455±0.0269 | 0.9206 | 0.6011 | 0.6648 | 0.5538 | 0.0354 | 0.1584 | 0.0864 | 123 | 191 | 34.9 |
| `exp08_negation_w12_m3_c2_bal` | negation_preserving / word_only | `(1, 2)` / `3` / `2.0` / `balanced` | raw | 0.6449±0.0259 | 0.9212 | 0.5975 | 0.6626 | 0.5491 | 0.0353 | 0.1581 | 0.0862 | 124 | 193 | 19.3 |
| `exp09_existing_w11_m2_c2_bal` | existing / word_only | `(1, 1)` / `2` / `2.0` / `balanced` | raw | 0.6141±0.0312 | 0.9096 | 0.5642 | 0.5699 | 0.5656 | 0.0397 | 0.1685 | 0.0917 | 187 | 186 | 7.9 |
| `exp10_existing_w12_m3_c2_bal` | existing / word_only | `(1, 2)` / `3` / `2.0` / `balanced` | raw | 0.6430±0.0251 | 0.9212 | 0.5880 | 0.6525 | 0.5398 | 0.0354 | 0.1581 | 0.0859 | 127 | 197 | 18.6 |
| `exp11_negation_w12_m2_c05_bal` | negation_preserving / word_only | `(1, 2)` / `2` / `0.5` / `balanced` | raw | 0.6206±0.0289 | 0.9147 | 0.5741 | 0.5568 | 0.5960 | 0.0641 | 0.2646 | 0.1814 | 205 | 173 | 18.4 |
| `exp12_negation_w12_m2_c10_bal` | negation_preserving / word_only | `(1, 2)` / `2` / `1.0` / `balanced` | raw | 0.6339±0.0266 | 0.9188 | 0.5825 | 0.6084 | 0.5655 | 0.0464 | 0.2036 | 0.1285 | 161 | 186 | 18.4 |
| `exp13_existing_w12_m2_c10_bal` | existing / word_only | `(1, 2)` / `2` / `1.0` / `balanced` | raw | 0.6329±0.0263 | 0.9186 | 0.5907 | 0.6118 | 0.5773 | 0.0463 | 0.2035 | 0.1284 | 162 | 181 | 21.0 |
| `exp14_negation_w12_m2_c2_unweighted` | negation_preserving / word_only | `(1, 2)` / `2` / `2.0` / `none` | raw | 0.6260±0.0277 | 0.9141 | 0.2674 | 0.9700 | 0.1564 | 0.0304 | 0.1192 | 0.0225 | 2 | 361 | 18.8 |
| `exp15_existing_w12_m2_c2_unweighted` | existing / word_only | `(1, 2)` / `2` / `2.0` / `none` | raw | 0.6247±0.0272 | 0.9137 | 0.2668 | 0.9575 | 0.1564 | 0.0304 | 0.1192 | 0.0227 | 3 | 361 | 18.5 |
| `exp16_word_plus_char_neg_c10_bal` | negation_preserving / word_plus_char | `(1, 2)` / `2` / `1.0` / `balanced` | raw | 0.6384±0.0262 | 0.9180 | 0.6024 | 0.6214 | 0.5913 | 0.0389 | 0.1665 | 0.0931 | 159 | 175 | 116.0 |
| `exp17_word_plus_char_neg_c10_bal_sigmoid` | negation_preserving / word_plus_char | `(1, 2)` / `2` / `1.0` / `balanced` | sig | 0.6333±0.0252 | 0.9159 | 0.5520 | 0.8531 | 0.4113 | 0.0253 | 0.1026 | 0.0092 | 33 | 252 | 425.7 |

---

## 2. Single `train → validation` Split Metrics & Latency (`n_val=1,572`, Threshold Selected on Validation)

| Experiment | Val Adv/Floor Thr | Val Prec | Val Rec | Val F1 | Val PR-AUC | Val Brier | Val ECE-10 | Train (s) | p50 (ms) | p95 (ms) | Neg Phrases Kept |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `exp01_baseline_existing_w12_m2_c2_bal` | `0.47/0.66` | 0.8409 | 0.5211 | 0.6435 | 0.7283 | 0.0330 | 0.0918 | 9.18 | 2.587 | 3.581 | 0/8 |
| `exp02_baseline_existing_sigmoid` | `0.2/0.38` | 0.8043 | 0.5211 | 0.6325 | 0.7177 | 0.0220 | 0.0120 | 21.95 | 12.170 | 20.250 | 0/8 |
| `exp03_negation_w12_m2_c2_bal` | `0.47/0.65` | 0.8444 | 0.5352 | 0.6552 | 0.7368 | 0.0328 | 0.0916 | 5.42 | 0.779 | 1.234 | 2/8 |
| `exp04_negation_w12_m2_c2_bal_40k` | `0.49/0.6` | 0.8261 | 0.5352 | 0.6496 | 0.7385 | 0.0321 | 0.0921 | 7.62 | 1.424 | 3.140 | 2/8 |
| `exp05_negation_w12_m2_c2_bal_sigmoid` | `0.2/0.37` | 0.8085 | 0.5352 | 0.6441 | 0.7235 | 0.0217 | 0.0123 | 13.01 | 6.395 | 9.116 | 2/8 |
| `exp06_negation_w11_m2_c2_bal` | `0.44/0.64` | 0.8125 | 0.5493 | 0.6555 | 0.7054 | 0.0365 | 0.0982 | 3.44 | 1.312 | 2.554 | 0/8 |
| `exp07_negation_w12_m1_c2_bal` | `0.48/0.66` | 0.8444 | 0.5352 | 0.6552 | 0.7341 | 0.0328 | 0.0917 | 5.08 | 0.791 | 1.242 | 2/8 |
| `exp08_negation_w12_m3_c2_bal` | `0.46/0.63` | 0.8261 | 0.5352 | 0.6496 | 0.7292 | 0.0330 | 0.0920 | 3.59 | 0.874 | 1.488 | 2/8 |
| `exp09_existing_w11_m2_c2_bal` | `0.44/0.61` | 0.7843 | 0.5634 | 0.6557 | 0.7014 | 0.0367 | 0.0979 | 1.32 | 0.771 | 1.097 | 0/8 |
| `exp10_existing_w12_m3_c2_bal` | `0.47/0.66` | 0.8409 | 0.5211 | 0.6435 | 0.7306 | 0.0329 | 0.0914 | 3.39 | 0.750 | 1.296 | 0/8 |
| `exp11_negation_w12_m2_c05_bal` | `0.52/0.68` | 0.9189 | 0.4789 | 0.6296 | 0.6831 | 0.0632 | 0.1870 | 3.25 | 0.770 | 1.276 | 2/8 |
| `exp12_negation_w12_m2_c10_bal` | `0.51/0.58` | 0.7193 | 0.5775 | 0.6406 | 0.7107 | 0.0447 | 0.1340 | 3.37 | 0.836 | 1.314 | 2/8 |
| `exp13_existing_w12_m2_c10_bal` | `0.49/0.7` | 0.9189 | 0.4789 | 0.6296 | 0.7063 | 0.0449 | 0.1340 | 3.62 | 0.767 | 1.326 | 0/8 |
| `exp14_negation_w12_m2_c2_unweighted` | `0.1/0.19` | 0.9211 | 0.4930 | 0.6422 | 0.6760 | 0.0286 | 0.0220 | 3.34 | 0.963 | 1.450 | 2/8 |
| `exp15_existing_w12_m2_c2_unweighted` | `0.11/0.19` | 0.9189 | 0.4789 | 0.6296 | 0.6723 | 0.0287 | 0.0247 | 3.38 | 0.718 | 1.135 | 0/8 |
| `exp16_word_plus_char_neg_c10_bal` | `0.57/0.57` | 0.7288 | 0.6056 | 0.6615 | 0.7292 | 0.0357 | 0.0990 | 17.55 | 2.931 | 5.438 | 2/8 |
| `exp17_word_plus_char_neg_c10_bal_sigmoid` | `0.22/0.36` | 0.8125 | 0.5493 | 0.6555 | 0.7154 | 0.0221 | 0.0119 | 88.66 | 15.568 | 25.507 | 2/8 |

---

## 3. Candidate Selection Decision (Before Any Test Evaluation)

- **Decision:** **`exp04_negation_w12_m2_c2_bal_40k`**
- **Rule:** `cv_train_val PR-AUC >= baseline + 0.005, F1 >= baseline - 0.005, ECE <= baseline + 0.01`
- **Best raw candidate:** `exp04_negation_w12_m2_c2_bal_40k` (`Δ CV PR-AUC = +0.0054`, beats baseline: `True`)
- **Best sigmoid candidate:** `exp02_baseline_existing_sigmoid` (`Δ CV PR-AUC = +0.0000`, beats baseline: `False`)
- **Rationale:** Best raw (exp04_negation_w12_m2_c2_bal_40k, CV PR-AUC=0.6499) vs baseline (0.6445); best sigmoid (exp02_baseline_existing_sigmoid, CV PR-AUC=0.6378) vs baseline (0.6378). Candidate 'exp04_negation_w12_m2_c2_bal_40k' cleared the improvement gate for offline consideration.

---

## 4. Post-Selection Untouched Held-Out Test Evaluation (`n=1,572`, Evaluated Once)

| Candidate | Floor Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | FP | FN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `exp01_baseline_existing_w12_m2_c2_bal` | 0.66 | 0.7727 | 0.4722 | 0.5862 | 0.6557 | 0.9425 | 0.0348 | 0.1530 | 0.0830 | 10 | 38 |
| `exp02_baseline_existing_sigmoid` | 0.38 | 0.7000 | 0.4861 | 0.5738 | 0.6388 | 0.9438 | 0.0252 | 0.0957 | 0.0078 | 15 | 37 |
| `exp04_negation_w12_m2_c2_bal_40k` | 0.60 | 0.7200 | 0.5000 | 0.5902 | 0.6595 | 0.9420 | 0.0341 | 0.1519 | 0.0826 | 14 | 36 |

---

## 5. Validation Error Analysis (Strongest Candidate: `exp04_negation_w12_m2_c2_bal_40k`, `thr=0.6`)

- **False Positives (`8`):** admin/data-entry=`1`, remote=`2`, long>1500=`0`, negation-fee clause=`0`, has_salary=`2`, label_conflict=`0`
- **False Negatives (`33`):** admin/data-entry=`2`, remote=`1`, long>1500=`8`, negation-fee clause=`1`, has_salary=`6`, label_conflict=`0`

---

## 6. Key Limitations

- All experiments use `2012–2014` EMSCAD text (`4.54%` fraud prevalence, `500` total positive rows) without modern Telegram/WhatsApp/crypto/UPI scams.
- Results cannot claim real-world performance on modern recruitment platforms.
- No model was activated; V1 remains active production model.
