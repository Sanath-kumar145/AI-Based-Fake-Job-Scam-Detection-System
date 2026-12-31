"""Focused automated tests for Phase 6G unified evaluation harness."""

import json
from pathlib import Path
from typing import Any

import pytest

from ml.evaluation.evaluation_harness import (
    PHASE6B_CASES_PATH,
    PHASE6F_CASES_PATH,
    EvaluationAdapter,
    ThresholdConfig,
    combine_benchmark_reports,
    compute_binary_metrics,
    compute_multiclass_metrics,
    evaluate_benchmark_suite,
    map_probability_to_risk_score,
    select_thresholds_from_validation,
    validate_benchmark_suite,
)


def _sample_case(
    cid: str = "C-01",
    cat: str = "cat_a",
    exp_label: int = 0,
    exp_cls: str = "Potentially Genuine",
    desc: str = "Build backend Python APIs with automated tests.",
) -> dict[str, Any]:
    return {
        "id": cid,
        "category": cat,
        "expected_label": exp_label,
        "expected_classification": exp_cls,
        "review_status": "synthetic",
        "input": {
            "source_type": "text",
            "job_title": "Backend Engineer",
            "company_name": "Example Corp",
            "website": "https://example.example",
            "contact_email": "hr@example.example",
            "salary_range": "$90,000/year",
            "application_link": None,
            "job_url": None,
            "job_description": desc,
        },
    }


def _cfg(scale: str = "raw", adv: float = 0.50, floor: float = 0.69) -> ThresholdConfig:
    return ThresholdConfig(
        score_scale=scale,
        advisory_threshold=adv,
        floor_threshold=floor,
        selection_source="validation_cv",
        selection_split_id="unit_test_val",
    )


def test_threshold_provenance_rejects_test_source_and_bad_bounds() -> None:
    with pytest.raises(ValueError, match="forbidden"):
        ThresholdConfig("raw", 0.50, 0.69, "test", "final_test")
    with pytest.raises(ValueError, match="floor_threshold"):
        ThresholdConfig("calibrated", 0.40, 0.20, "validation_cv", "fold_1")
    with pytest.raises(ValueError, match="score_scale"):
        ThresholdConfig("unknown", 0.40, 0.60, "validation_cv", "fold_1")
    with pytest.raises(ValueError, match="selection_split_id"):
        ThresholdConfig("raw", 0.50, 0.69, "validation_cv", "  ")


def test_select_thresholds_from_validation_only() -> None:
    y_val = [0, 0, 0, 0, 1, 1, 1, 1]
    p_val = [0.05, 0.10, 0.15, 0.22, 0.18, 0.30, 0.45, 0.80]
    cfg = select_thresholds_from_validation(
        y_val,
        p_val,
        score_scale="calibrated",
        split_id="cv_fold_val",
        min_precision_for_floor=0.75,
        recall_target_for_advisory=0.75,
    )
    assert cfg.selection_source == "validation_cv"
    assert 0.0 < cfg.advisory_threshold <= cfg.floor_threshold < 1.0

    with pytest.raises(ValueError, match="never test"):
        select_thresholds_from_validation(
            y_val, p_val, score_scale="calibrated", split_id="t", selection_source="test"
        )


def test_probability_to_risk_score_raw_vs_calibrated_piecewise() -> None:
    raw = _cfg("raw", 0.50, 0.69)
    assert map_probability_to_risk_score(0.25, raw) == 25
    assert map_probability_to_risk_score(0.80, raw) == 80

    cal = _cfg("calibrated", 0.20, 0.40)
    assert map_probability_to_risk_score(0.0, cal) == 0
    assert map_probability_to_risk_score(0.20, cal) == 50
    assert map_probability_to_risk_score(0.40, cal) == 69
    assert map_probability_to_risk_score(1.0, cal) == 100
    # Strictly monotone across anchors
    vals = [map_probability_to_risk_score(p, cal) for p in (0.0, 0.10, 0.20, 0.30, 0.40, 0.70, 1.0)]
    assert vals == sorted(vals)

    with pytest.raises(ValueError, match="bounds"):
        map_probability_to_risk_score(1.2, cal)


def test_undefined_metrics_explicitly_none() -> None:
    # Single-class genuine sample: recall, fnr, pr_auc, roc_auc are undefined -> None.
    m = compute_binary_metrics([0, 0, 0], [0, 0, 0], [0.1, 0.2, 0.3])
    assert m["accuracy"] == 1.0
    assert m["specificity"] == 1.0
    assert m["fpr"] == 0.0
    assert m["precision"] is None
    assert m["recall"] is None
    assert m["f1"] is None
    assert m["fnr"] is None
    assert m["pr_auc"] is None
    assert m["roc_auc"] is None
    assert len(m["reliability_bins"]) == 10
    assert m["ece_10bin"] is not None


