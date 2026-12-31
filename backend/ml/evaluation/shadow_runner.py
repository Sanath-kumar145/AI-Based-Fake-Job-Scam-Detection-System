r"""Offline-only shadow evaluation runner comparing V1 vs. experimental V2.

Phase 6J-7 adds independent prediction vs. explanation latency metrics
(`p50_ms`, `p95_ms`, `max_ms`, `mean_ms`), optional `include_explanations` and
`use_explanation_cache` flags, and isolated explanation exception handling.
All Phase 6J-6 isolation guarantees remain intact: zero Flask/PyMongo/DB/API
imports, V1 completely insulated from V2 failures, and outputs confined under
`backend/ml/artifacts/phase6j6/` (or caller-specified gitignored phase path).
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from app.models.analysis_model import CLASSIFICATION_GENUINE
from app.services.analysis_service import _combine_hybrid_result
from app.services.rules_engine import analyze_job_posting
from app.utils.analysis_validators import validate_analysis_payload
from ml.evaluation.evaluation_harness import (
    PHASE6B_CASES_PATH,
    PHASE6F_CASES_PATH,
    ThresholdConfig,
    map_probability_to_risk_score,
)
from ml.evaluation.shadow_explanations import extract_shadow_term_explanations
from ml.evaluation.shadow_model_config import (
    ShadowModelConfig,
    load_shadow_model_config,
    load_validated_shadow_model,
)
from ml.training.preprocess import SERVING_ALIGNED_COLUMNS, build_combined_text
from ml.training.train import ARTIFACTS_DIR

PHASE6J6_ARTIFACTS_DIR = ARTIFACTS_DIR / "phase6j6"
DEFAULT_OUTPUT_PATH = PHASE6J6_ARTIFACTS_DIR / "shadow_eval_phase6j6.json"

V1_MODEL_PATH = ARTIFACTS_DIR / "serving_aligned_pipeline.joblib"
V1_META_PATH = ARTIFACTS_DIR / "metadata.json"
V2_RAW_META_PATH = ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_raw_lr_v1.0.0_metadata.json"
V2_SIG_META_PATH = ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_sigmoid_lr_v1.0.0_metadata.json"

_V1_ADVISORY_THR = 0.50
_V1_FLOOR_THR = 0.69


def _assert_phase6j6_path(target: Path) -> None:
    resolved = target.resolve()
    if PHASE6J6_ARTIFACTS_DIR.resolve() not in resolved.parents:
        raise RuntimeError(f"Refusing to write outside phase6j6/: {resolved}")


def _build_serving_text(validated: dict[str, Any]) -> str:
    row = {
        "title": validated.get("job_title") or "",
        "salary_range": validated.get("salary_range") or "",
        "description": validated.get("job_description") or "",
    }
    return build_combined_text(row, SERVING_ALIGNED_COLUMNS)


def _latency_summary(samples_ms: list[float]) -> dict[str, float | int]:
    if not samples_ms:
        return {"samples": 0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0, "mean_ms": 0.0}
    arr = np.array(samples_ms, dtype=np.float64)
    return {
        "samples": len(samples_ms),
        "p50_ms": round(float(np.percentile(arr, 50)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "max_ms": round(float(arr.max()), 3),
        "mean_ms": round(float(arr.mean()), 3),
    }


def _expected_binary_label(case: dict[str, Any]) -> int | None:
    if "expected_label" in case and case["expected_label"] is not None:
        return int(case["expected_label"])
    exp_cls = case.get("expected_classification")
    if exp_cls is None:
        return None
    return 0 if exp_cls == CLASSIFICATION_GENUINE else 1


def run_shadow_comparison(
    cases: list[dict[str, Any]],
    *,
    suite_name: str,
    v1_model: Any,
    v1_version: str,
    v2_config: ShadowModelConfig | None,
    v2_model: Any | None,
    simulate_v2_error: bool = False,
    simulate_v2_explanation_error: bool = False,
    include_explanations: bool = True,
    use_explanation_cache: bool = True,
) -> dict[str, Any]:
    """Run V1 and experimental V2 independently on offline cases.

    V1 outputs are ALWAYS computed independently and NEVER influenced by V2.
    """
    records: list[dict[str, Any]] = []
    v1_pred_ms: list[float] = []
    v1_expl_ms: list[float] = []
    v1_total_ms: list[float] = []
    v2_pred_ms: list[float] = []
    v2_expl_ms: list[float] = []
    v2_total_ms: list[float] = []
    eval_total_ms: list[float] = []

    score_diffs: list[int] = []
    changed_classifications = 0
    v2_errors = 0
    v2_expl_errors = 0

    v1_fp = v1_fn = 0
    v2_fp = v2_fn = 0
    labelled_count = 0

    for case in cases:
        t_case_start = time.perf_counter()
        cid = str(case.get("id", "unknown"))
        validated, err = validate_analysis_payload(case["input"])
        if err or validated is None:
            records.append({"id": cid, "skipped": True, "reason": err or "invalid_payload"})
            continue

        rules_res = analyze_job_posting(validated)
        is_text = validated["source_type"] == "text"
        desc = (validated.get("job_description") or "").strip()
        comb = _build_serving_text(validated) if (is_text and len(desc) >= 25) else ""
        ml_eligible = bool(comb and len(comb.strip()) >= 25)

        # --- V1 Independent Production-Reference Path ---
        t_v1_pred = time.perf_counter()
        if ml_eligible:
            v1_prob = float(v1_model.predict_proba([comb])[0][1])
            v1_ml_score = round(v1_prob * 100)
            v1_out = _combine_hybrid_result(
                rules_res, v1_prob, v1_ml_score, v1_version, _V1_ADVISORY_THR, [], _V1_FLOOR_THR
            )
            v1_score = int(v1_out["risk_score"])
            v1_cls = str(v1_out["classification"])
        else:
            v1_prob = None
            v1_ml_score = None
            v1_score = int(rules_res["risk_score"])
            v1_cls = str(rules_res["classification"])
        d_v1_pred = (time.perf_counter() - t_v1_pred) * 1000.0
        v1_pred_ms.append(d_v1_pred)

        d_v1_expl = 0.0
        v1_terms: list[str] = []
        if include_explanations and ml_eligible:
            t_v1_e = time.perf_counter()
            v1_terms = [
                t.term
                for t in extract_shadow_term_explanations(
                    v1_model, comb, max_terms=3, use_cache=use_explanation_cache
                ).terms
            ]
            d_v1_expl = (time.perf_counter() - t_v1_e) * 1000.0
            v1_expl_ms.append(d_v1_expl)
        v1_total_ms.append(d_v1_pred + d_v1_expl)

        # --- V2 Isolated Experimental Shadow Path (NEVER alters V1) ---
        v2_entry: dict[str, Any] = {
            "experimental": True,
            "affects_production": False,
            "status": "skipped",
            "model_version": v2_config.model_version if v2_config else None,
            "ml_probability": None,
            "ml_score": None,
            "risk_score": None,
            "classification": None,
            "top_terms": [],
            "error": None,
            "explanation_error": None,
        }
        if v2_config is not None and v2_model is not None and ml_eligible:
            d_v2_pred = 0.0
            d_v2_expl = 0.0
            t_v2_p = time.perf_counter()
            try:
                if simulate_v2_error:
                    raise RuntimeError("Simulated experimental shadow failure.")
                v2_prob = float(v2_model.predict_proba([comb])[0][1])
                tc: ThresholdConfig = v2_config.threshold_config
                v2_ml_score = map_probability_to_risk_score(v2_prob, tc)
                v2_out = _combine_hybrid_result(
                    rules_res,
                    v2_prob,
                    v2_ml_score,
                    v2_config.model_version,
                    tc.advisory_threshold,
                    [],
                    tc.floor_threshold,
                )
                d_v2_pred = (time.perf_counter() - t_v2_p) * 1000.0
                v2_pred_ms.append(d_v2_pred)
                v2_entry.update(
                    {
                        "status": "ok",
                        "ml_probability": round(v2_prob, 4),
                        "ml_score": int(v2_ml_score),
                        "risk_score": int(v2_out["risk_score"]),
                        "classification": str(v2_out["classification"]),
                    }
                )
            except Exception as exc:
                d_v2_pred = (time.perf_counter() - t_v2_p) * 1000.0
                v2_pred_ms.append(d_v2_pred)
                v2_errors += 1
                v2_entry["status"] = "failed_isolated"
                v2_entry["error"] = f"{type(exc).__name__}: {exc}"

            # Explanation extraction isolated separately so it cannot lose a valid V2 prediction.
            if v2_entry["status"] == "ok" and include_explanations:
                t_v2_e = time.perf_counter()
                try:
                    if simulate_v2_explanation_error:
                        raise RuntimeError("Simulated explanation extraction failure.")
                    expl = extract_shadow_term_explanations(
                        v2_model, comb, max_terms=3, use_cache=use_explanation_cache
                    )
                    v2_entry["top_terms"] = [t.term for t in expl.terms]
                except Exception as exc:
                    v2_expl_errors += 1
                    v2_entry["explanation_error"] = f"{type(exc).__name__}: {exc}"
                finally:
                    d_v2_expl = (time.perf_counter() - t_v2_e) * 1000.0
                    v2_expl_ms.append(d_v2_expl)

            v2_total_ms.append(d_v2_pred + d_v2_expl)
        elif not ml_eligible:
            v2_entry["status"] = "skipped_rules_only"

        eval_total_ms.append((time.perf_counter() - t_case_start) * 1000.0)

        exp_lbl = _expected_binary_label(case)
        v1_pred_lbl = 0 if v1_cls == CLASSIFICATION_GENUINE else 1
        if exp_lbl is not None:
            labelled_count += 1
            if exp_lbl == 0 and v1_pred_lbl == 1:
                v1_fp += 1
            elif exp_lbl == 1 and v1_pred_lbl == 0:
                v1_fn += 1
            if v2_entry["status"] == "ok":
                v2_pred_lbl = 0 if v2_entry["classification"] == CLASSIFICATION_GENUINE else 1
                if exp_lbl == 0 and v2_pred_lbl == 1:
                    v2_fp += 1
                elif exp_lbl == 1 and v2_pred_lbl == 0:
                    v2_fn += 1

        cls_changed = False
        diff: int | None = None
        if v2_entry["status"] == "ok":
            diff = int(v2_entry["risk_score"]) - v1_score
            score_diffs.append(diff)
            if v2_entry["classification"] != v1_cls:
                cls_changed = True
                changed_classifications += 1

        records.append(
            {
                "id": cid,
                "expected_label": exp_lbl,
                "v1_production_reference": {
                    "model_version": v1_version,
                    "ml_probability": round(v1_prob, 4) if v1_prob is not None else None,
                    "ml_score": v1_ml_score,
                    "risk_score": v1_score,
                    "classification": v1_cls,
                    "top_terms": v1_terms,
                },
                "v2_experimental_shadow": v2_entry,
                "comparison": {
                    "risk_score_delta_v2_minus_v1": diff,
                    "classification_changed": cls_changed,
                },
            }
        )

    return {
        "suite_name": suite_name,
        "experimental": True,
        "affects_production": False,
        "writes_to_database": False,
        "include_explanations": include_explanations,
        "use_explanation_cache": use_explanation_cache,
        "total_cases": len(cases),
        "labelled_cases": labelled_count,
        "v1_metadata": {
            "model_version": v1_version,
            "advisory_threshold": _V1_ADVISORY_THR,
            "floor_threshold": _V1_FLOOR_THR,
        },
        "v2_metadata": {
            "model_version": v2_config.model_version if v2_config else None,
            "calibration_method": v2_config.calibration_method if v2_config else None,
            "score_scale": v2_config.threshold_config.score_scale if v2_config else None,
            "advisory_threshold": v2_config.threshold_config.advisory_threshold if v2_config else None,
            "floor_threshold": v2_config.threshold_config.floor_threshold if v2_config else None,
            "selection_source": v2_config.threshold_config.selection_source if v2_config else None,
        },
        "summary": {
            "compared_ml_eligible": len(score_diffs),
            "changed_classifications": changed_classifications,
            "mean_score_delta_v2_minus_v1": round(float(np.mean(score_diffs)), 2) if score_diffs else 0.0,
            "max_abs_score_delta": int(max(abs(d) for d in score_diffs)) if score_diffs else 0,
            "v2_isolated_errors": v2_errors,
            "v2_explanation_errors": v2_expl_errors,
            "v1_fp": v1_fp,
            "v1_fn": v1_fn,
            "v2_fp": v2_fp,
            "v2_fn": v2_fn,
            "v1_prediction_latency_ms": _latency_summary(v1_pred_ms),
            "v1_explanation_latency_ms": _latency_summary(v1_expl_ms),
            "v1_latency_ms": _latency_summary(v1_total_ms),
            "v2_prediction_latency_ms": _latency_summary(v2_pred_ms),
            "v2_explanation_latency_ms": _latency_summary(v2_expl_ms),
            "v2_latency_ms": _latency_summary(v2_total_ms),
            "total_shadow_eval_latency_ms": _latency_summary(eval_total_ms),
        },
        "case_comparisons": records,
    }


def run_default_offline_shadow_eval(output_path: Path = DEFAULT_OUTPUT_PATH) -> dict[str, Any]:
    """Execute offline V1 vs V2 raw & sigmoid shadow comparisons on Phase 6B & 6F."""
    _assert_phase6j6_path(output_path)

    v1_meta = json.loads(V1_META_PATH.read_text(encoding="utf-8"))
    v1_model = joblib.load(V1_MODEL_PATH)
    v1_version = str(v1_meta["model_version"])

    raw_cfg = load_shadow_model_config(V2_RAW_META_PATH)
    raw_model = load_validated_shadow_model(raw_cfg)
    sig_cfg = load_shadow_model_config(V2_SIG_META_PATH)
    sig_model = load_validated_shadow_model(sig_cfg)

    cases_6b = json.loads(PHASE6B_CASES_PATH.read_text(encoding="utf-8"))["cases"]
    cases_6f = json.loads(PHASE6F_CASES_PATH.read_text(encoding="utf-8"))["cases"]

    payload: dict[str, Any] = {
        "milestone": "Phase 6J-6",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "experimental": True,
        "affects_production": False,
        "writes_to_database": False,
        "disclaimer": (
            "Experimental offline shadow comparisons on synthetic diagnostic suites ONLY. "
            "MUST NOT be reported as real-world accuracy or used to affect production results."
        ),
        "runs": {
            "phase6b_vs_v2_raw": run_shadow_comparison(
                cases_6b, suite_name="phase6b_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=raw_cfg, v2_model=raw_model
            ),
            "phase6b_vs_v2_sigmoid": run_shadow_comparison(
                cases_6b, suite_name="phase6b_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=sig_cfg, v2_model=sig_model
            ),
            "phase6f_vs_v2_raw": run_shadow_comparison(
                cases_6f, suite_name="phase6f_modern_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=raw_cfg, v2_model=raw_model
            ),
            "phase6f_vs_v2_sigmoid": run_shadow_comparison(
                cases_6f, suite_name="phase6f_modern_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=sig_cfg, v2_model=sig_model
            ),
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    res = run_default_offline_shadow_eval()
    print(f"Phase 6J-6 shadow runner complete | runs={len(res['runs'])} | output={DEFAULT_OUTPUT_PATH}")
