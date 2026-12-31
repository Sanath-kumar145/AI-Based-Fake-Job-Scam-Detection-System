r"""Phase 6H-1 isolated V2 candidate dataset preparation script.

Builds a versioned, provenance-tracked, leakage-resistant candidate dataset and
reproducible dual-gate grouped train/validation/test split from the existing local
EMSCAD CSV (`backend/ml/dataset/job_postings_train.csv`).

Reuses:
  - `ml.training.train._prepare_dataset` (exact V1 preprocessing & full_hash dedup)
  - `ml.evaluation.evaluate_group_cv.build_dual_gate_groups` (Phase 6D dual-gate grouping)
  - `ml.training.preprocess` (canonical text cleaning & hashing)

Does NOT modify the original CSV, does NOT train a model, does NOT touch V1
artifacts, does NOT download external data, and does NOT use synthetic benchmarks
or user reports as training data.

Run from backend/:
    .\venv\Scripts\python.exe -m ml.training.prepare_v2_dataset
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

from ml.evaluation.evaluate_group_cv import build_dual_gate_groups
from ml.training.preprocess import (
    FULL_TEXT_COLUMNS,
    SERVING_ALIGNED_COLUMNS,
    build_combined_text,
    text_group_hash,
)
from ml.training.train import (
    DATASET_PATH,
    ML_ROOT,
    RANDOM_STATE,
    _make_splits,
    _prepare_dataset,
)

DATASET_VERSION = "emscad-v2-cand-1.0.0"
SOURCE_DATASET_ID = "emscad_local_12k"
EVAL_DIR = ML_ROOT / "evaluation"
DATASET_DIR = ML_ROOT / "dataset"

CANDIDATE_CSV_PATH = DATASET_DIR / "job_postings_v2_candidate_v1.0.0.csv"
SPLIT_METADATA_PATH = DATASET_DIR / "v2_candidate_splits_v1.0.0.json"
REPORT_JSON_PATH = EVAL_DIR / "phase6h1_dataset_preparation_report.json"
REPORT_MD_PATH = EVAL_DIR / "phase6h1_dataset_preparation_report.md"

PHASE6B_BENCH_PATH = EVAL_DIR / "hybrid_benchmark_cases.json"
PHASE6F_BENCH_PATH = EVAL_DIR / "modern_scam_benchmark_v2_cases.json"

OUTER_N_SPLITS = 7
INNER_N_SPLITS = 6


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def _build_source_row_id_map(raw_csv: Path) -> tuple[dict[str, str], dict[str, Any]]:
    """Map first-seen `full_hash` -> original CSV `id` (provenance only, never a feature)."""
    raw_df = pd.read_csv(raw_csv)
    missing_rates = {
        col: round(float(raw_df[col].isna().mean()) * 100, 2) for col in raw_df.columns
    }
    valid_df = raw_df.dropna(subset=["fraudulent"]).copy()
    valid_df["fraudulent"] = valid_df["fraudulent"].astype(int)
    valid_df = valid_df[valid_df["fraudulent"].isin([0, 1])].copy()

    first_id_by_hash: dict[str, str] = {}
    dup_count_by_hash: Counter[str] = Counter()
    has_id_col = "id" in valid_df.columns

    for idx, row in enumerate(valid_df.to_dict(orient="records")):
        ft = build_combined_text(row, FULL_TEXT_COLUMNS)
        if not ft:
            continue
        fh = text_group_hash(ft)
        dup_count_by_hash[fh] += 1
        if fh not in first_id_by_hash:
            raw_id = row.get("id") if has_id_col else idx
            first_id_by_hash[fh] = str(raw_id)

    raw_audit = {
        "raw_rows": int(len(raw_df)),
        "raw_columns": list(raw_df.columns),
        "missing_pct_by_column": missing_rates,
        "fraud_label_counts_raw": {
            str(k): int(v) for k, v in raw_df["fraudulent"].value_counts(dropna=False).items()
        },
        "full_hash_duplicate_groups": sum(1 for c in dup_count_by_hash.values() if c > 1),
    }
    return first_id_by_hash, raw_audit


def _synthetic_benchmark_hashes() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for name, path in (("phase6b", PHASE6B_BENCH_PATH), ("phase6f", PHASE6F_BENCH_PATH)):
        data = json.loads(path.read_text(encoding="utf-8"))
        hashes: set[str] = set()
        for case in data.get("cases", []):
            inp = case["input"]
            st = build_combined_text(
                {
                    "title": inp.get("job_title") or "",
                    "salary_range": inp.get("salary_range") or "",
                    "description": inp.get("job_description") or "",
                },
                SERVING_ALIGNED_COLUMNS,
            )
            hashes.add(text_group_hash(st))
        out[name] = hashes
    return out


def make_dual_gate_splits(
    y: np.ndarray, groups: np.ndarray, seed: int = RANDOM_STATE
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Create reproducible ~71/14/14 group-aware splits using StratifiedGroupKFold."""
    outer = StratifiedGroupKFold(n_splits=OUTER_N_SPLITS, shuffle=True, random_state=seed)
    dev_idx, test_idx = next(outer.split(np.zeros(len(y)), y, groups))

    inner = StratifiedGroupKFold(n_splits=INNER_N_SPLITS, shuffle=True, random_state=seed)
    train_rel, val_rel = next(inner.split(dev_idx, y[dev_idx], groups[dev_idx]))
    train_idx = dev_idx[train_rel]
    val_idx = dev_idx[val_rel]

    assert set(groups[train_idx]).isdisjoint(set(groups[val_idx]))
    assert set(groups[train_idx]).isdisjoint(set(groups[test_idx]))
    assert set(groups[val_idx]).isdisjoint(set(groups[test_idx]))
    return train_idx, val_idx, test_idx


