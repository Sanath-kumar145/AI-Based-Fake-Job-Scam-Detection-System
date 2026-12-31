"""Focused validation tests for Phase 6H-1 V2 candidate dataset preparation."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.training.prepare_v2_dataset import (
    CANDIDATE_CSV_PATH,
    DATASET_VERSION,
    REPORT_JSON_PATH,
    SOURCE_DATASET_ID,
    SPLIT_METADATA_PATH,
    compute_sha256,
    make_dual_gate_splits,
)
from ml.training.train import DATASET_PATH, RANDOM_STATE

EXPECTED_ORIGINAL_SHA256 = (
    "BFF4A764D6817A1051A3C46F38DE6AB4050CC41DDAFA6D6EE08022392A8D8375"
)
REQUIRED_COLUMNS = (
    "record_id",
    "source_row_id",
    "source_dataset",
    "dataset_version",
    "dedup_decision",
    "dual_gate_group_id",
    "serving_hash",
    "full_hash",
    "label_conflict_flag",
    "split",
    "title",
    "salary_range",
    "description",
    "serving_text",
    "fraudulent",
)


@pytest.fixture(scope="module")
def candidate_df() -> pd.DataFrame:
    if not CANDIDATE_CSV_PATH.is_file():
        pytest.skip("V2 candidate CSV not generated locally.")
    return pd.read_csv(CANDIDATE_CSV_PATH, keep_default_na=False)


def test_original_dataset_integrity_unchanged() -> None:
    if not DATASET_PATH.is_file():
        pytest.skip("Original EMSCAD CSV not present locally.")
    assert compute_sha256(DATASET_PATH) == EXPECTED_ORIGINAL_SHA256


def test_candidate_schema_and_provenance(candidate_df: pd.DataFrame) -> None:
    assert tuple(candidate_df.columns) == REQUIRED_COLUMNS
    assert len(candidate_df) == 11_005
    assert (candidate_df["source_dataset"] == SOURCE_DATASET_ID).all()
    assert (candidate_df["dataset_version"] == DATASET_VERSION).all()
    assert (candidate_df["dedup_decision"] == "retained_first_of_full_hash").all()
    assert candidate_df["record_id"].is_unique
    assert (candidate_df["source_row_id"].astype(str).str.len() > 0).all()


def test_labels_missing_values_and_duplicates(candidate_df: pd.DataFrame) -> None:
    labels = candidate_df["fraudulent"].astype(int)
    assert set(labels.unique()) == {0, 1}
    assert int(labels.sum()) == 500
    assert candidate_df["full_hash"].is_unique
    assert (candidate_df["serving_text"].str.len() > 0).all()
    assert not candidate_df["serving_text"].isna().any()


def test_group_disjointness_across_all_splits(candidate_df: pd.DataFrame) -> None:
    assert set(candidate_df["split"].unique()) == {"train", "validation", "test"}
    tr = candidate_df[candidate_df["split"] == "train"]
    va = candidate_df[candidate_df["split"] == "validation"]
    te = candidate_df[candidate_df["split"] == "test"]

    for col in ("dual_gate_group_id", "serving_hash", "full_hash"):
        assert set(tr[col]).isdisjoint(set(va[col])), f"{col} train/val overlap"
        assert set(tr[col]).isdisjoint(set(te[col])), f"{col} train/test overlap"
        assert set(va[col]).isdisjoint(set(te[col])), f"{col} val/test overlap"


def test_conflicting_label_groups_preserved_and_flagged(candidate_df: pd.DataFrame) -> None:
    grp_nunique = candidate_df.groupby("dual_gate_group_id")["fraudulent"].nunique()
    conflict_gids = set(grp_nunique[grp_nunique > 1].index)
    assert len(conflict_gids) == 3

    flagged_col = candidate_df["label_conflict_flag"].astype(str).str.lower() == "true"
    flagged_gids = set(candidate_df.loc[flagged_col, "dual_gate_group_id"])
    assert flagged_gids == conflict_gids


def test_split_reproducibility_matches_saved_metadata(candidate_df: pd.DataFrame) -> None:
    meta = json.loads(SPLIT_METADATA_PATH.read_text(encoding="utf-8"))
    assert meta["random_state"] == RANDOM_STATE
    assert meta["candidate_csv_sha256"] == compute_sha256(CANDIDATE_CSV_PATH)

    y = candidate_df["fraudulent"].astype(int).to_numpy()
    groups = candidate_df["dual_gate_group_id"].to_numpy()
    tr, va, te = make_dual_gate_splits(y, groups, seed=RANDOM_STATE)

    assert candidate_df.iloc[tr]["record_id"].tolist() == meta["record_splits"]["train"]
    assert candidate_df.iloc[va]["record_id"].tolist() == meta["record_splits"]["validation"]
    assert candidate_df.iloc[te]["record_id"].tolist() == meta["record_splits"]["test"]


def test_phase6h1_report_confirms_zero_synthetic_overlap() -> None:
    report = json.loads(Path(REPORT_JSON_PATH).read_text(encoding="utf-8"))
    assert report["benchmark_overlap"] == {"phase6b": 0, "phase6f": 0}
    assert report["modern_scam_coverage_solved"] is False
    assert report["source_csv_sha256"] == EXPECTED_ORIGINAL_SHA256
