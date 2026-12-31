"""Focused tests for Phase 6J-6 shadow evaluation infrastructure."""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
from typing import Any

import joblib
import pytest

from ml.evaluation.shadow_explanations import (
    EXPLANATION_DISCLAIMER,
    extract_shadow_term_explanations,
)
from ml.evaluation.shadow_model_config import (
    DEFAULT_SHADOW_ROOT,
    load_shadow_model_config,
    load_validated_shadow_model,
)
from ml.evaluation.shadow_runner import (
    DEFAULT_OUTPUT_PATH,
    V1_MODEL_PATH,
    V2_RAW_META_PATH,
    V2_SIG_META_PATH,
    _assert_phase6j6_path,
    run_shadow_comparison,
)
from ml.training.train import ARTIFACTS_DIR


def _write_temp_meta(tmp_path: Path, payload: dict[str, Any]) -> Path:
    p = tmp_path / "meta.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


def _base_valid_meta(tmp_path: Path) -> tuple[dict[str, Any], Path]:
    fake_art = tmp_path / "dummy.joblib"
    fake_art.write_bytes(b"dummy-bytes")
    import hashlib

    sha = hashlib.sha256(b"dummy-bytes").hexdigest().upper()
    meta: dict[str, Any] = {
        "model_version": "test-shadow-0.1",
        "artifact": "dummy.joblib",
        "artifact_sha256": sha,
        "shadow_only": True,
        "dataset_version": "test-ds-1",
        "feature_columns": ["title", "salary_range", "description"],
        "calibration_config": {"method": "none"},
        "validation_operating_points": {
            "threshold_config": {
                "score_scale": "raw",
                "advisory_threshold": 0.45,
                "floor_threshold": 0.65,
                "selection_source": "validation_split",
                "selection_split_id": "synthetic_validation_split",
            }
        },
    }
    return meta, fake_art


def test_real_v2_raw_and_sigmoid_metadata_validate_and_load() -> None:
    raw_cfg = load_shadow_model_config(V2_RAW_META_PATH, allowed_artifact_root=DEFAULT_SHADOW_ROOT)
    sig_cfg = load_shadow_model_config(V2_SIG_META_PATH, allowed_artifact_root=DEFAULT_SHADOW_ROOT)
    assert raw_cfg.shadow_only is True and raw_cfg.calibration_method == "none"
    assert sig_cfg.shadow_only is True and sig_cfg.calibration_method == "sigmoid"

    raw_model = load_validated_shadow_model(raw_cfg)
    sig_model = load_validated_shadow_model(sig_cfg)
    assert hasattr(raw_model, "predict_proba")
    assert hasattr(sig_model, "predict_proba")


