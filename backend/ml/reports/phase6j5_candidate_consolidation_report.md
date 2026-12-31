# Phase 6J-5 — V2 Candidate Consolidation & Promotion Readiness Report

- **Generated:** `2026-12-30T10:50:07.811276+00:00`
- **Mode:** Consolidation only — **zero retraining, zero test-set tuning, zero production changes.**
- **Selected Development Direction:** **`RETAIN_V1_AND_CONTINUE_EXPERIMENTS`**
- **Active Production Model:** `emscad-tfidf-v1.0` (unchanged)
- **Synthetic Disclaimer:** Phase 6B (`39` cases) and Phase 6F (`27` scored) are **synthetic diagnostic suites** — never combined with EMSCAD or claimed as real-world performance.

---

## 1. Consolidated Candidate Inventory

| Candidate | Status | Dataset / Split | Calibration | Artifact SHA-256 (prefix) |
|---|---|---|---|---|
| `v1_serving_aligned_lr` | ACTIVE_PRODUCTION | `emscad-v1.0 (11,005 dedup)` / serving_hash 7860/1573/1572 | none (raw balanced LR) | `E0D04C5CD38A...` |
| `v2_shadow_raw_lr` | RETAINED_OFFLINE_SHADOW | `emscad-v2-cand-1.0.0` / dual_gate_grouped 7861/1572/1572 | none (raw balanced LR, C=2.0, 30k) | `94716439A55F...` |
| `v2_shadow_sigmoid_lr` | RETAINED_OFFLINE_SHADOW | `emscad-v2-cand-1.0.0` / dual_gate_grouped 7861/1572/1572 | Platt sigmoid (4 inner group-disjoint folds) | `CB606ABCC8FF...` |
| `neg40k_raw_lr` | EXPERIMENTAL_OFFLINE_NOT_ACTIVATED | `emscad-v2-cand-1.0.0` / dual_gate_grouped 7861/1572/1572 | none (negation-preserving, 40k) | `C431E4D7B0BD...` |
| `neg40k_sigmoid_lr` | NOT_PROMOTED_BELOW_GATE | `emscad-v2-cand-1.0.0` / dual_gate_grouped 7861/1572/1572 | Platt sigmoid (negation-preserving, 40k) | `DBE6D1C7B71A...` |
| `hybrid_H1_strong_evidence_floor` | HYPOTHESIS_FOR_MODERN_DATA | `rules + V1/V2 text` / Phase 6B / 6F / EMSCAD val | n/a (scoring rule) | `n/a` |
| `hybrid_H5_missing_signal_neutral` | HYPOTHESIS_FOR_MODERN_DATA | `rules + V1/V2 text` / Phase 6B / 6F / EMSCAD val | n/a (scoring rule) | `n/a` |

---

## 2. Fair Comparison Boundaries

| Comparison | Comparable? | Reason |
|---|:---:|---|
| V1 single-split test vs. V2 shadow test | **No** | 1,124 V2 test rows (71.5%) appeared inside V1 train (Phase 6H-2). |
| V2 raw vs. V2 sigmoid vs. neg40k raw vs. neg40k sigmoid | **Yes** | Identical emscad-v2-cand-1.0.0 dataset, SHA-256, dual_gate_grouped splits, and seed=42. |
| EMSCAD metrics vs. Phase 6B/6F synthetic suites | **No** | Different origins (2012-2014 vs. synthetic), sizes, and fraud prevalence (4.5% vs. 56-59%). |
| Phase 6B (39 cases) vs. Phase 6F (27 scored) | **No** | Distinct synthetic diagnostic categories and case designs; reported separately. |

---

## 3. Consolidated ML Metrics *(Strictly Separated by Evaluation Boundary)*

### A. 5-Fold `dual_gate_grouped` CV (`train ∪ validation`, `n=9,433`)

| Model | PR-AUC | ROC-AUC | F1@0.50 | Brier | LogLoss | ECE-10 | FP / FN |
|---|---:|---:|---:|---:|---:|---:|---:|
| `baseline_v2_raw` | 0.6445±0.0251 | 0.9211 | 0.5921 | 0.0354 | 0.1582 | 0.0861 | 126 / 195 |
| `baseline_v2_sigmoid` | 0.6378±0.0260 | 0.9194 | 0.5576 | 0.0250 | 0.1008 | 0.0078 | 31 / 250 |
| `neg40k_raw` | 0.6499±0.0284 | 0.9224 | 0.6053 | 0.0348 | 0.1573 | 0.0859 | 109 / 195 |
| `neg40k_sigmoid` | 0.6394±0.0255 | 0.9200 | 0.5614 | 0.0249 | 0.1002 | 0.0081 | 29 / 249 |

