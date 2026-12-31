"""Focused unit and integrity tests for Phase 6J-3 calibration & threshold evaluation."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from ml.evaluation.run_phase6j3_calibration import (
    NEG_RAW_ARTIFACT_PATH,
    NEG_SIG_ARTIFACT_PATH,
    PHASE6J3_ARTIFACTS_DIR,
    REPORT_JSON_PATH,
    REPORT_MD_PATH,
    _assert_phase6j3_path,
    select_validation_thresholds,
)
from ml.training.train import ARTIFACTS_DIR


def test_phase6j3_path_guard_blocks_v1_and_v2_shadow_paths() -> None:
    for forbidden in (
        ARTIFACTS_DIR / "serving_aligned_pipeline.joblib",
        ARTIFACTS_DIR / "job_scam_pipeline.joblib",
        ARTIFACTS_DIR / "metadata.json",
        ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_raw_lr_v1.0.0.joblib",
        ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_sigmoid_lr_v1.0.0.joblib",
        ARTIFACTS_DIR / "phase6j2" / "ablation_results_raw.json",
    ):
        with pytest.raises(RuntimeError, match="Refusing to write outside phase6j3"):
            _assert_phase6j3_path(forbidden)

    _assert_phase6j3_path(NEG_RAW_ARTIFACT_PATH)
    _assert_phase6j3_path(NEG_SIG_ARTIFACT_PATH)


def test_select_validation_thresholds_returns_three_distinct_objectives() -> None:
    y = np.array([0] * 18 + [1] * 6)
    proba = np.array(
        [0.05, 0.08, 0.10, 0.12, 0.14, 0.16, 0.18, 0.20, 0.22, 0.24,
         0.26, 0.28, 0.30, 0.35, 0.42, 0.48, 0.55, 0.62,
         0.38, 0.46, 0.58, 0.66, 0.78, 0.90]
    )
    res = select_validation_thresholds(y, proba)
    assert set(res.keys()) == {"balanced_f1", "higher_recall_prec_ge_060", "higher_precision_ge_085"}
    assert res["higher_recall_prec_ge_060"]["recall"] >= res["higher_precision_ge_085"]["recall"]
    assert res["higher_precision_ge_085"]["precision"] >= res["higher_recall_prec_ge_060"]["precision"]


def test_phase6j3_reports_and_artifacts_valid_if_generated() -> None:
    if not REPORT_JSON_PATH.is_file():
        pytest.skip("Phase 6J-3 report not yet generated.")
    data = json.loads(REPORT_JSON_PATH.read_text(encoding="utf-8"))
    assert data["milestone"] == "Phase 6J-3"
    assert data["candidate_activated"] is False
    assert data["production_unchanged"] is True
    assert data["reproducibility_check"]["exact_match"] is True
    assert data["candidate_decision"]["candidate_activated_in_production"] is False
    assert REPORT_MD_PATH.is_file()
    assert Path(PHASE6J3_ARTIFACTS_DIR / "phase6j3_results_raw.json").is_file()
    assert NEG_RAW_ARTIFACT_PATH.is_file()
    assert NEG_SIG_ARTIFACT_PATH.is_file()
