"""Focused tests for Phase 6J-4 isolated hybrid scoring experiments."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ml.evaluation.run_phase6j4_hybrid_ablation import (
    PHASE6J4_ARTIFACTS_DIR,
    RAW_RESULTS_PATH,
    REPORT_JSON_PATH,
    REPORT_MD_PATH,
    STRATEGIES,
    _assert_phase6j4_path,
)
from ml.training.train import ARTIFACTS_DIR


def test_phase6j4_path_guard_blocks_production_and_prior_artifacts() -> None:
    for forbidden in (
        ARTIFACTS_DIR / "serving_aligned_pipeline.joblib",
        ARTIFACTS_DIR / "job_scam_pipeline.joblib",
        ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_raw_lr_v1.0.0.joblib",
        ARTIFACTS_DIR / "phase6j3" / "neg40k_sigmoid_lr_v1.0.0.joblib",
    ):
        with pytest.raises(RuntimeError, match="Refusing to write outside phase6j4"):
            _assert_phase6j4_path(forbidden)

    _assert_phase6j4_path(RAW_RESULTS_PATH)


def test_h1_strong_evidence_floor_catches_active_fee_with_clean_domain() -> None:
    rules_stub = {
        "risk_score": 13,
        "classification": "Potentially Genuine",
        "flagged_keywords": [{"phrase": "activation fee", "category": "Payment Demand"}],
        "feature_breakdown": [
            {"factor": "Rule-Based Scam Keywords", "score": 20},
            {"factor": "URL & Domain Metadata", "score": 8},
            {"factor": "Email Credibility", "score": 6},
            {"factor": "Salary Anomaly Rules", "score": 10},
            {"factor": "Contact Channel Risk", "score": 10},
        ],
    }
    s_h0, c_h0 = STRATEGIES["H0_current_v1_baseline"](rules_stub, 0.07)
    s_h1, c_h1 = STRATEGIES["H1_strong_evidence_floor"](rules_stub, 0.07)
    assert s_h0 < 40 and c_h0 == "Potentially Genuine"
    assert s_h1 >= 40 and c_h1 == "Suspicious"


def test_h3_suppresses_uncorroborated_ml_only_admin_fp() -> None:
    rules_clean = {
        "risk_score": 5,
        "classification": "Potentially Genuine",
        "flagged_keywords": [],
        "feature_breakdown": [
            {"factor": "Rule-Based Scam Keywords", "score": 0},
            {"factor": "URL & Domain Metadata", "score": 8},
            {"factor": "Email Credibility", "score": 6},
            {"factor": "Salary Anomaly Rules", "score": 10},
            {"factor": "Contact Channel Risk", "score": 10},
        ],
    }
    s_h0, c_h0 = STRATEGIES["H0_current_v1_baseline"](rules_clean, 0.72)
    s_h3, c_h3 = STRATEGIES["H3_weak_vs_strong_ml_guard"](rules_clean, 0.72)
    assert s_h0 >= 40 and c_h0 == "Suspicious"
    assert s_h3 < 40 and c_h3 == "Potentially Genuine"


def test_phase6j4_reports_and_artifacts_valid_if_generated() -> None:
    if not REPORT_JSON_PATH.is_file():
        pytest.skip("Phase 6J-4 report not yet generated.")
    data = json.loads(REPORT_JSON_PATH.read_text(encoding="utf-8"))
    assert data["milestone"] == "Phase 6J-4"
    assert data["production_unchanged"] is True
    assert data["candidate_decision"]["activated_in_production"] is False
    assert data["phase6b_synthetic"]["H0_current_v1_baseline"]["is_synthetic_diagnostic"] is True
    assert data["phase6f_modern_synthetic"]["H0_current_v1_baseline"]["is_synthetic_diagnostic"] is True
    assert REPORT_MD_PATH.is_file()
    assert Path(PHASE6J4_ARTIFACTS_DIR / "phase6j4_results_raw.json").is_file()
