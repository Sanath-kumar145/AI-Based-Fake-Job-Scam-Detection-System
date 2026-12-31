# Phase 6J-6 — Shadow Evaluation Infrastructure Readiness Report

- **Generated:** `2026-12-30`
- **Mode:** Offline shadow infrastructure only — **zero live shadow deployment, zero production code changes, zero model activation.**
- **Active Production Model:** `emscad-tfidf-v1.0` (`serving_aligned_pipeline.joblib`, unchanged)

---

## 1. Files Created

- `backend/ml/evaluation/shadow_model_config.py` — metadata-driven config loader & checksum-verified model loader (reuses `validate_v2_metadata_contract`).
- `backend/ml/evaluation/shadow_explanations.py` — tested reusable top-contributing-term extractor for raw `Pipeline` & `CalibratedClassifierCV` (reuses Phase 6H-3 prototype helpers).
- `backend/ml/evaluation/shadow_runner.py` — strictly offline shadow evaluation runner (zero Flask/PyMongo/DB/API imports).
- `backend/ml/reports/phase6j6_rollback_and_isolation.md` — rollback, failure isolation, metadata verification, and promotion-gate design.
- `backend/tests/test_phase6j6_shadow_infrastructure.py` — focused tests covering config validation, checksums, test-threshold rejection, explanations, failure isolation, and DB/API decoupling.
- `backend/ml/artifacts/phase6j6/shadow_eval_phase6j6.json` — gitignored experimental shadow comparison output.
- `backend/ml/reports/phase6j6_shadow_infrastructure_report.{md,json}` — this report.

---

## 2. Configuration Validation Results

- Both Phase 6H-2 metadata files validated and loaded cleanly:
  - `emscad-v2-shadow-raw-1.0.0` (`calibration_method="none"`, `score_scale="raw"`, `shadow_only=true`, SHA-256 verified)
  - `emscad-v2-shadow-sig-1.0.0` (`calibration_method="sigmoid"`, `score_scale="calibrated"`, `shadow_only=true`, SHA-256 verified)
- Hard-rejected cases verified by unit tests: missing metadata, malformed JSON, `shadow_only=false`, `activate_in_production=true`, SHA-256 mismatch, unsupported `model_type`, unsupported `feature_columns`, test-derived thresholds (`selection_source` / `selection_split_id`), and path traversal (`../`).

---

## 3. Calibrated Top-Contributing-Term Extraction Results

- Raw `Pipeline`: `supported=True, wrapper="pipeline", estimators_used=1`.
- Calibrated `CalibratedClassifierCV`: `supported=True, wrapper="calibrated_classifier_cv", estimators_used=4`, aggregated strictly by term string across inner folds respecting sigmoid slope direction (`a_ < 0`).
- Sample case (`phase6b` row 0): V1 `['income', 'hiring', 'experience required']`; V2 sigmoid `['hiring', 'experience required', 'income']`.
- Unsupported estimators safely return `supported=False, terms=()` without raising.
- Every explanation includes disclaimer: *"Experimental statistical feature contributions only — never proof that a job posting is fraudulent or genuine."*

---

## 4. Offline Shadow Runner Results *(Synthetic Diagnostic Suites — NOT Real-World Accuracy)*

| Run | ML-Eligible | Changed Cls | Mean Δ (`V2-V1`) | Max `|Δ|` | V2 Errors | V1 FP/FN | V2 FP/FN | V1 p50/p95 (ms) | V2 p50/p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `phase6b_vs_v2_raw` | 33 | 3 | `+0.48` | 14 | 0 | `2/3` | `2/4` | `21.1 / 70.0` | `23.0 / 70.3` |
| `phase6b_vs_v2_sigmoid` | 33 | 3 | `+0.42` | 30 | 0 | `2/3` | `2/4` | `20.8 / 49.7` | `94.3 / 191.8` |
| `phase6f_vs_v2_raw` | 26 | 0 | `+0.23` | 5 | 0 | `0/3` | `0/3` | `46.8 / 58.7` | `51.2 / 71.2` |
| `phase6f_vs_v2_sigmoid` | 26 | 1 | `-1.31` | 8 | 0 | `0/3` | `0/4` | `20.3 / 38.3` | `89.5 / 142.1` |

*(Latency includes `extract_shadow_term_explanations()` calling `get_feature_names_out()` across 4 inner calibrated estimators; prediction-only calibrated inference was `4.36ms` p50 in Phase 6H-2.)*

---

## 5. Rollback & Isolation Guarantees

- Zero production imports of `shadow_model_config`, `shadow_explanations`, or `shadow_runner` in `backend/app/` or `frontend/src/`.
- AST-verified zero imports of `flask`, `pymongo`, `app.extensions`, or `app.routes` inside `shadow_runner.py`.
- Simulated V2 crash (`simulate_v2_error=True`) verified V1 output remains byte-for-byte identical while V2 records `status="failed_isolated"`.
- Output confinement guard restricts writes strictly to `backend/ml/artifacts/phase6j6/`.
- Full rollback procedure documented in [phase6j6_rollback_and_isolation.md](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/reports/phase6j6_rollback_and_isolation.md).

---

## 6. Remaining Limitations

- No live shadow traffic runner is deployed; all shadow evaluation runs strictly offline.
- Calling `get_feature_names_out()` across 4 inner `CalibratedClassifierCV` estimators adds noticeable latency (`~90ms` p50) and should be cached per pipeline before any future online shadow mode.
- Production V2 promotion remains blocked by lack of a cleared independent modern real-world dataset (Phase 6I-7 `READY_FOR_RESEARCH_ONLY`).
