"""Focused tests for Phase 6J-7 shadow performance, caching & reliability."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import pytest

from ml.evaluation.shadow_explanations import (
    _get_feature_names,
    clear_feature_name_cache,
    extract_shadow_term_explanations,
    get_feature_name_cache_stats,
)
from ml.evaluation.shadow_model_config import (
    load_shadow_model_config,
    load_validated_shadow_model,
)
from ml.evaluation.shadow_performance import (
    PHASE6J7_ARTIFACTS_DIR,
    RAW_OUTPUT_PATH,
    REPORT_JSON_PATH,
    REPORT_MD_PATH,
    _assert_phase6j7_path,
)
from ml.evaluation.shadow_runner import (
    V1_MODEL_PATH,
    V2_RAW_META_PATH,
    V2_SIG_META_PATH,
    run_shadow_comparison,
)
from ml.training.train import ARTIFACTS_DIR


def test_feature_name_cache_immutable_isolated_and_consistent() -> None:
    raw_cfg = load_shadow_model_config(V2_RAW_META_PATH)
    sig_cfg = load_shadow_model_config(V2_SIG_META_PATH)
    raw_model = load_validated_shadow_model(raw_cfg)
    sig_model = load_validated_shadow_model(sig_cfg)

    clear_feature_name_cache()
    sample = "Work from home earn fast cash deposit required telegram immediate hiring"

    e_uncached = extract_shadow_term_explanations(sig_model, sample, max_terms=5, use_cache=False)
    assert get_feature_name_cache_stats()["entries"] == 0

    e_cached_1 = extract_shadow_term_explanations(sig_model, sample, max_terms=5, use_cache=True)
    stats_1 = get_feature_name_cache_stats()
    assert stats_1["misses"] == 4 and stats_1["hits"] == 0 and stats_1["entries"] == 4

    e_cached_2 = extract_shadow_term_explanations(sig_model, sample, max_terms=5, use_cache=True)
    stats_2 = get_feature_name_cache_stats()
    assert stats_2["hits"] == 4 and stats_2["misses"] == 4

    assert e_uncached == e_cached_1 == e_cached_2

    # Separate model instance must get its own cache entry (no cross-model sharing)
    _ = extract_shadow_term_explanations(raw_model, sample, max_terms=5, use_cache=True)
    stats_3 = get_feature_name_cache_stats()
    assert stats_3["entries"] == 5 and stats_3["misses"] == 5

    # Cached array must be strictly read-only (immutable)
    tfidf = raw_model.named_steps["tfidf"]
    arr = _get_feature_names(tfidf, use_cache=True)
    assert arr.flags.writeable is False
    with pytest.raises(ValueError, match="read-only"):
        arr[0] = "tampered"


def test_explanation_and_prediction_failures_are_isolated() -> None:
    v1_model = joblib.load(V1_MODEL_PATH)
    raw_cfg = load_shadow_model_config(V2_RAW_META_PATH)
    raw_model = load_validated_shadow_model(raw_cfg)
    cases = [
        {
            "id": "SYN-7-1",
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
        cases, suite_name="iso", v1_model=v1_model, v1_version="emscad-tfidf-v1.0", v2_config=raw_cfg, v2_model=raw_model
    )
    res_expl_err = run_shadow_comparison(
        cases,
        suite_name="iso",
        v1_model=v1_model,
        v1_version="emscad-tfidf-v1.0",
        v2_config=raw_cfg,
        v2_model=raw_model,
        simulate_v2_explanation_error=True,
    )
    res_pred_err = run_shadow_comparison(
        cases,
        suite_name="iso",
        v1_model=v1_model,
        v1_version="emscad-tfidf-v1.0",
        v2_config=raw_cfg,
        v2_model=raw_model,
        simulate_v2_error=True,
    )

    # Explanation failure keeps valid V2 prediction intact AND preserves V1
    c_expl = res_expl_err["case_comparisons"][0]
    assert c_expl["v1_production_reference"] == res_ok["case_comparisons"][0]["v1_production_reference"]
    assert c_expl["v2_experimental_shadow"]["status"] == "ok"
    assert c_expl["v2_experimental_shadow"]["risk_score"] == res_ok["case_comparisons"][0]["v2_experimental_shadow"]["risk_score"]
    assert c_expl["v2_experimental_shadow"]["explanation_error"] is not None
    assert res_expl_err["summary"]["v2_explanation_errors"] == 1

    # Prediction failure isolates V2 AND preserves V1
    c_pred = res_pred_err["case_comparisons"][0]
    assert c_pred["v1_production_reference"] == res_ok["case_comparisons"][0]["v1_production_reference"]
    assert c_pred["v2_experimental_shadow"]["status"] == "failed_isolated"
    assert res_pred_err["summary"]["v2_isolated_errors"] == 1

    # Separate latency metrics populated
    s = res_ok["summary"]
    for key in ("v1_prediction_latency_ms", "v2_prediction_latency_ms", "v2_explanation_latency_ms", "total_shadow_eval_latency_ms"):
        assert "p50_ms" in s[key] and "p95_ms" in s[key] and "max_ms" in s[key]


def test_phase6j7_path_guard_and_reports_valid_if_generated() -> None:
    for forbidden in (
        ARTIFACTS_DIR / "serving_aligned_pipeline.joblib",
        ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_sigmoid_lr_v1.0.0.joblib",
        ARTIFACTS_DIR / "phase6j6" / "shadow_eval_phase6j6.json",
    ):
        with pytest.raises(RuntimeError, match="Refusing to write outside phase6j7"):
            _assert_phase6j7_path(forbidden)
    _assert_phase6j7_path(RAW_OUTPUT_PATH)

    if not REPORT_JSON_PATH.is_file():
        pytest.skip("Phase 6J-7 report not yet generated.")
    data = json.loads(REPORT_JSON_PATH.read_text(encoding="utf-8"))
    assert data["milestone"] == "Phase 6J-7"
    assert data["production_unchanged"] is True
    assert data["v2_activated"] is False
    assert data["reproducibility"]["phase6b_vs_v2_sigmoid"]["all_identical"] is True
    assert data["reproducibility"]["phase6f_vs_v2_sigmoid"]["all_identical"] is True
    assert REPORT_MD_PATH.is_file()
    assert Path(PHASE6J7_ARTIFACTS_DIR / "shadow_performance_phase6j7.json").is_file()
