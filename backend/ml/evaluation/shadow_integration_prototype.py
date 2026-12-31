r"""Phase 6H-3 read-only V2 shadow integration compatibility prototype.

Kept strictly inside `backend/ml/evaluation/` — production `ml_service.py` is
NOT modified. Provides:
  1. `inspect_model_structure()` — audits class ordering, wrapper type, vocab
     size, coef shapes, and sigmoid calibrator parameters.
  2. `extract_top_contributing_terms_compat()` — extracts top fraud-indicative
     n-grams safely from BOTH plain `Pipeline` (V1 / raw V2) AND
     `CalibratedClassifierCV` (calibrated V2), aggregating by **term string**
     (never column index) because inner CV folds have distinct vocabularies.
  3. `validate_v2_metadata_contract()` — strictly validates metadata schema,
     threshold bounds/provenance, calibration config, feature columns, and
     artifact SHA-256 while ensuring V2 shadow metadata cannot silently override
     production V1 settings.
  4. `score_with_metadata()` — computes `ml_probability` and operational
     `ml_score` using the Phase 6G harness mapping.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from ml.evaluation.evaluation_harness import (
    ThresholdConfig,
    map_probability_to_risk_score,
)
from ml.training.prepare_v2_dataset import compute_sha256

REQUIRED_METADATA_KEYS = (
    "model_version",
    "artifact",
    "artifact_sha256",
    "shadow_only",
    "dataset_version",
    "feature_columns",
    "calibration_config",
    "validation_operating_points",
)
VALID_CAL_METHODS = frozenset({"none", "sigmoid", "isotonic"})
SUPPORTED_FEATURE_COLUMNS = ("title", "salary_range", "description")


def inspect_model_structure(model: Any) -> dict[str, Any]:
    """Return structural audit facts for a Pipeline or CalibratedClassifierCV."""
    classes = [int(c) for c in getattr(model, "classes_", [])]
    info: dict[str, Any] = {
        "model_type": type(model).__name__,
        "classes": classes,
        "binary_0_1_ordered": classes == [0, 1],
    }

    if hasattr(model, "named_steps"):
        tfidf = model.named_steps.get("tfidf")
        clf = model.named_steps.get("clf")
        info["wrapper"] = "pipeline"
        info["vocab_size"] = len(tfidf.vocabulary_) if tfidf is not None else 0
        info["coef_shape"] = list(clf.coef_.shape) if clf is not None and hasattr(clf, "coef_") else None
        info["n_inner_estimators"] = 1
        return info

    if hasattr(model, "calibrated_classifiers_"):
        inner_details: list[dict[str, Any]] = []
        for idx, cc in enumerate(model.calibrated_classifiers_):
            est = getattr(cc, "estimator", None)
            tfidf = est.named_steps.get("tfidf") if est is not None and hasattr(est, "named_steps") else None
            clf = est.named_steps.get("clf") if est is not None and hasattr(est, "named_steps") else None
            cal = cc.calibrators[0] if getattr(cc, "calibrators", None) else None
            inner_details.append(
                {
                    "index": idx,
                    "classes": [int(c) for c in getattr(cc, "classes", [])],
                    "vocab_size": len(tfidf.vocabulary_) if tfidf is not None else 0,
                    "coef_shape": list(clf.coef_.shape) if clf is not None and hasattr(clf, "coef_") else None,
                    "sigmoid_a": round(float(cal.a_), 4) if cal is not None and hasattr(cal, "a_") else None,
                    "sigmoid_b": round(float(cal.b_), 4) if cal is not None and hasattr(cal, "b_") else None,
                }
            )
        info["wrapper"] = "calibrated_classifier_cv"
        info["n_inner_estimators"] = len(inner_details)
        info["inner_estimators"] = inner_details
        return info

    info["wrapper"] = "unknown"
    return info


def _single_pipeline_term_contribs(pipeline: Any, text: str) -> dict[str, float]:
    tfidf = pipeline.named_steps.get("tfidf")
    clf = pipeline.named_steps.get("clf")
    if tfidf is None or clf is None or not hasattr(clf, "coef_"):
        return {}
    classes = [int(c) for c in getattr(clf, "classes_", [])]
    if classes and classes != [0, 1]:
        return {}
    vec = tfidf.transform([text])
    if vec.nnz == 0:
        return {}
    coefs = clf.coef_[0]
    feature_names = tfidf.get_feature_names_out()
    contribs: dict[str, float] = {}
    for col_idx, val in zip(vec.indices.tolist(), vec.data.tolist()):
        score = float(val * coefs[col_idx])
        if score != 0.0:
            contribs[str(feature_names[col_idx])] = score
    return contribs


def extract_top_contributing_terms_compat(
    model: Any, text: str, max_terms: int = 3
) -> list[str]:
    """Safely extract top positive-class (fraud) TF-IDF n-grams.

    Supports both:
      - Plain `Pipeline(tfidf, clf)` (V1 & raw V2)
      - `CalibratedClassifierCV` wrapping inner `Pipeline(tfidf, clf)` folds

    Aggregates contributions strictly by **term string** (not column index) to
    handle distinct inner-fold vocabularies, and verifies class ordering [0, 1]
    plus sklearn sigmoid slope direction (`a_ < 0` => higher logit => higher fraud prob).
    """
    if not text or max_terms <= 0:
        return []
    top_classes = [int(c) for c in getattr(model, "classes_", [])]
    if top_classes and top_classes != [0, 1]:
        return []

    if hasattr(model, "named_steps"):
        contribs = _single_pipeline_term_contribs(model, text)
        positives = [(t, s) for t, s in contribs.items() if s > 0.0]
        positives.sort(key=lambda pair: (-pair[1], pair[0]))
        return [t for t, _ in positives[:max_terms]]

    if hasattr(model, "calibrated_classifiers_"):
        cc_list = model.calibrated_classifiers_
        if not cc_list:
            return []
        totals: dict[str, float] = defaultdict(float)
        used = 0
        for cc in cc_list:
            cc_classes = [int(c) for c in getattr(cc, "classes", [])]
            if cc_classes and cc_classes != [0, 1]:
                continue
            est = getattr(cc, "estimator", None)
            if est is None or not hasattr(est, "named_steps"):
                continue
            sign = 1.0
            cal = cc.calibrators[0] if getattr(cc, "calibrators", None) else None
            if cal is not None and hasattr(cal, "a_"):
                # sklearn SigmoidCalibration uses 1 / (1 + exp(a * f + b)):
                # a < 0 means larger f yields higher class-1 probability.
                sign = 1.0 if float(cal.a_) < 0.0 else -1.0
            contribs = _single_pipeline_term_contribs(est, text)
            for term, score in contribs.items():
                totals[term] += sign * score
            used += 1
        if used == 0:
            return []
        positives = [(t, s / used) for t, s in totals.items() if s > 0.0]
        positives.sort(key=lambda pair: (-pair[1], pair[0]))
        return [t for t, _ in positives[:max_terms]]

    return []


def validate_v2_metadata_contract(
    meta: dict[str, Any],
    *,
    artifact_path: Path | None = None,
    allow_shadow_for_production: bool = False,
) -> ThresholdConfig:
    """Validate candidate V2 metadata strictly before loading or scoring.

    Prevents malformed metadata, test-derived thresholds, wrong hashes, or
    shadow-only artifacts from silently overriding V1 production behavior.
    """
    if not isinstance(meta, dict):
        raise ValueError("Metadata must be a JSON object.")
    missing = [k for k in REQUIRED_METADATA_KEYS if k not in meta]
    if missing:
        raise ValueError(f"Metadata missing required keys: {missing}.")

    if meta["shadow_only"] is True and allow_shadow_for_production:
        raise ValueError("Shadow-only V2 metadata cannot override production V1 settings.")

    if tuple(meta["feature_columns"]) != SUPPORTED_FEATURE_COLUMNS:
        raise ValueError(
            f"Unsupported feature_columns {meta['feature_columns']!r}; "
            f"expected {list(SUPPORTED_FEATURE_COLUMNS)!r}."
        )

    cal_cfg = meta["calibration_config"]
    if not isinstance(cal_cfg, dict) or cal_cfg.get("method") not in VALID_CAL_METHODS:
        raise ValueError(f"Invalid calibration_config: {cal_cfg!r}.")

    op = meta["validation_operating_points"]
    if not isinstance(op, dict) or "threshold_config" not in op:
        raise ValueError("validation_operating_points.threshold_config is required.")
    tc = op["threshold_config"]
    if not isinstance(tc, dict):
        raise ValueError("threshold_config must be a dict.")

    expected_scale = "raw" if cal_cfg["method"] == "none" else "calibrated"
    if tc.get("score_scale") != expected_scale:
        raise ValueError(
            f"score_scale {tc.get('score_scale')!r} does not match calibration method "
            f"{cal_cfg['method']!r} (expected {expected_scale!r})."
        )

    cfg = ThresholdConfig(
        score_scale=tc["score_scale"],
        advisory_threshold=float(tc["advisory_threshold"]),
        floor_threshold=float(tc["floor_threshold"]),
        selection_source=str(tc["selection_source"]),
        selection_split_id=str(tc["selection_split_id"]),
    )

    if artifact_path is not None:
        if not artifact_path.is_file():
            raise ValueError(f"Artifact file not found: {artifact_path}")
        actual_sha = compute_sha256(artifact_path)
        if actual_sha != meta["artifact_sha256"]:
            raise ValueError(
                f"Artifact SHA-256 mismatch for {artifact_path.name}: "
                f"expected {meta['artifact_sha256']}, got {actual_sha}."
            )

    return cfg


def score_with_metadata(model: Any, meta: dict[str, Any], text: str) -> dict[str, Any]:
    """Read-only scoring helper pairing calibrated probability with mapped risk score."""
    cfg = validate_v2_metadata_contract(meta)
    prob = float(model.predict_proba([text])[0][1])
    ml_score = map_probability_to_risk_score(prob, cfg)
    terms = extract_top_contributing_terms_compat(model, text, max_terms=3)
    return {
        "model_version": meta["model_version"],
        "score_scale": cfg.score_scale,
        "ml_probability": round(prob, 4),
        "ml_score": ml_score,
        "top_terms": terms,
        "advisory_triggered": prob >= cfg.advisory_threshold,
        "floor_triggered": prob >= cfg.floor_threshold,
    }
