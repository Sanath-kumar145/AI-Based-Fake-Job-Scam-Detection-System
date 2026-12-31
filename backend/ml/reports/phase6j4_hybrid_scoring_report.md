# Phase 6J-4 — Hybrid ML + Rules Scoring Improvement Audit

- **Generated:** `2026-12-30T10:45:34.343709+00:00`
- **Mode:** Offline evaluation & experimentation only. Zero production weights, thresholds, or inference code modified.
- **Synthetic Disclaimer:** Phase 6B (`39` cases) and Phase 6F (`27` cases) are **synthetic diagnostic suites** evaluated separately from EMSCAD (`2012–2014`) and MUST NOT be merged or claimed as real-world performance.

---

## 1. Audited Live Scoring Architecture

- **Active Hybrid (`analysis_service._combine_hybrid_result`):** `text=0.45` (`max(ml_score, keyword_score)`), `url=0.25`, `email=0.15`, `salary=0.07`, `contact=0.08`, `+12` payment bonus when critical payment flag co-occurs with `email>=65` or `contact>=80`. Soft Suspicious floor `40 + (ml_score - 69)*0.60` when `ml_prob >= 0.69`, capped at `69` if `rules_score < 40`. Advisory warning at `ml_prob >= 0.50`.
- **Rules Engine (`rules_engine.py`):** Text mode `keyword=0.42, url=0.23, email=0.15, salary=0.12, contact=0.08` (`+12` bonus); URL-only mode `url=0.65, email=0.20, contact=0.15`. Word-boundary + clause-scoped negation.
- **Confirmed Structural Friction:** (1) `contact_risk=64` duplicates `email_score=82` on free consumer email; (2) `ml_floor` forces `AD-01`/`AD-02` (`rules=5`) straight into `Suspicious`; (3) active single critical payment keywords (`M2-RA-02`, `RF-04`) drop to `13–15/100` when domain/email match.

---

## 2. Synthetic Diagnostic Benchmark Results *(Separate — NOT Real-World Accuracy)*

### A. Phase 6B Synthetic (`n=39`)

| Strategy | Prec | Rec | F1 | PR-AUC | Exact 3-Class | FP | FN | FP IDs | FN IDs | p50 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
| `H0_current_v1_baseline` | 0.9048 | 0.8636 | 0.8837 | 0.9768 | `31/39` | 2 | 3 | AD-01, AD-02 | WT-03, RF-04, EW-01 | 4.306 |
| `H1_strong_evidence_floor` | 0.9130 | 0.9545 | 0.9333 | 0.9816 | `33/39` | 2 | 1 | AD-01, AD-02 | WT-03 | 3.965 |
| `H2_duplicate_signal_suppression` | 0.9048 | 0.8636 | 0.8837 | 0.9725 | `30/39` | 2 | 3 | AD-01, AD-02 | WT-03, RF-04, EW-01 | 3.545 |
| `H3_weak_vs_strong_ml_guard` | 0.9500 | 0.8636 | 0.9048 | 0.9835 | `32/39` | 1 | 3 | AD-02 | WT-03, RF-04, EW-01 | 3.541 |
| `H4_confidence_aware_blend` | 1.0000 | 0.8636 | 0.9268 | 0.9930 | `33/39` | 0 | 3 | — | WT-03, RF-04, EW-01 | 3.143 |
| `H5_missing_signal_neutral` | 0.9048 | 0.8636 | 0.8837 | 0.9743 | `31/39` | 2 | 3 | AD-01, AD-02 | WT-03, RF-04, EW-01 | 3.212 |
| `H6_combined_h1_h2_h3` | 0.9545 | 0.9545 | 0.9545 | 0.9921 | `33/39` | 1 | 1 | AD-02 | WT-03 | 2.805 |

### B. Phase 6F Modern Synthetic (`n=27` scored)