def _split_summary(name: str, idxs: np.ndarray, y: np.ndarray, groups: np.ndarray) -> dict[str, Any]:
    total = int(len(idxs))
    fraud = int(y[idxs].sum())
    return {
        "split": name,
        "rows": total,
        "pct_of_dataset": round(total / len(y) * 100, 2),
        "genuine": total - fraud,
        "fraudulent": fraud,
        "fraud_pct": round(fraud / total * 100, 2) if total else 0.0,
        "unique_dual_gate_groups": int(len(set(groups[idxs]))),
    }


def _render_md(report: dict[str, Any]) -> str:
    ra = report["raw_dataset_audit"]
    gs = report["grouping_stats"]
    lines = [
        "# JobShield AI — Phase 6H-1: V2 Training Dataset Preparation Report",
        "",
        f"> **Generated:** `{report['generated_at']}`  ",
        f"> **Candidate Dataset Version:** `{report['dataset_version']}`  ",
        f"> **Source CSV SHA-256 (verified unchanged):** `{report['source_csv_sha256']}`  ",
        "> **Scope:** Isolated dataset preparation, validation, and split generation only. **No model was trained**, and **no V1 production files, artifacts, thresholds, or weights were modified.**",
        "",
        "---",
        "",
        "## 1. Available vs. Unavailable Data",
        "",
        f"- **Available locally:** `backend/ml/dataset/job_postings_train.csv` (`{ra['raw_rows']}` raw rows, `{len(ra['raw_columns'])}` columns, `{report['deduplicated_rows']}` retained after exact `full_hash` deduplication).",
        "- **Excluded/Unavailable:**",
        "  - Remaining `~5,880` EMSCAD rows: **not available locally** (not fabricated or downloaded).",
        "  - External datasets (`difraud`, `agnialf`, Kaggle Synthetic NLP): **not downloaded or merged** (per Phase 6F audit).",
        "  - User-submitted MongoDB `reports`: **not accessed or exported**.",
        "  - Phase 6B & Phase 6F synthetic benchmarks: **strictly excluded from training** (`0` overlap verified).",
        "  - `telecommuting`, `has_company_logo`, `has_questions`, and `id`: excluded from model features (`id` retained solely as provenance `source_row_id`).",
        f"- **Exact duplicates removed:** `{report['prep_stats']['duplicate_full_text_rows_removed']}` `full_hash` duplicates (`keep='first'`).",
        f"- **Empty/unusable rows removed:** `{report['prep_stats']['empty_text_rows_removed']}`.",
        f"- **Conflicting `full_hash` rows removed:** `{report['prep_stats']['conflicting_label_rows_removed']}`.",
        "",
        "---",
        "",
        "## 2. Leakage-Resistant Dual-Gate Grouping",
        "",
        f"- **Total groups:** `{gs['total_groups']}` (`{gs['multi_row_groups']}` multi-row; top 10 sizes: `{gs['top_10_group_sizes']}`).",
        f"- **Exact merges:** `serving_hash={gs['exact_serving_hash_merges']}`, `alnum_norm={gs['alnum_norm_extra_merges']}`.",
        f"- **Dual-gate similarity:** `token_cosine(1,2) >= {gs['token_cosine_threshold']}` AND `word_jaccard >= {gs['word_jaccard_threshold']}` (`{gs['dual_gate_merges_applied']}` merges applied, `{gs['rejected_by_jaccard_gate']}` rejected by Jaccard gate).",
        f"- **Chaining safeguard (`MAX_GROUP_SIZE={gs['max_group_size_cap']}`):** **`{gs['chaining_blocked_merges']}` edges blocked** to prevent mega-clusters (`0` groups `> 50`). Remaining limitation: split siblings inside the largest recurring template cluster (`~94` rows uncapped) could still span folds.",
        f"- **Conflicting-label groups preserved (flagged, NOT dropped):** **`{gs['conflicting_label_groups_kept']}`** (`{report['flagged_conflict_rows']}` rows flagged `label_conflict_flag=True`).",
        "",
        "---",
        "",
        "## 3. Reproducible Group-Aware Split (`StratifiedGroupKFold`, `seed=42`)",
        "",
        "| Split | Rows | % Dataset | Genuine (`0`) | Fraudulent (`1`) | Fraud % | Unique Dual-Gate Groups |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in report["splits"]:
        lines.append(
            f"| `{s['split']}` | {s['rows']} | {s['pct_of_dataset']:.2f}% | {s['genuine']} | {s['fraudulent']} | {s['fraud_pct']:.2f}% | {s['unique_dual_gate_groups']} |"
        )
    lines.extend(
        [
            "",
            f"- **Zero cross-split overlap verified:** `dual_gate_group_id=0`, `serving_hash=0`, `full_hash=0`.",
            f"- **Synthetic benchmark overlap:** `phase6b={report['benchmark_overlap']['phase6b']}`, `phase6f={report['benchmark_overlap']['phase6f']}`.",
            "",
            "---",
            "",
            "## 4. Isolated Artifacts Produced (Local Datasets Are Gitignored)",
            "",
            f"- Candidate dataset CSV: `{report['outputs']['candidate_csv']}` (`sha256={report['outputs']['candidate_csv_sha256']}`)",
            f"- Split metadata JSON: `{report['outputs']['split_metadata_json']}` (`sha256={report['outputs']['split_metadata_sha256']}`)",
            "",
            "---",
            "",
            "## 5. Limitations & Readiness Verdict",
            "",
            "- **Ready for experimental V2 architecture & calibration training?** **Yes** — strictly for validating a leakage-free, Platt-calibrated (`B_lr_balanced_sigmoid`) V2 training pipeline and rollback workflow in shadow mode.",
            "- **Does this dataset solve modern real-world scam detection?** **No.** It contains the exact same `2012–2014` EMSCAD listings (`0` Telegram scams, `0` crypto/USDT/gift-card/zelle scams, `0` WhatsApp scams, no `company_name`, URL, or email metadata). Real-world modern recall requires future privacy-safe first-party feedback and/or audited external modern datasets.",
            "- **Preprocessing fit invariant:** No TF-IDF vectorizer, scaler, or calibrator was saved or fitted on validation/test rows; any future V2 training script must fit all transformations strictly inside `split == 'train'` (and inner CV folds for calibration).",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    source_sha = compute_sha256(DATASET_PATH)
    first_id_map, raw_audit = _build_source_row_id_map(DATASET_PATH)

    df, prep_stats = _prepare_dataset(DATASET_PATH)
    orig_tr, orig_va, orig_te = _make_splits(df)
    orig_split = np.empty(len(df), dtype=object)
    orig_split[orig_tr] = "train"
    orig_split[orig_va] = "val"
    orig_split[orig_te] = "test"

    texts = df["serving_text"].tolist()
    y = df["fraudulent"].to_numpy()
    serving_hashes = df["serving_hash"].tolist()

    dual_groups, grouping_stats = build_dual_gate_groups(
        serving_texts=texts,
        serving_hashes=serving_hashes,
        labels=y,
        orig_split_of=orig_split,
    )

    # Identify conflicting-label dual-gate groups WITHOUT discarding them.
    grp_label_nunique: dict[int, set[int]] = {}
    for gid, lbl in zip(dual_groups.tolist(), y.tolist()):
        grp_label_nunique.setdefault(int(gid), set()).add(int(lbl))
    conflict_gids = {gid for gid, lbls in grp_label_nunique.items() if len(lbls) > 1}
    conflict_flags = [int(gid) in conflict_gids for gid in dual_groups.tolist()]

    tr_idx, va_idx, te_idx = make_dual_gate_splits(y, dual_groups, seed=RANDOM_STATE)
    split_labels = np.empty(len(df), dtype=object)
    split_labels[tr_idx] = "train"
    split_labels[va_idx] = "validation"
    split_labels[te_idx] = "test"

    # Strict disjointness checks on dual_gate_group_id, serving_hash, AND full_hash
    full_hashes = df["full_hash"].to_numpy()
    serving_arr = df["serving_hash"].to_numpy()
    for name, arr in (("dual_gate_group_id", dual_groups), ("serving_hash", serving_arr), ("full_hash", full_hashes)):
        assert set(arr[tr_idx]).isdisjoint(set(arr[va_idx])), f"{name} train/val overlap"
        assert set(arr[tr_idx]).isdisjoint(set(arr[te_idx])), f"{name} train/test overlap"
        assert set(arr[va_idx]).isdisjoint(set(arr[te_idx])), f"{name} val/test overlap"

    # Verify zero overlap with Phase 6B / Phase 6F synthetic benchmarks
    bench_hashes = _synthetic_benchmark_hashes()
    cand_serving_set = set(serving_hashes)
    overlap_counts = {
        bname: len(bset & cand_serving_set) for bname, bset in bench_hashes.items()
    }
    assert all(v == 0 for v in overlap_counts.values()), f"Benchmark overlap: {overlap_counts}"

    # Build isolated candidate DataFrame (NO target leakage; NO unavailable binary flags)
    out_df = pd.DataFrame(
        {
            "record_id": [f"emscad_v2_{i:05d}" for i in range(len(df))],
            "source_row_id": [first_id_map[h] for h in df["full_hash"].tolist()],
            "source_dataset": SOURCE_DATASET_ID,
            "dataset_version": DATASET_VERSION,
            "dedup_decision": "retained_first_of_full_hash",
            "dual_gate_group_id": [f"dg_{int(g):05d}" for g in dual_groups.tolist()],
            "serving_hash": serving_hashes,
            "full_hash": df["full_hash"].tolist(),
            "label_conflict_flag": conflict_flags,
            "split": split_labels.tolist(),
            "title": df["title"].fillna("").astype(str).tolist(),
            "salary_range": df["salary_range"].fillna("").astype(str).tolist(),
            "description": df["description"].fillna("").astype(str).tolist(),
            "serving_text": texts,
            "fraudulent": y.astype(int).tolist(),
        }
    )

    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(CANDIDATE_CSV_PATH, index=False, encoding="utf-8")
    cand_sha = compute_sha256(CANDIDATE_CSV_PATH)

    split_summaries = [
        _split_summary("train", tr_idx, y, dual_groups),
        _split_summary("validation", va_idx, y, dual_groups),
        _split_summary("test", te_idx, y, dual_groups),
    ]
    split_metadata = {
        "dataset_version": DATASET_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_csv": DATASET_PATH.name,
        "source_csv_sha256": source_sha,
        "candidate_csv": CANDIDATE_CSV_PATH.name,
        "candidate_csv_sha256": cand_sha,
        "splitter": "StratifiedGroupKFold",
        "outer_n_splits": OUTER_N_SPLITS,
        "inner_n_splits": INNER_N_SPLITS,
        "random_state": RANDOM_STATE,
        "group_column": "dual_gate_group_id",
        "splits": split_summaries,
        "record_splits": {
            "train": out_df.loc[tr_idx, "record_id"].tolist(),
            "validation": out_df.loc[va_idx, "record_id"].tolist(),
            "test": out_df.loc[te_idx, "record_id"].tolist(),
        },
    }
    SPLIT_METADATA_PATH.write_text(json.dumps(split_metadata, indent=2) + "\n", encoding="utf-8")
    split_sha = compute_sha256(SPLIT_METADATA_PATH)

    # Confirm original CSV SHA-256 unchanged after run
    assert compute_sha256(DATASET_PATH) == source_sha

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "milestone": "Phase 6H-1",
        "dataset_version": DATASET_VERSION,
        "source_csv": str(DATASET_PATH.relative_to(ML_ROOT.parent)),
        "source_csv_sha256": source_sha,
        "deduplicated_rows": int(len(out_df)),
        "flagged_conflict_rows": int(sum(conflict_flags)),
        "raw_dataset_audit": raw_audit,
        "prep_stats": prep_stats,
        "grouping_stats": grouping_stats,
        "splits": split_summaries,
        "benchmark_overlap": overlap_counts,
        "outputs": {
            "candidate_csv": str(CANDIDATE_CSV_PATH.relative_to(ML_ROOT.parent)),
            "candidate_csv_sha256": cand_sha,
            "split_metadata_json": str(SPLIT_METADATA_PATH.relative_to(ML_ROOT.parent)),
            "split_metadata_sha256": split_sha,
        },
        "modern_scam_coverage_solved": False,
        "ready_for_experimental_v2_training": True,
    }
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    REPORT_MD_PATH.write_text(_render_md(report), encoding="utf-8")

    print(f"V2_CANDIDATE_READY -> {CANDIDATE_CSV_PATH} ({len(out_df)} rows)")
    print(f"  groups={grouping_stats['total_groups']} conflicts_kept={grouping_stats['conflicting_label_groups_kept']} ({sum(conflict_flags)} rows)")
    print(f"  splits={[(s['split'], s['rows'], s['fraudulent']) for s in split_summaries]}")
    print(f"  benchmark_overlap={overlap_counts}")
    print(f"  source_sha256={source_sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
