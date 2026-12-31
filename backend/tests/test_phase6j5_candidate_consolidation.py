"""Focused unit and integrity tests for Phase 6J-5 candidate consolidation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ml.evaluation.run_phase6j5_candidate_consolidation import (
    PHASE6J5_ARTIFACTS_DIR,
    RAW_CONSOLIDATION_PATH,
    REPORT_JSON_PATH,
    REPORT_MD_PATH,
    _assert_phase6j5_path,
)
from ml.training.train import ARTIFACTS_DIR


def test_phase6j5_path_guard_blocks_existing_artifacts() -> None:
    for forbidden in (
        ARTIFACTS_DIR / "serving_aligned_pipeline.joblib",
        ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_sigmoid_lr_v1.0.0.joblib",
        ARTIFACTS_DIR / "phase6j3" / "neg40k_sigmoid_lr_v1.0.0.joblib",
        ARTIFACTS_DIR / "phase6j4" / "phase6j4_results_raw.json",
    ):
        with pytest.raises(RuntimeError, match="Refusing to write outside phase6j5"):
            _assert_phase6j5_path(forbidden)
    _assert_phase6j5_path(RAW_CONSOLIDATION_PATH)


def test_phase6j5_reports_valid_and_boundaries_preserved() -> None:
    if not REPORT_JSON_PATH.is_file():
        pytest.skip("Phase 6J-5 report not yet generated.")
    data = json.loads(REPORT_JSON_PATH.read_text(encoding="utf-8"))
    assert data["milestone"] == "Phase 6J-5"
    assert data["models_retrained"] is False
    assert data["candidate_activated"] is False
    assert data["production_unchanged"] is True
    assert data["development_direction"]["decision"] in {
        "RETAIN_V1_AND_CONTINUE_EXPERIMENTS",
        "ADVANCE_CANDIDATE_TO_SHADOW_DESIGN",
        "INSUFFICIENT_EVIDENCE",
    }
    assert any(not b["comparable"] for b in data["comparison_boundaries"])
    assert set(data["promotion_gates"].keys()) == {
        "research_readiness",
        "shadow_readiness",
        "production_readiness",
    }
    assert REPORT_MD_PATH.is_file()
    assert Path(PHASE6J5_ARTIFACTS_DIR / "phase6j5_consolidated_raw.json").is_file()
