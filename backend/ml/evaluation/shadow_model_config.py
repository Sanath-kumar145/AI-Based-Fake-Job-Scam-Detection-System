r"""Safe metadata-driven configuration loader for experimental V2 shadow models.

Strictly isolated from production V1 serving configuration (`app.config` /
`ml_service.py`). Reuses `validate_v2_metadata_contract` from
`ml.evaluation.shadow_integration_prototype` without duplicating checks.

Guarantees:
  - Rejects missing, malformed, or unsupported metadata.
  - Rejects any metadata attempting to activate an experimental model in production.
  - Rejects test-derived threshold provenance.
  - Rejects artifact paths outside the allowed experimental shadow directory.
  - Verifies artifact SHA-256 checksum strictly BEFORE calling `joblib.load()`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib

from ml.evaluation.evaluation_harness import ThresholdConfig
from ml.evaluation.shadow_integration_prototype import (
    SUPPORTED_FEATURE_COLUMNS,
    VALID_CAL_METHODS,
    validate_v2_metadata_contract,
)
from ml.training.prepare_v2_dataset import compute_sha256
from ml.training.train import ARTIFACTS_DIR

DEFAULT_SHADOW_ROOT = ARTIFACTS_DIR / "v2_shadow"
_FORBIDDEN_PROD_FLAGS = ("activate_in_production", "promote_to_production", "replace_v1")
_SUPPORTED_MODEL_TYPES = frozenset({"logistic_regression", "pipeline", "calibrated_classifier_cv"})


@dataclass(frozen=True)
class ShadowModelConfig:
    """Validated, immutable configuration for an offline experimental shadow model."""

    model_version: str
    dataset_version: str
    artifact_path: Path
    artifact_sha256: str
    calibration_method: str
    feature_columns: tuple[str, ...]
    threshold_config: ThresholdConfig
    shadow_only: bool
    raw_metadata: dict[str, Any]


def load_shadow_model_config(
    metadata_path: Path,
    *,
    allowed_artifact_root: Path = DEFAULT_SHADOW_ROOT,
) -> ShadowModelConfig:
    """Load and strictly validate experimental shadow model metadata."""
    meta_path = Path(metadata_path)
    if not meta_path.is_file():
        raise ValueError(f"Shadow metadata file not found: {meta_path}")

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON in shadow metadata {meta_path.name}: {exc}") from exc

    if not isinstance(meta, dict):
        raise ValueError("Shadow metadata must be a JSON object.")

    # Block any attempt to promote/activate an experimental model in production.
    if meta.get("shadow_only") is not True:
        raise ValueError(
            "Experimental shadow metadata must set shadow_only=true; "
            "production activation is forbidden."
        )
    for flag in _FORBIDDEN_PROD_FLAGS:
        if meta.get(flag) is True:
            raise ValueError(
                f"Shadow metadata flag '{flag}=true' is forbidden in experimental config."
            )

    # Optional explicit model_type check (when present)
    raw_model_type = meta.get("model_type")
    if raw_model_type is not None and str(raw_model_type).strip().lower() not in _SUPPORTED_MODEL_TYPES:
        raise ValueError(f"Unsupported experimental model_type: {raw_model_type!r}.")

    # Resolve artifact path strictly within allowed_artifact_root (blocks path traversal).
    raw_artifact = meta.get("artifact")
    if not isinstance(raw_artifact, str) or not raw_artifact.strip():
        raise ValueError("Shadow metadata 'artifact' must be a non-empty filename string.")
    artifact_path = (meta_path.parent / raw_artifact.strip()).resolve()
    root_resolved = Path(allowed_artifact_root).resolve()
    if root_resolved not in artifact_path.parents:
        raise ValueError(
            f"Shadow artifact path {artifact_path} escapes allowed root {root_resolved}."
        )

    # Reject test-derived thresholds explicitly (belt-and-suspenders alongside ThresholdConfig).
    op = meta.get("validation_operating_points")
    tc = op.get("threshold_config") if isinstance(op, dict) else None
    if isinstance(tc, dict):
        sel_src = str(tc.get("selection_source", "")).lower()
        sel_id = str(tc.get("selection_split_id", "")).lower()
        if "test" in sel_src or "test" in sel_id:
            raise ValueError(
                f"Test-derived threshold rejected (selection_source={sel_src!r}, "
                f"selection_split_id={sel_id!r})."
            )

    # Reuse Phase 6H-3 contract validation (required keys, feature columns,
    # calibration/scale consistency, ThresholdConfig bounds, and artifact SHA-256).
    thr_cfg = validate_v2_metadata_contract(
        meta,
        artifact_path=artifact_path,
        allow_shadow_for_production=False,
    )

    cal_method = str(meta["calibration_config"]["method"])
    if cal_method not in VALID_CAL_METHODS:
        raise ValueError(f"Unsupported calibration method: {cal_method!r}.")

    return ShadowModelConfig(
        model_version=str(meta["model_version"]),
        dataset_version=str(meta["dataset_version"]),
        artifact_path=artifact_path,
        artifact_sha256=str(meta["artifact_sha256"]),
        calibration_method=cal_method,
        feature_columns=tuple(meta["feature_columns"]),
        threshold_config=thr_cfg,
        shadow_only=True,
        raw_metadata=meta,
    )


def load_validated_shadow_model(config: ShadowModelConfig) -> Any:
    """Re-verify artifact checksum and load an experimental shadow model read-only."""
    if config.shadow_only is not True:
        raise ValueError("Refusing to load non-shadow config via shadow loader.")
    if config.feature_columns != SUPPORTED_FEATURE_COLUMNS:
        raise ValueError(f"Unsupported feature_columns: {config.feature_columns!r}.")
    if not config.artifact_path.is_file():
        raise ValueError(f"Shadow artifact missing: {config.artifact_path}")

    actual_sha = compute_sha256(config.artifact_path)
    if actual_sha != config.artifact_sha256:
        raise ValueError(
            f"SHA-256 mismatch before load for {config.artifact_path.name}: "
            f"expected {config.artifact_sha256}, got {actual_sha}."
        )

    model = joblib.load(config.artifact_path)
    if not hasattr(model, "predict_proba"):
        raise ValueError("Loaded experimental model does not implement predict_proba().")
    classes = [int(c) for c in getattr(model, "classes_", [])]
    if classes and classes != [0, 1]:
        raise ValueError(f"Unsupported class ordering {classes!r}; expected [0, 1].")
    return model
