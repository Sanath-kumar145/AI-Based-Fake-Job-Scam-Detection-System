# Phase 6J-6 — V2 Shadow Evaluation Rollback & Isolation Design

> **Status:** Design & offline-infrastructure document only. No live shadow deployment or production model switch exists. Active production model remains **V1 (`emscad-tfidf-v1.0`)**.

---

## 1. Why V1 Remains the Default

- V1 (`backend/ml/artifacts/serving_aligned_pipeline.joblib` + `backend/app/services/ml_service.py`) is the **only** model referenced by Flask routes and `analysis_service.py`.
- Neither `shadow_model_config.py`, `shadow_explanations.py`, nor `shadow_runner.py` is imported anywhere inside `backend/app/` or `frontend/src/`.
- `load_shadow_model_config()` **hard-rejects** any metadata file where `shadow_only` is not `true` or where `activate_in_production`, `promote_to_production`, or `replace_v1` is `true`.

---

## 2. Failure Isolation Guarantees

1. **Zero shared state:** Experimental models load in separate offline processes/scripts; they never touch `ml_service._CACHE`.
2. **Exception containment:** In `shadow_runner.run_shadow_comparison()`, every V2 prediction executes inside an isolated `try / except Exception` block after V1 has already produced its result. V2 crashes mark `status="failed_isolated"` without altering V1's score, classification, or warnings.
3. **No database or API coupling:** `shadow_runner.py` contains **zero** imports of Flask, PyMongo, MongoDB helpers, or API blueprints — it structurally cannot write predictions to MongoDB or leak experimental scores into user-facing API responses.
4. **Output directory confinement:** `_assert_phase6j6_path()` restricts shadow evaluation outputs strictly to `backend/ml/artifacts/phase6j6/` (gitignored).

---

## 3. Metadata & Artifact Verification Before Load

Every experimental model load performs these mandatory checks **before** calling `joblib.load()`:
1. Metadata JSON exists and parses cleanly as an object.
2. `shadow_only is True` and no forbidden activation flags are set.
3. `artifact` resolves strictly inside the allowed shadow root directory (blocks path traversal).
4. `feature_columns` matches `("title", "salary_range", "description")`.
5. `calibration_config.method` is in `{"none", "sigmoid", "isotonic"}` and matches `threshold_config.score_scale`.
6. `threshold_config.selection_source` and `selection_split_id` contain no `"test"` provenance (blocks test-derived thresholds).
7. Artifact SHA-256 checksum matches `artifact_sha256` both in config validation and immediately prior to `joblib.load()`.
8. Loaded model exposes `predict_proba()` and has binary class ordering `[0, 1]`.

---

## 4. Safe Disable / Rollback Procedure

- **Current offline state:** Simply do not invoke `python -m ml.evaluation.shadow_runner`; zero production traffic is affected.
- **Future online shadow deployment (when approved):**
  1. Gate invocation behind an explicit default-off environment flag (e.g., `SHADOW_EVAL_ENABLED=false`).
  2. Flipping `SHADOW_EVAL_ENABLED=false` immediately stops all experimental calls with zero V1 restart or rollback needed.
  3. Never block synchronous user HTTP requests on shadow execution (async worker or offline replay only).
  4. Never overwrite `serving_aligned_pipeline.joblib` or `metadata.json` — keep V1 immutable and version-pinned.

---

## 5. Mandatory Gates Before Any Future Production Consideration

1. Cleared independent modern real-world benchmark (Phase 6I-7 `READY_FOR_RESEARCH_ONLY` must advance first).
2. Fair head-to-head V1-vs-V2 comparison on zero-overlap modern data (not EMSCAD V2 test, where `71.5%` overlapped V1 train).
3. Acceptable modern precision, recall, F1, calibration (`ECE-10`, `Brier`, `LogLoss`), and FP/FN error review.
4. Data-driven hybrid scoring weight verification (Phase 6J-4 retained `H0`).
5. Consent, encrypted quarantine, RBAC distinct-human review, and human PII review operations deployed.
6. Explicit human sign-off and staged rollback rehearsal — **no automatic production promotion**.
