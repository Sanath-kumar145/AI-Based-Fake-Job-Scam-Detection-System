"""Focused offline tests for Phase 6H-3 V2 shadow integration compatibility."""

import copy
import json

import joblib
import pytest

from app.services.ml_service import _extract_top_contributing_terms
from ml.evaluation.shadow_integration_prototype import (
    extract_top_contributing_terms_compat,
    inspect_model_structure,
    score_with_metadata,
    validate_v2_metadata_contract,
)
from ml.training.train import ARTIFACTS_DIR
from ml.training.train_v2_shadow import (
    RAW_ARTIFACT_PATH,
    RAW_META_PATH,
    SIG_ARTIFACT_PATH,
    SIG_META_PATH,
)

SCAM_SAMPLE = (
    "urgent hiring work from home easy money no experience required pay registration fee"
)


def _require_artifacts() -> None:
    if not (RAW_ARTIFACT_PATH.is_file() and SIG_ARTIFACT_PATH.is_file()):
        pytest.skip("Shadow V2 artifacts not generated locally.")


def test_model_structure_and_class_ordering() -> None:
    _require_artifacts()
    for path, expected_wrapper, expected_n in (
        (ARTIFACTS_DIR / "serving_aligned_pipeline.joblib", "pipeline", 1),
        (RAW_ARTIFACT_PATH, "pipeline", 1),
        (SIG_ARTIFACT_PATH, "calibrated_classifier_cv", 4),
    ):
        model = joblib.load(path)
        info = inspect_model_structure(model)
        assert info["binary_0_1_ordered"] is True
        assert info["wrapper"] == expected_wrapper
        assert info["n_inner_estimators"] == expected_n
        if expected_wrapper == "calibrated_classifier_cv":
            for inner in info["inner_estimators"]:
                assert inner["classes"] == [0, 1]
                assert inner["vocab_size"] == 30_000
                assert inner["sigmoid_a"] < 0


def test_top_term_extraction_fixes_calibrated_classifier_cv() -> None:
    _require_artifacts()
    v1 = joblib.load(ARTIFACTS_DIR / "serving_aligned_pipeline.joblib")
    v2_raw = joblib.load(RAW_ARTIFACT_PATH)
    v2_sig = joblib.load(SIG_ARTIFACT_PATH)

    # Confirm V1 helper returns identical results on Pipeline, but [] on CalibratedClassifierCV.
    assert extract_top_contributing_terms_compat(v1, SCAM_SAMPLE) == _extract_top_contributing_terms(
        v1, SCAM_SAMPLE
    )
    assert extract_top_contributing_terms_compat(v2_raw, SCAM_SAMPLE) == _extract_top_contributing_terms(
        v2_raw, SCAM_SAMPLE
    )
    assert _extract_top_contributing_terms(v2_sig, SCAM_SAMPLE) == []

    # Prototype extracts meaningful fraud-indicative terms across all 4 inner estimators.
    sig_terms = extract_top_contributing_terms_compat(v2_sig, SCAM_SAMPLE, max_terms=3)
    assert len(sig_terms) == 3
    assert set(sig_terms).issubset(
        {"money", "work home", "experience required", "pay", "easy money", "urgent"}
    )


def test_metadata_contract_validation_and_v1_isolation() -> None:
    _require_artifacts()
    for art_path, meta_path in (
        (RAW_ARTIFACT_PATH, RAW_META_PATH),
        (SIG_ARTIFACT_PATH, SIG_META_PATH),
    ):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        cfg = validate_v2_metadata_contract(meta, artifact_path=art_path)
        assert cfg.selection_source == "validation_split"

        # Shadow metadata MUST be rejected from silently overriding production V1.
        with pytest.raises(ValueError, match="cannot override production V1"):
            validate_v2_metadata_contract(meta, allow_shadow_for_production=True)

        # Reject tampered SHA-256
        bad_sha = copy.deepcopy(meta)
        bad_sha["artifact_sha256"] = "0" * 64
        with pytest.raises(ValueError, match="SHA-256 mismatch"):
            validate_v2_metadata_contract(bad_sha, artifact_path=art_path)

        # Reject test-set provenance
        bad_src = copy.deepcopy(meta)
        bad_src["validation_operating_points"]["threshold_config"]["selection_source"] = "test"
        with pytest.raises(ValueError, match="forbidden"):
            validate_v2_metadata_contract(bad_src)

        # Reject scale/calibration mismatch
        bad_scale = copy.deepcopy(meta)
        bad_scale["validation_operating_points"]["threshold_config"]["score_scale"] = (
            "calibrated" if cfg.score_scale == "raw" else "raw"
        )
        with pytest.raises(ValueError, match="does not match calibration method"):
            validate_v2_metadata_contract(bad_scale)

        # Reject unsupported feature columns
        bad_feat = copy.deepcopy(meta)
        bad_feat["feature_columns"] = ["title", "company_name", "description"]
        with pytest.raises(ValueError, match="Unsupported feature_columns"):
            validate_v2_metadata_contract(bad_feat)

        # Reject missing key
        bad_missing = copy.deepcopy(meta)
        del bad_missing["calibration_config"]
        with pytest.raises(ValueError, match="missing required keys"):
            validate_v2_metadata_contract(bad_missing)


def test_score_with_metadata_reproducible_and_aligned() -> None:
    _require_artifacts()
    raw_model = joblib.load(RAW_ARTIFACT_PATH)
    raw_meta = json.loads(RAW_META_PATH.read_text(encoding="utf-8"))
    sig_model = joblib.load(SIG_ARTIFACT_PATH)
    sig_meta = json.loads(SIG_META_PATH.read_text(encoding="utf-8"))

    r1 = score_with_metadata(raw_model, raw_meta, SCAM_SAMPLE)
    r2 = score_with_metadata(raw_model, raw_meta, SCAM_SAMPLE)
    assert r1 == r2
    assert r1["score_scale"] == "raw"
    assert r1["advisory_triggered"] is True
    assert r1["floor_triggered"] is True

    s1 = score_with_metadata(sig_model, sig_meta, SCAM_SAMPLE)
    s2 = score_with_metadata(sig_model, sig_meta, SCAM_SAMPLE)
    assert s1 == s2
    assert s1["score_scale"] == "calibrated"
    assert s1["ml_score"] >= 69
    assert len(s1["top_terms"]) == 3
    assert s1["advisory_triggered"] is True
    assert s1["floor_triggered"] is True