| Strategy | Prec | Rec | F1 | PR-AUC | Exact 3-Class | FP | FN | FP IDs | FN IDs | p50 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
| `H0_current_v1_baseline` | 1.0000 | 0.8125 | 0.8966 | 0.9901 | `18/27` | 0 | 3 | — | M2-RA-02, M2-MA-02, M2-ID-02 | 3.633 |
| `H1_strong_evidence_floor` | 1.0000 | 0.9375 | 0.9677 | 1.0000 | `20/27` | 0 | 1 | — | M2-MA-02 | 3.408 |
| `H2_duplicate_signal_suppression` | 1.0000 | 0.7500 | 0.8571 | 0.9901 | `16/27` | 0 | 4 | — | M2-FR-02, M2-RA-02, M2-MA-02, M2-ID-02 | 3.469 |
| `H3_weak_vs_strong_ml_guard` | 1.0000 | 0.8125 | 0.8966 | 0.9901 | `18/27` | 0 | 3 | — | M2-RA-02, M2-MA-02, M2-ID-02 | 3.416 |
| `H4_confidence_aware_blend` | 1.0000 | 0.8125 | 0.8966 | 0.9901 | `18/27` | 0 | 3 | — | M2-RA-02, M2-MA-02, M2-ID-02 | 3.385 |
| `H5_missing_signal_neutral` | 1.0000 | 0.8125 | 0.8966 | 0.9931 | `18/27` | 0 | 3 | — | M2-RA-02, M2-MA-02, M2-ID-02 | 2.717 |
| `H6_combined_h1_h2_h3` | 1.0000 | 0.8750 | 0.9333 | 1.0000 | `18/27` | 0 | 2 | — | M2-FR-02, M2-MA-02 | 2.886 |

---

## 3. EMSCAD V2 Text-Only Evaluation *(Metadata Absent — Separate)*

### Validation (`n=1,572`)

| Strategy | Prec | Rec | F1 | PR-AUC | FP | FN |
|---|---:|---:|---:|---:|---:|---:|
| `H0_current_v1_baseline` | 0.7222 | 0.5493 | 0.6240 | 0.7206 | 15 | 32 |
| `H1_strong_evidence_floor` | 0.7091 | 0.5493 | 0.6190 | 0.7187 | 16 | 32 |
| `H2_duplicate_signal_suppression` | 0.7222 | 0.5493 | 0.6240 | 0.7206 | 15 | 32 |
| `H3_weak_vs_strong_ml_guard` | 0.7222 | 0.5493 | 0.6240 | 0.7206 | 15 | 32 |
| `H4_confidence_aware_blend` | 0.9615 | 0.3521 | 0.5155 | 0.6356 | 1 | 46 |
| `H5_missing_signal_neutral` | 0.8537 | 0.4930 | 0.6250 | 0.7200 | 6 | 36 |
| `H6_combined_h1_h2_h3` | 0.7091 | 0.5493 | 0.6190 | 0.7187 | 16 | 32 |

### Post-Selection Untouched Held-Out Test (`n=1,572`)

| Strategy | Prec | Rec | F1 | PR-AUC | FP | FN |
|---|---:|---:|---:|---:|---:|---:|
| `H0_current_v1_baseline` | 0.6852 | 0.5139 | 0.5873 | 0.6471 | 17 | 35 |
| `H6_combined_h1_h2_h3` | 0.6379 | 0.5139 | 0.5692 | 0.6399 | 21 | 35 |

---

## 4. Candidate Decision

- **Decision:** **`RETAIN_EXISTING_HYBRID_SCORING`**
- **Rationale:** H6 vs H0: Phase 6B F1 0.8837->0.9545, Phase 6F F1 0.8966->0.9333, EMSCAD val F1 0.6240->0.6190 (FP 15->16). Results across synthetic suites and EMSCAD validation are mixed/inconclusive; retain existing hybrid scoring without modification.

---

## 5. Limitations

- EMSCAD lacks `company_name`, `website`, `contact_email`, `application_link`, and `job_url`; metadata rules cannot be validated on EMSCAD.
- Phase 6B (`39`) and Phase 6F (`27`) are small, author-written synthetic diagnostic suites and cannot establish real-world production weights.
- Production V1 hybrid scoring remains active and unchanged.