def test_invalid_missing_malformed_and_activation_metadata_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not found"):
        load_shadow_model_config(tmp_path / "missing.json", allowed_artifact_root=tmp_path)

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not-json", encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed JSON"):
        load_shadow_model_config(bad_json, allowed_artifact_root=tmp_path)

    meta, _ = _base_valid_meta(tmp_path)

    # Attempt to activate in production (shadow_only=False)
    m_prod = copy.deepcopy(meta)
    m_prod["shadow_only"] = False
    with pytest.raises(ValueError, match="shadow_only=true"):
        load_shadow_model_config(_write_temp_meta(tmp_path, m_prod), allowed_artifact_root=tmp_path)

    # Forbidden activation flag
    m_flag = copy.deepcopy(meta)
    m_flag["activate_in_production"] = True
    with pytest.raises(ValueError, match="activate_in_production"):
        load_shadow_model_config(_write_temp_meta(tmp_path, m_flag), allowed_artifact_root=tmp_path)

    # Checksum mismatch
    m_sha = copy.deepcopy(meta)
    m_sha["artifact_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_shadow_model_config(_write_temp_meta(tmp_path, m_sha), allowed_artifact_root=tmp_path)

    # Unsupported model_type
    m_type = copy.deepcopy(meta)
    m_type["model_type"] = "neural_net_unsupported"
    with pytest.raises(ValueError, match="Unsupported experimental model_type"):
        load_shadow_model_config(_write_temp_meta(tmp_path, m_type), allowed_artifact_root=tmp_path)

    # Unsupported feature_columns
    m_feat = copy.deepcopy(meta)
    m_feat["feature_columns"] = ["title", "company_name"]
    with pytest.raises(ValueError, match="Unsupported feature_columns"):
        load_shadow_model_config(_write_temp_meta(tmp_path, m_feat), allowed_artifact_root=tmp_path)

    # Test-derived threshold rejected
    m_test = copy.deepcopy(meta)
    m_test["validation_operating_points"]["threshold_config"]["selection_source"] = "test_split"
    with pytest.raises(ValueError, match="Test-derived threshold rejected"):
        load_shadow_model_config(_write_temp_meta(tmp_path, m_test), allowed_artifact_root=tmp_path)

    # Path traversal rejected
    m_trav = copy.deepcopy(meta)
    m_trav["artifact"] = "../serving_aligned_pipeline.joblib"
    with pytest.raises(ValueError, match="escapes allowed root"):
        load_shadow_model_config(_write_temp_meta(tmp_path, m_trav), allowed_artifact_root=tmp_path)


def test_top_term_extraction_raw_calibrated_and_unsupported() -> None:
    raw_cfg = load_shadow_model_config(V2_RAW_META_PATH)
    sig_cfg = load_shadow_model_config(V2_SIG_META_PATH)
    raw_model = load_validated_shadow_model(raw_cfg)
    sig_model = load_validated_shadow_model(sig_cfg)

    sample = "Work from home earn easy money fast no experience required telegram deposit"
    e_raw = extract_shadow_term_explanations(raw_model, sample, max_terms=4)
    e_sig = extract_shadow_term_explanations(sig_model, sample, max_terms=4)

    assert e_raw.supported is True and e_raw.wrapper == "pipeline" and e_raw.estimators_used == 1
    assert e_sig.supported is True and e_sig.wrapper == "calibrated_classifier_cv" and e_sig.estimators_used == 4
    assert len(e_raw.terms) > 0 and len(e_sig.terms) > 0
    assert e_raw.terms == tuple(sorted(e_raw.terms, key=lambda t: (-t.contribution, t.term)))
    assert e_sig.terms == tuple(sorted(e_sig.terms, key=lambda t: (-t.contribution, t.term)))
    assert e_sig.disclaimer == EXPLANATION_DISCLAIMER

    # Unsupported estimator safely handled
    class DummyEstimator:
        classes_ = [0, 1]

    e_bad = extract_shadow_term_explanations(DummyEstimator(), sample, max_terms=3)
    assert e_bad.supported is False and e_bad.terms == ()


def test_shadow_runner_isolates_v1_from_v2_failures_and_has_no_db_or_api_imports() -> None:
    # Static check: shadow_runner.py must not import Flask, PyMongo, DB extensions, or routes
    src = Path(__file__).resolve().parent.parent / "ml" / "evaluation" / "shadow_runner.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    for forbidden in ("flask", "pymongo", "app.extensions", "app.routes"):
        assert not any(m == forbidden or m.startswith(f"{forbidden}.") for m in imported)

    # Path guard
    with pytest.raises(RuntimeError, match="Refusing to write outside phase6j6"):
        _assert_phase6j6_path(ARTIFACTS_DIR / "serving_aligned_pipeline.joblib")

    # Failure isolation: V2 crash must NOT alter V1 result
    v1_model = joblib.load(V1_MODEL_PATH)
    raw_cfg = load_shadow_model_config(V2_RAW_META_PATH)
    raw_model = load_validated_shadow_model(raw_cfg)
    cases = [
        {
            "id": "SYN-ISO-1",
            "expected_label": 1,
            "input": {
                "source_type": "text",
                "job_title": "Remote Assistant",
                "company_name": "Example Org",
                "website": "https://example.org",
                "contact_email": "hr@gmail.com",
                "salary_range": "$500/day",
                "application_link": "",
                "job_description": "Work from home earn fast cash pay registration fee on telegram immediately.",
                "job_url": "",
            },
        }
    ]
    res_ok = run_shadow_comparison(
        cases, suite_name="iso_test", v1_model=v1_model, v1_version="emscad-tfidf-v1.0", v2_config=raw_cfg, v2_model=raw_model
    )
    res_fail = run_shadow_comparison(
        cases, suite_name="iso_test", v1_model=v1_model, v1_version="emscad-tfidf-v1.0", v2_config=raw_cfg, v2_model=raw_model, simulate_v2_error=True
    )
    assert res_fail["experimental"] is True
    assert res_fail["affects_production"] is False
    assert res_fail["writes_to_database"] is False
    assert res_fail["summary"]["v2_isolated_errors"] == 1
    assert res_fail["case_comparisons"][0]["v2_experimental_shadow"]["status"] == "failed_isolated"
    assert res_fail["case_comparisons"][0]["v1_production_reference"] == res_ok["case_comparisons"][0]["v1_production_reference"]


def test_default_shadow_eval_artifact_exists_if_generated() -> None:
    if not DEFAULT_OUTPUT_PATH.is_file():
        pytest.skip("Shadow evaluation output not yet generated.")
    data = json.loads(DEFAULT_OUTPUT_PATH.read_text(encoding="utf-8"))
    assert data["experimental"] is True
    assert data["affects_production"] is False
    assert data["writes_to_database"] is False
    assert set(data["runs"].keys()) == {
        "phase6b_vs_v2_raw",
        "phase6b_vs_v2_sigmoid",
        "phase6f_vs_v2_raw",
        "phase6f_vs_v2_sigmoid",
    }
