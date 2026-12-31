# JobShield AI — Phase 6H-3: V2 Shadow Integration Compatibility & Evaluation Readiness Report

> **Generated:** `2026-12-30`  
> **Status:** Complete (audit + isolated prototype only). **V2 is NOT activated.** V1 (`emscad-tfidf-v1.0`) remains the active production model.

---

## 1. Shadow Artifact Audit

Inspected live artifacts under `backend/ml/artifacts/v2_shadow/` (gitignored):

| Property | `v2_shadow_raw_lr_v1.0.0.joblib` | `v2_shadow_sigmoid_lr_v1.0.0.joblib` |
| --- | --- | --- |
| Wrapper Type | `Pipeline` (`tfidf`, `clf`) | `CalibratedClassifierCV` (`4` inner estimators) |
| `classes_` Ordering | `[0, 1]` (`binary_0_1_ordered=True`) | `[0, 1]` (`binary_0_1_ordered=True` on outer & all `4` inner) |
| Inner Vocab / Coef | `30,000` / `(1, 30000)` | `4 ×` (`30,000` / `(1, 30000)`) |
| Sigmoid Calibrators | `none` | `a ∈ [-1.9481, -1.3074]`, `b ∈ [0.7179, 1.1603]` (`a < 0` ⇒ higher logit ⇒ higher fraud prob) |
| Feature Columns | `["title", "salary_range", "description"]` | `["title", "salary_range", "description"]` |
| Dataset & Split Refs | `emscad-v2-cand-1.0.0` (verified SHA-256) | `emscad-v2-cand-1.0.0` (verified SHA-256) |
| Val-Selected Thresholds | `raw`: `adv=0.47`, `floor=0.66` (`validation_split`) | `calibrated`: `adv=0.20`, `floor=0.38` (`validation_split`) |
| V1 `_extract_top_contributing_terms()` | Works (`['money', 'work home', 'experience required']`) | **Returns `[]` (no `.named_steps`)** |

---

## 2. Calibrated Explanation Compatibility Design

- **Issue confirmed:** Production `ml_service._extract_top_contributing_terms()` checks `pipeline.named_steps.get("tfidf")`, returning `[]` for `CalibratedClassifierCV`.
- **Isolated prototype ([shadow_integration_prototype.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/shadow_integration_prototype.py)):**
  1. Preserves exact V1 `Pipeline` parity (verified identical output on V1 and `v2_raw`).
  2. For `CalibratedClassifierCV`, iterates `calibrated_classifiers_`, checks `classes == [0, 1]`, checks sklearn sigmoid slope sign (`sign = +1` when `a_ < 0`), extracts `val * coef` per inner estimator, and **aggregates by token string (never column index)** because each inner fold builds its own `vocabulary_`.
  3. **Live verification on scam sample:**
     - `v2_raw`: `ml_probability=0.9381`, `ml_score=94`, `top_terms=['money', 'work home', 'experience required']`
     - `v2_sig`: `ml_probability=0.8976`, `ml_score=95`, `top_terms=['money', 'work home', 'experience required']`

---

## 3. Metadata-Driven Score Mapping Design

Implemented and tested in `validate_v2_metadata_contract()`:
- **Required fields:** `model_version`, `artifact`, `artifact_sha256`, `shadow_only`, `dataset_version`, `feature_columns`, `calibration_config`, `validation_operating_points.threshold_config`.
- **Safety guards:**
  - Blocks `shadow_only=True` metadata when `allow_shadow_for_production=True` (cannot silently override V1!).
  - Enforces `score_scale` matches `calibration_config.method` (`"none" ↔ "raw"`, `"sigmoid"|"isotonic" ↔ "calibrated"`).
  - Enforces `validation_cv` / `validation_split` provenance (rejects `"test"`).
  - Enforces `(0, 1)` bounds and `floor_threshold >= advisory_threshold`.
  - Verifies exact `artifact_sha256` before trusting a loaded artifact.
  - Rejects unsupported `feature_columns` (e.g., `company_name`).
  - **Missing/malformed metadata fallback:** Keep V1 active or fall back cleanly to `rules-only` with logged exception class name only.
- **Mapping:** `ml_probability` stays the calibrated probability; `ml_score` (0–100) uses piecewise-linear monotone scaling anchored at `(t_adv, t_floor)` (`[0, t_adv)→[0, 49]`, `[t_adv, t_floor)→[50, 68]`, `[t_floor, 1.0]→[69, 100]`).