### B. Validation Split (`n=1,572`, `emscad-v2-cand-1.0.0`)

| Model / Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | FP / FN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_v2_raw_066` (`0.66`) | 0.8409 | 0.5211 | 0.6435 | 0.7283 | 0.9592 | 0.0330 | 0.1504 | 0.0918 | 7 / 34 |
| `baseline_v2_sigmoid_038` (`0.38`) | 0.8043 | 0.5211 | 0.6325 | 0.7177 | 0.9579 | 0.0220 | 0.0853 | 0.0120 | 9 / 34 |
| `neg40k_raw_048` (`0.48`) | 0.6912 | 0.6620 | 0.6763 | 0.7385 | 0.9608 | 0.0321 | 0.1488 | 0.0921 | 21 / 24 |
| `neg40k_sigmoid_020` (`0.20`) | 0.6447 | 0.6901 | 0.6667 | 0.7274 | 0.9591 | 0.0216 | 0.0840 | 0.0146 | 27 / 22 |
| `neg40k_sigmoid_038` (`0.38`) | 0.8085 | 0.5352 | 0.6441 | 0.7274 | 0.9591 | 0.0216 | 0.0840 | 0.0146 | 9 / 33 |

### C. Untouched Held-Out Test Split (`n=1,572`, Post-Selection Only)

| Model / Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | FP / FN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_v2_raw_066` (`0.66`) | 0.7727 | 0.4722 | 0.5862 | 0.6557 | 0.9425 | 0.0348 | 0.1530 | 0.0830 | 10 / 38 |
| `baseline_v2_sigmoid_038` (`0.38`) | 0.7000 | 0.4861 | 0.5738 | 0.6388 | 0.9438 | 0.0252 | 0.0957 | 0.0078 | 15 / 37 |
| `neg40k_raw_048` (`0.48`) | 0.6000 | 0.5833 | 0.5915 | 0.6595 | 0.9420 | 0.0341 | 0.1519 | 0.0826 | 28 / 30 |
| `neg40k_sigmoid_020` (`0.20`) | 0.5455 | 0.6667 | 0.6000 | 0.6433 | 0.9428 | 0.0249 | 0.0951 | 0.0120 | 40 / 24 |
| `neg40k_sigmoid_038` (`0.38`) | 0.7143 | 0.4861 | 0.5785 | 0.6433 | 0.9428 | 0.0249 | 0.0951 | 0.0120 | 14 / 37 |

### D. Synthetic Diagnostic Benchmarks *(Separate — NOT Real-World Performance)*

| Suite | Model | Acc/F1 | Prec | Rec | Exact 3-Class | FP / FN |
|---|---|---:|---:|---:|---:|---:|
| `phase6b_synthetic` | `V1_hybrid_H0` | F1=0.8837 | 0.9048 | 0.8636 | `31/39` | 2 / 3 |
| `phase6b_synthetic` | `V2_raw_shadow` | F1=0.8572 | 0.9000 | 0.8182 | `30/39` | 2 / 4 |
| `phase6b_synthetic` | `V2_sigmoid_shadow` | F1=0.8572 | 0.9000 | 0.8182 | `30/39` | 2 / 4 |
| `phase6f_modern_synthetic` | `V1_hybrid_H0` | F1=0.8966 | 1.0000 | 0.8125 | `18/27` | 0 / 3 |
| `phase6f_modern_synthetic` | `V2_raw_shadow` | F1=0.8966 | 1.0000 | 0.8125 | `18/27` | 0 / 3 |
| `phase6f_modern_synthetic` | `V2_sigmoid_shadow` | F1=0.8571 | 1.0000 | 0.7500 | `17/27` | 0 / 4 |

---

## 4. Hybrid Scoring Consolidation (`H0` vs. `H1` vs. `H5`)

