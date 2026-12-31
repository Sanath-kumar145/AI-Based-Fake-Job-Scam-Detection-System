"""Focused verification tests for Phase 6H-2 shadow V2 artifacts & guards."""

import json
from pathlib import Path

import joblib
import numpy as np
import pytest

from ml.training.prepare_v2_dataset import compute_sha256
from ml.training.train import ARTIFACTS_DIR
from ml.training.train_v2_shadow import (
    RAW_ARTIFACT_PATH,
    RAW_META_PATH,
    SIG_ARTIFACT_PATH,
    SIG_META_PATH,
    _assert_not_production_artifact,
    build_verified_inner_splits,
)


def _require_shadow_artifacts() -> None:
    if not (RAW_ARTIFACT_PATH.is_file() and SIG_ARTIFACT_PATH.is_file()):
        pytest.skip("Shadow V2 artifacts not generated locally.")


def test_production_artifact_overwrite_guard_blocks_v1_paths() -> None:
    for name in ("serving_aligned_pipeline.joblib", "job_scam_pipeline.joblib", "metadata.json"):
        with pytest.raises(RuntimeError, match="Refusing to write"):
            _assert_not_production_artifact(ARTIFACTS_DIR / name)
    # Shadow path is allowed
    _assert_not_production_artifact(RAW_ARTIFACT_PATH)


def test_inner_calibration_splits_enforce_group_disjointness() -> None:
    X = np.array([f"text_{i}" for i in range(40)], dtype=object)
    y = np.array([0] * 32 + [1] * 8, dtype=int)
    groups = np.array([i // 2 for i in range(40)], dtype=int)
    splits = build_verified_inner_splits(X, y, groups, n_splits=4)
    assert len(splits) == 4
    for itr, iva in splits:
        assert set(groups[itr]).isdisjoint(set(groups[iva]))


def test_shadow_artifacts_load_and_predict_reproducibly() -> None:
    _require_shadow_artifacts()
    samples = [
        "software engineer build python flask backend apis with automated tests",
        "urgent hiring pay registration fee via telegram guaranteed income daily",
        "",
    ]
    for path in (RAW_ARTIFACT_PATH, SIG_ARTIFACT_PATH):
        m1 = joblib.load(path)
        m2 = joblib.load(path)
        p1 = m1.predict_proba(samples)
        p2 = m2.predict_proba(samples)
        assert p1.shape == (3, 2)
        assert np.all(np.isfinite(p1))
        assert np.all((p1 >= 0.0) & (p1 <= 1.0))
        assert np.allclose(p1, p2)


def test_shadow_metadata_integrity_and_validation_provenance() -> None:
    _require_shadow_artifacts()
    for art_path, meta_path, expected_cal in (
        (RAW_ARTIFACT_PATH, RAW_META_PATH, "none"),
        (SIG_ARTIFACT_PATH, SIG_META_PATH, "sigmoid"),
    ):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        assert meta["shadow_only"] is True
        assert meta["artifact_sha256"] == compute_sha256(art_path)
        assert meta["calibration_config"]["method"] == expected_cal
        tc = meta["validation_operating_points"]["threshold_config"]
        assert tc["selection_source"] == "validation_split"
        assert 0.0 < tc["advisory_threshold"] <= tc["floor_threshold"] < 1.0
        assert meta["test_evaluation"]["metrics"]["ece_10bin"] is not None