def test_multiclass_metrics_and_invalid_prediction_rejection() -> None:
    mc = compute_multiclass_metrics(
        ["Potentially Genuine", "Suspicious", "High Risk"],
        ["Potentially Genuine", "High Risk", "Suspicious"],
    )
    assert mc["exact_3class_matches"] == 1
    assert mc["tier_stats"]["Suspicious"]["over_escalated_to_high_risk"] == 1
    assert mc["tier_stats"]["High Risk"]["caught_as_suspicious_or_higher"] == 1

    with pytest.raises(ValueError, match="Invalid predicted"):
        compute_multiclass_metrics(["Potentially Genuine"], ["Unknown Tier"])


def test_validate_benchmark_suite_qc_errors() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        validate_benchmark_suite({"cases": [_sample_case("D-1"), _sample_case("D-1")]})

    bad_label = _sample_case("L-1", exp_label=1, exp_cls="Potentially Genuine")
    with pytest.raises(ValueError, match="mismatch"):
        validate_benchmark_suite({"cases": [bad_label]})

    missing_cls = _sample_case("M-1")
    del missing_cls["expected_classification"]
    with pytest.raises(ValueError, match="expected_classification"):
        validate_benchmark_suite({"cases": [missing_cls]})

    q_case = _sample_case("Q-1")
    with pytest.raises(ValueError, match="Quarantined"):
        validate_benchmark_suite(
            {"cases": [q_case], "uncertain_ambiguous_examples": [{"id": "Q-1"}]}
        )

    # Train/eval overlap check
    from ml.evaluation.evaluation_harness import _serving_hash_for_input

    c = _sample_case("O-1")
    h = _serving_hash_for_input(c["input"])
    with pytest.raises(ValueError, match="overlap"):
        validate_benchmark_suite({"cases": [c]}, known_train_hashes={h})


def test_adapters_rules_only_ml_only_and_invalid_prob() -> None:
    suite = {
        "benchmark_name": "mini",
        "categories": ["cat_a"],
        "cases": [
            _sample_case("G-1", "cat_a", 0, "Potentially Genuine"),
            _sample_case(
                "S-1",
                "cat_a",
                1,
                "Suspicious",
                desc="Pay a registration fee and contact our recruiter on Telegram.",
            ),
        ],
    }

    rules_adapter = EvaluationAdapter("rules", "rules-only", None, _cfg("raw"))
    r_out = evaluate_benchmark_suite(rules_adapter, suite, benchmark_kind="phase6b_synthetic")
    assert r_out["engine_counts"] == {"rules-only": 2}
    assert r_out["ml_only_probability_metrics"] is None

    ml_adapter = EvaluationAdapter(
        "cal_ml",
        "ml-only",
        "v2-test",
        _cfg("calibrated", adv=0.20, floor=0.35),
        predictor=lambda v: (0.42 if "registration fee" in v["job_description"] else 0.04, None, []),
    )
    m_out = evaluate_benchmark_suite(ml_adapter, suite, benchmark_kind="phase6b_synthetic")
    assert m_out["binary_metrics"]["confusion_matrix"]["tp"] == 1
    assert m_out["binary_metrics"]["confusion_matrix"]["tn"] == 1
    assert m_out["ml_only_probability_metrics"]["ece_10bin"] is not None

    bad_adapter = EvaluationAdapter(
        "bad_ml",
        "ml-only",
        "v2-bad",
        _cfg("raw"),
        predictor=lambda _v: (1.5, None, []),
    )
    with pytest.raises(ValueError, match="invalid probability"):
        evaluate_benchmark_suite(bad_adapter, suite, benchmark_kind="phase6b_synthetic")


def test_refuses_combining_distinct_benchmark_kinds() -> None:
    r1 = {"benchmark_kind": "phase6b_synthetic", "adapter": {"name": "v1"}}
    r2 = {"benchmark_kind": "phase6f_modern_synthetic", "adapter": {"name": "v1"}}
    with pytest.raises(ValueError, match="Cannot combine"):
        combine_benchmark_reports([r1, r2])


def test_real_phase6b_and_phase6f_suites_pass_qc_and_are_reproducible() -> None:
    p6b = json.loads(Path(PHASE6B_CASES_PATH).read_text(encoding="utf-8"))
    p6f = json.loads(Path(PHASE6F_CASES_PATH).read_text(encoding="utf-8"))
    adapter = EvaluationAdapter("rules_repro", "rules-only", None, _cfg("raw"))

    out_1 = evaluate_benchmark_suite(
        adapter, p6b, benchmark_kind="phase6b_synthetic"
    )
    out_2 = evaluate_benchmark_suite(
        adapter, p6b, benchmark_kind="phase6b_synthetic"
    )
    assert out_1 == out_2

    out_6f = evaluate_benchmark_suite(
        adapter,
        p6f,
        benchmark_kind="phase6f_modern_synthetic",
        required_categories=tuple(p6f["categories"]),
    )
    # 3 quarantined ambiguous examples must remain strictly excluded from scored 27.
    assert out_6f["qc"]["scored_count"] == 27
    assert out_6f["qc"]["quarantined_excluded_count"] == 3
    assert out_6f["is_synthetic_diagnostic"] is True
    assert len(out_6f["category_diagnostics"]) == 9
