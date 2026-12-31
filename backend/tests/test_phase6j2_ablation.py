"""Focused unit and integrity tests for Phase 6J-2 ablation infrastructure."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from ml.evaluation.run_phase6j2_ablation import (
    ENGLISH_STOP_WORDS_NO_NEG,
    EXPERIMENT_MATRIX,
    NEGATION_TOKENS_TO_KEEP,
    PHASE6J2_ARTIFACTS_DIR,
    REPORT_JSON_PATH,
    REPORT_MD_PATH,
    _assert_isolated_artifact_path,
    _check_retained_negation_phrases,
    _select_candidate,
    build_estimator,
    normalize_negation_text,
)
from ml.training.prepare_v2_dataset import CANDIDATE_CSV_PATH
from ml.training.train import ARTIFACTS_DIR


def test_isolated_artifact_guard_blocks_production_and_v2_shadow_paths() -> None:
    for forbidden in (
        ARTIFACTS_DIR / "serving_aligned_pipeline.joblib",
        ARTIFACTS_DIR / "job_scam_pipeline.joblib",
        ARTIFACTS_DIR / "metadata.json",
        ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_raw_lr_v1.0.0.joblib",
    ):
        with pytest.raises(RuntimeError, match="Refusing to write artifact outside"):
            _assert_isolated_artifact_path(forbidden)

    _assert_isolated_artifact_path(PHASE6J2_ARTIFACTS_DIR / "check.json")


def test_negation_preprocessing_retains_negation_bigrams_unlike_existing() -> None:
    sample_texts = [
        "We don't charge a registration fee. No fee and never pay for interviews.",
        "Experience is not required and no deposit is asked. Without fee onboarding.",
        "Software engineer role building backend services with full benefits.",
        "Customer support specialist answering billing emails and phone tickets.",
    ]
    labels = [0, 0, 0, 1]
    expanded = [normalize_negation_text(t) for t in sample_texts]
    assert "do not charge" in expanded[0]

    for tok in ("no", "not", "never", "without", "cannot"):
        assert tok in NEGATION_TOKENS_TO_KEEP
        assert tok not in ENGLISH_STOP_WORDS_NO_NEG

    spec_existing = EXPERIMENT_MATRIX[0]
    spec_neg = next(s for s in EXPERIMENT_MATRIX if s.exp_id == "exp03_negation_w12_m2_c2_bal")

    est_existing = build_estimator(spec_existing)
    est_existing.set_params(features__min_df=1)
    est_existing.fit(sample_texts, labels)

    est_neg = build_estimator(spec_neg)
    est_neg.set_params(features__min_df=1)
    est_neg.fit(expanded, labels)

    kept_existing = _check_retained_negation_phrases(est_existing, spec_existing)
    kept_neg = _check_retained_negation_phrases(est_neg, spec_neg)
    assert kept_existing == []
    assert "no fee" in kept_neg
    assert "never pay" in kept_neg
    assert "not required" in kept_neg


def test_experiment_matrix_is_unique_and_covers_required_factors() -> None:
    ids = [s.exp_id for s in EXPERIMENT_MATRIX]
    assert len(ids) == len(set(ids))
    assert {s.ngram_range for s in EXPERIMENT_MATRIX} == {(1, 1), (1, 2)}
    assert {s.min_df for s in EXPERIMENT_MATRIX} == {1, 2, 3}
    assert {s.C for s in EXPERIMENT_MATRIX} == {0.5, 1.0, 2.0}
    assert {s.class_weight for s in EXPERIMENT_MATRIX} == {"balanced", None}
    assert {s.feature_mode for s in EXPERIMENT_MATRIX} == {"word_only", "word_plus_char"}
    assert {s.calibrated for s in EXPERIMENT_MATRIX} == {True, False}


def test_select_candidate_retains_baseline_when_gain_is_marginal() -> None:
    def _mk(exp_id: str, cal: bool, pr_auc: float, f1: float, ece: float) -> dict:
        return {
            "spec": {"exp_id": exp_id, "calibrated": cal},
            "status": "ok",
            "cv_train_val": {"pr_auc_mean": pr_auc, "f1_mean": f1, "ece_10bin_mean": ece},
        }

    marginal = [
        _mk("exp01_baseline_existing_w12_m2_c2_bal", False, 0.660, 0.620, 0.083),
        _mk("exp02_baseline_existing_sigmoid", True, 0.654, 0.580, 0.009),
        _mk("cand_raw", False, 0.662, 0.622, 0.082),
    ]
    sel = _select_candidate(marginal)
    assert sel["selected_candidate_id"] == "RETAIN_EXISTING_V2_BASELINES"

    strong = [
        _mk("exp01_baseline_existing_w12_m2_c2_bal", False, 0.660, 0.620, 0.083),
        _mk("exp02_baseline_existing_sigmoid", True, 0.654, 0.580, 0.009),
        _mk("cand_raw_strong", False, 0.675, 0.630, 0.080),
    ]
    sel2 = _select_candidate(strong)
    assert sel2["selected_candidate_id"] == "cand_raw_strong"
    assert sel2["best_raw_beats_baseline"] is True


def test_candidate_dataset_train_val_groups_disjoint_from_test() -> None:
    df = pd.read_csv(CANDIDATE_CSV_PATH)
    tv_groups = set(df.loc[df["split"].isin(["train", "validation"]), "dual_gate_group_id"])
    te_groups = set(df.loc[df["split"] == "test", "dual_gate_group_id"])
    assert tv_groups.isdisjoint(te_groups)


def test_phase6j2_reports_valid_if_generated() -> None:
    if not REPORT_JSON_PATH.is_file():
        pytest.skip("Phase 6J-2 report not yet generated.")
    data = json.loads(REPORT_JSON_PATH.read_text(encoding="utf-8"))
    assert data["milestone"] == "Phase 6J-2"
    assert data["candidate_activated"] is False
    assert data["production_unchanged"] is True
    assert data["experiments_total"] == len(EXPERIMENT_MATRIX)
    assert REPORT_MD_PATH.is_file()
    assert Path(PHASE6J2_ARTIFACTS_DIR / "ablation_results_raw.json").is_file()