---

## 4. Hybrid Scoring Compatibility Study

- **Existing hybrid formula:** `text_risk = max(ml_score, keyword_score)` with experimental weights `text 0.45 + url 0.25 + email 0.15 + salary 0.07 + contact 0.08 + payment_bonus (12)` and corroboration cap (`rules_score < 40 → max 69`).
- **Compatibility:** Once `ml_score` is mapped via validation-selected `(t_adv, t_floor)`, calibrated V2 plugs into the exact same hybrid contract **without** changing `url_score`, `email_score`, `salary_score`, `contact_score`, `payment_bonus`, risk bands (`0–39`, `40–69`, `70–100`), or API response fields (`confidence: null` remains honest).
- **Requires fresh validation before promotion:** The Phase 3D.1 corroboration floor formula (`40 + (ml_score - 69) * 0.60`) was calibrated on raw scores; with piecewise-mapped `ml_score`, `prob >= floor_threshold` already maps cleanly to `>= 69`, so verify boundary scores on an independent real-world dataset before altering `analysis_service.py`.

---

## 5. Independent Evaluation Limitations

- Phase 6H-2 confirmed **`1,124` V2 test rows (`71.5%`) appeared in V1's training split** — ruling out any fair head-to-head V1-vs-V2 held-out comparison on `v2_test`.
- **Future evaluation strategy:** Build a newly sourced, group-disjoint modern evaluation set (first-party consented/redacted admin-verified reports + audited external modern postings), hold it strictly untouched from both V1 and V2 training, report category-level metrics across all 9 Phase 6E taxonomy categories, audit FPs (clerical/hard negatives) and FNs (modern scams), and track `Brier`, `LogLoss`, `ECE-10`, and reliability bins alongside `PR-AUC`/`F1`.

---

## 6. Integration Safety Plan *(Design Only — Not Implemented)*

1. **Feature flag:** Add opt-in `ML_V2_SHADOW_ENABLED=False` (default off) keeping V1 as the default production model and response authority.
2. **Shadow-only execution:** Run V2 alongside V1 inside a guarded `try/except`, logging **only** `{model_version, score_scale, ml_probability, ml_score, latency_ms, error_class}` (no raw job text or PII).
3. **Safe fallback:** Any V2 load/schema/SHA/prediction failure silently falls back to V1 (and V1 failure falls back to `rules-only`).
4. **Latency monitoring:** Alert if warm p95 exceeds SLA (measured CPU baseline: `p50=4.361 ms`, `p95=6.160 ms` for 4-estimator `CalibratedClassifierCV`).
5. **Rollback:** Keep V1 artifact and `metadata.json` intact; rollback is an instant env toggle (`ML_V2_SHADOW_ENABLED=False`, or revert `ML_MODEL_PATH`/`ML_METADATA_PATH`).

---

## 7. Test Results, Files & Preservation Confirmation

- **Focused suite (`test_shadow_integration_compat.py` + `test_v2_shadow_artifacts.py` + `test_v2_dataset_prep.py` + `test_evaluation_harness.py` + `test_ml_service.py`):** **`50 passed in 35.37s`** (`0` failed).
- **Files created:**
  - [shadow_integration_prototype.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/shadow_integration_prototype.py)
  - [test_shadow_integration_compat.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/tests/test_shadow_integration_compat.py)
  - [phase6h3_shadow_integration_readiness_report.md](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/phase6h3_shadow_integration_readiness_report.md)
  - [phase6h3_shadow_integration_readiness_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/phase6h3_shadow_integration_readiness_report.json)
- **Production files, artifacts, and datasets inspected:** `ml_service.py`, `analysis_service.py`, `rules_engine.py`, `analysis_routes.py`, `analysis_validators.py`, `train_v2_shadow.py`, `evaluation_harness.py`, `phase6h2_shadow_training_report.md`, and `v2_shadow/*` metadata/artifacts.
- **Confirmed unchanged:** `ml_service.py`, `analysis_service.py`, `rules_engine.py`, API routes/validators, frontend files, MongoDB schemas, V1 artifacts (`2026-12-29`), shadow artifacts, original CSV, Phase 6H-1 dataset/splits, thresholds, and hybrid weights. No Git commits or pushes.

*Stopping here for your review.*