| Strategy | Phase 6B F1 (FP/FN) | Phase 6F F1 (FP/FN) | EMSCAD Val F1 (FP/FN) | Finding |
|---|---:|---:|---:|---|
| `H0_current_v1_baseline` | 0.8837 (`2/3`) | 0.8966 (`0/3`) | 0.6240 (`15/32`) | Retained active baseline. |
| `H1_strong_evidence_floor` | 0.9333 (`2/1`) | 0.9677 (`0/1`) | 0.6190 (`16/32`) | Strong synthetic lift (6B/6F); minor EMSCAD val FP +1. Re-test on modern real-world data. |
| `H5_missing_signal_neutral` | 0.8837 (`2/3`) | 0.8966 (`0/3`) | 0.6250 (`6/36`) | Neutral on synthetic; cut EMSCAD val FPs 15->6 (+4 FN). Re-test on modern real-world data. |

---

## 5. V2 Promotion Readiness Gates

### Research Readiness (`4/4` met)

- **[PASS]** `reproducible_scripts_and_seeds` — Deterministic seed=42, pinned SHA-256 dataset & split manifests.
- **[PASS]** `leakage_resistant_grouped_cv` — dual_gate_grouped StratifiedGroupKFold (Phase 6D-2, 6H-1, 6J-2, 6J-3).
- **[PASS]** `calibration_reliability_documented` — Platt sigmoid cuts ECE-10 ~10x (0.083->0.008) with reliability bins.
- **[PASS]** `negative_and_inconclusive_results_recorded` — Rejected unigrams, C=0.5/1.0, unweighted, word+char, H4, H6.

### Shadow Readiness (`2/5` met)

- **[PENDING]** `metadata_driven_threshold_loading` — Phase 6H-3 prototype validated; not yet wired into ml_service.py.
- **[PENDING]** `calibrated_top_term_extraction` — Phase 6H-3 prototype verified; V1 ml_service.py returns [] on CalibratedClassifierCV.
- **[PASS]** `latency_budget_verified` — Raw 0.54-1.62ms p50; sigmoid 4.36-7.94ms p50 (warm CPU).
- **[PASS]** `full_regression_suite_green` — 401 backend tests passing prior to Phase 6J-5.
- **[PENDING]** `rollback_and_shadow_isolation` — No feature-flagged dual-write shadow runner deployed yet.

### Production Readiness (`0/6` met)

- **[PENDING]** `independent_modern_real_world_benchmark` — Phase 6I-7 decision: READY_FOR_RESEARCH_ONLY; zero cleared modern real-world data.
- **[PENDING]** `fair_head_to_head_v1_vs_v2_comparison` — 1,124 V2 test rows (71.5%) appeared in V1 train (Phase 6H-2).
- **[PENDING]** `acceptable_modern_precision_recall_tradeoff` — EMSCAD lacks Telegram/WhatsApp/crypto/UPI scam examples.
- **[PENDING]** `fp_fn_review_on_real_modern_postings` — Only EMSCAD + small synthetic diagnostics available.
- **[PENDING]** `data_driven_hybrid_weight_calibration` — Active hybrid weights remain experimental (Phase 6J-4 retained H0).
- **[PENDING]** `consent_quarantine_rbac_and_human_pii_review` — Phase 6I-7: infrastructure not yet deployed.

---

## 6. Selected Development Direction

- **Decision:** **`RETAIN_V1_AND_CONTINUE_EXPERIMENTS`**
- **Rationale:** Offline EMSCAD research successfully validated Platt sigmoid calibration (~10x ECE-10 drop), ruled out weaker variants (unigrams, C=0.5/1.0, unweighted LR, word+char, H4, H6), and confirmed neg40k_sigmoid did not clear the +0.005 CV PR-AUC gate (+0.0016). Because Phase 6I-7 confirms no cleared independent modern real-world dataset is available yet (READY_FOR_RESEARCH_ONLY), V1 must remain active while V2 candidates stay offline until modern real-world validation exists.

### Immediate Safe Next Steps
1. Keep V1 active in production with unchanged scoring weights and thresholds.
2. Pursue manual, non-automated licensing outreach for *Anansi* (`arXiv:2602.24223`) and BBB Scam Tracker.
3. Complete Phase 6J shadow-serving engineering specs (metadata-driven thresholds + calibrated top-term extraction) without activating V2.
4. Re-test `v2_shadow_sigmoid_lr`, `neg40k_sigmoid`, `H1`, and `H5` once cleared independent modern real-world data is available.
