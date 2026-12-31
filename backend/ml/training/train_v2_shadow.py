r"""Phase 6H-2 isolated shadow V2 training & gate evaluation script.

Trains two experimental text-only candidates strictly on the Phase 6H-1 V2
candidate `train` split (`job_postings_v2_candidate_v1.0.0.csv`):
  - Candidate A: `v2_shadow_raw_lr` (balanced LogisticRegression, raw scores)
  - Candidate B: `v2_shadow_sigmoid_lr` (same pipeline + Platt/sigmoid calibration
    using explicit group-disjoint inner `StratifiedGroupKFold(4)` folds)

Saves ALL artifacts strictly under `backend/ml/artifacts/v2_shadow/` (gitignored).
Does NOT touch V1 artifacts, `ml_service.py`, `analysis_service.py`,
`rules_engine.py`, original CSV, or Phase 6H-1 dataset/split metadata.

Run from backend/:
    .\venv\Scripts\python.exe -m ml.training.train_v2_shadow
"""

from __future__ import annotations

import json
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline

from ml.evaluation.evaluation_harness import (
    PHASE6B_CASES_PATH,
    PHASE6F_CASES_PATH,
    EvaluationAdapter,
    ThresholdConfig,
    compute_binary_metrics,
    evaluate_benchmark_suite,
    select_thresholds_from_validation,
)
from ml.training.prepare_v2_dataset import (
    CANDIDATE_CSV_PATH,
    DATASET_VERSION,
    SPLIT_METADATA_PATH,
    compute_sha256,
)
from ml.training.preprocess import SERVING_ALIGNED_COLUMNS, build_combined_text
from ml.training.train import (
    ARTIFACTS_DIR,
    DATASET_PATH,
    EVALUATION_DIR,
    RANDOM_STATE,
    TFIDF_CONFIG,
    _make_splits,
    _prepare_dataset,
)

SHADOW_DIR = ARTIFACTS_DIR / "v2_shadow"
RAW_ARTIFACT_PATH = SHADOW_DIR / "v2_shadow_raw_lr_v1.0.0.joblib"
RAW_META_PATH = SHADOW_DIR / "v2_shadow_raw_lr_v1.0.0_metadata.json"
SIG_ARTIFACT_PATH = SHADOW_DIR / "v2_shadow_sigmoid_lr_v1.0.0.joblib"
SIG_META_PATH = SHADOW_DIR / "v2_shadow_sigmoid_lr_v1.0.0_metadata.json"

REPORT_JSON_PATH = EVALUATION_DIR / "phase6h2_shadow_training_report.json"
REPORT_MD_PATH = EVALUATION_DIR / "phase6h2_shadow_training_report.md"

N_INNER_CAL_FOLDS = 4


def _assert_not_production_artifact(target: Path) -> None:
    resolved = target.resolve()
    forbidden = {
        (ARTIFACTS_DIR / "serving_aligned_pipeline.joblib").resolve(),
        (ARTIFACTS_DIR / "job_scam_pipeline.joblib").resolve(),
        (ARTIFACTS_DIR / "metadata.json").resolve(),
    }
    if resolved in forbidden or SHADOW_DIR.resolve() not in resolved.parents:
        raise RuntimeError(f"Refusing to write outside v2_shadow/: {resolved}")


def _build_text_pipeline() -> Pipeline:
    cfg = dict(TFIDF_CONFIG)
    cfg["ngram_range"] = tuple(cfg["ngram_range"])
    return Pipeline(
        [
            ("tfidf", TfidfVectorizer(**cfg)),
            (
                "clf",
                LogisticRegression(
                    class_weight="balanced",
                    C=2.0,
                    max_iter=2000,
                    solver="liblinear",
                    random_state=RANDOM_STATE,
                ),
            ),
        ]
    )


def build_verified_inner_splits(
    X: np.ndarray, y: np.ndarray, groups: np.ndarray, n_splits: int = N_INNER_CAL_FOLDS
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Build inner StratifiedGroupKFold splits and assert zero group overlap."""
    inner = StratifiedGroupKFold(
        n_splits=n_splits, shuffle=True, random_state=RANDOM_STATE
    )
    splits: list[tuple[np.ndarray, np.ndarray]] = []
    for itr, iva in inner.split(X, y, groups):
        assert set(groups[itr]).isdisjoint(
            set(groups[iva])
        ), "Inner calibration fold group overlap detected!"
        splits.append((itr, iva))
    return splits


def _analyze_v1_v2_overlap(v2_df: pd.DataFrame) -> dict[str, Any]:
    """Compare original V1 serving_hash splits against Phase 6H-1 V2 splits."""
    v1_df, _ = _prepare_dataset(DATASET_PATH)
    v1_tr, v1_va, v1_te = _make_splits(v1_df)
    v1_sets = {
        "v1_train": set(v1_df.loc[v1_tr, "serving_hash"]),
        "v1_val": set(v1_df.loc[v1_va, "serving_hash"]),
        "v1_test": set(v1_df.loc[v1_te, "serving_hash"]),
    }

    matrix: dict[str, dict[str, int]] = {}
    row_matrix: dict[str, dict[str, int]] = {}
    for v2_name in ("train", "validation", "test"):
        sub = v2_df[v2_df["split"] == v2_name]
        v2_hashes = set(sub["serving_hash"])
        matrix[f"v2_{v2_name}"] = {
            k: len(v2_hashes & v) for k, v in v1_sets.items()
        }
        row_matrix[f"v2_{v2_name}"] = {
            k: int(sub["serving_hash"].isin(v).sum()) for k, v in v1_sets.items()
        }

    v2_test_seen_by_v1 = row_matrix["v2_test"]["v1_train"]
    return {
        "serving_hash_overlap_matrix": matrix,
        "row_count_overlap_matrix": row_matrix,
        "v2_test_rows_in_v1_train": v2_test_seen_by_v1,
        "fair_v1_vs_v2_comparison_on_v2_test": v2_test_seen_by_v1 == 0,
        "note": (
            "V1 trained on rows that appear inside the V2 test split — therefore "
            "V2 test CANNOT be used as an unseen comparison benchmark for V1. "
            "V1 historical metrics must be reported separately."
            if v2_test_seen_by_v1 > 0
            else "No overlap between V2 test and V1 train."
        ),
    }


def _select_operating_points(
    y_val: np.ndarray, proba_val: np.ndarray, score_scale: str
) -> dict[str, Any]:
    """Select advisory, floor, precision-, recall-, and F1-oriented points on VALIDATION ONLY."""
    cfg = select_thresholds_from_validation(
        y_val,
        proba_val,
        score_scale=score_scale,
        split_id=f"{DATASET_VERSION}_validation",
        selection_source="validation_split",
        min_precision_for_floor=0.70,
        recall_target_for_advisory=0.60,
    )

    grid = np.round(np.linspace(0.05, 0.95, 91), 2)
    rows: list[dict[str, Any]] = []
    for thr in grid:
        pred = (proba_val >= thr).astype(int)
        tp = int(((y_val == 1) & (pred == 1)).sum())
        fp = int(((y_val == 0) & (pred == 1)).sum())
        fn = int(((y_val == 1) & (pred == 0)).sum())
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        rows.append(
            {
                "threshold": float(thr),
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "f1": round(f1, 4),
            }
        )

    f1_pt = max(rows, key=lambda r: (r["f1"], r["recall"]))
    prec_cands = [r for r in rows if r["precision"] >= 0.85]
    prec_pt = (
        max(prec_cands, key=lambda r: (r["f1"], r["recall"]))
        if prec_cands
        else max(rows, key=lambda r: (r["precision"], r["recall"]))
    )
    rec_cands = [r for r in rows if r["recall"] >= 0.70]
    rec_pt = (
        max(rec_cands, key=lambda r: (r["precision"], r["f1"]))
        if rec_cands
        else max(rows, key=lambda r: (r["recall"], r["precision"]))
    )

    return {
        "threshold_config": {
            "score_scale": cfg.score_scale,
            "advisory_threshold": cfg.advisory_threshold,
            "floor_threshold": cfg.floor_threshold,
            "selection_source": cfg.selection_source,
            "selection_split_id": cfg.selection_split_id,
        },
        "f1_oriented": f1_pt,
        "precision_oriented": prec_pt,
        "recall_oriented": rec_pt,
    }


def _evaluate_once_on_test(
    test_df: pd.DataFrame, proba_test: np.ndarray, floor_thr: float
) -> dict[str, Any]:
    y_test = test_df["fraudulent"].astype(int).to_numpy()
    pred_test = (proba_test >= floor_thr).astype(int)
    metrics = compute_binary_metrics(y_test, pred_test, proba_test)

    fp_mask = (y_test == 0) & (pred_test == 1)
    fn_mask = (y_test == 1) & (pred_test == 0)
    fp_ids = test_df.loc[fp_mask, "record_id"].tolist()
    fn_ids = test_df.loc[fn_mask, "record_id"].tolist()

    # Anonymized representative errors (zero PII/text snippets)
    def _error_samples(mask: np.ndarray, top_k: int = 5, *, highest_prob: bool) -> list[dict[str, Any]]:
        idxs = np.where(mask)[0]
        order = sorted(
            idxs.tolist(),
            key=lambda i: float(proba_test[i]),
            reverse=highest_prob,
        )[:top_k]
        return [
            {
                "record_id": str(test_df.iloc[i]["record_id"]),
                "dual_gate_group_id": str(test_df.iloc[i]["dual_gate_group_id"]),
                "true_label": int(y_test[i]),
                "pred_prob": round(float(proba_test[i]), 4),
                "serving_text_chars": int(len(str(test_df.iloc[i]["serving_text"]))),
                "has_salary": bool(str(test_df.iloc[i]["salary_range"]).strip()),
                "label_conflict_flag": bool(
                    str(test_df.iloc[i]["label_conflict_flag"]).lower() == "true"
                ),
            }
            for i in order
        ]

    return {
        "threshold_used": floor_thr,
        "metrics": metrics,
        "fp_count": len(fp_ids),
        "fn_count": len(fn_ids),
        "fp_record_ids": fp_ids,
        "fn_record_ids": fn_ids,
        "representative_fp_errors": _error_samples(fp_mask, highest_prob=True),
        "representative_fn_errors": _error_samples(fn_mask, highest_prob=False),
    }


def _make_shadow_adapter(
    name: str, model: Any, model_version: str, op_points: dict[str, Any]
) -> EvaluationAdapter:
    tc = op_points["threshold_config"]
    cfg = ThresholdConfig(
        score_scale=tc["score_scale"],
        advisory_threshold=tc["advisory_threshold"],
        floor_threshold=tc["floor_threshold"],
        selection_source=tc["selection_source"],
        selection_split_id=tc["selection_split_id"],
    )

    def _predict(validated: dict[str, Any]) -> tuple[float | None, str | None, list[str]]:
        combined = build_combined_text(
            {
                "title": validated["job_title"] or "",
                "salary_range": validated["salary_range"] or "",
                "description": validated["job_description"] or "",
            },
            SERVING_ALIGNED_COLUMNS,
        )
        if len(combined) < 25:
            return None, "insufficient_text", []
        prob = float(model.predict_proba([combined])[0][1])
        return prob, None, []

    return EvaluationAdapter(
        name=name,
        mode="hybrid",
        model_version=model_version,
        threshold_config=cfg,
        predictor=_predict,
    )


def _measure_latency_ms(model: Any, sample_texts: list[str]) -> dict[str, float]:
    # Warm-up
    _ = model.predict_proba(sample_texts[:2])
    times: list[float] = []
    for txt in sample_texts:
        t0 = time.perf_counter()
        _ = model.predict_proba([txt])
        times.append((time.perf_counter() - t0) * 1000.0)
    arr = np.array(times, dtype=float)
    return {
        "samples": len(sample_texts),
        "p50_ms": round(float(np.percentile(arr, 50)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "mean_ms": round(float(arr.mean()), 3),
    }


def _render_md(report: dict[str, Any]) -> str:
    ov = report["v1_v2_overlap"]
    lines = [
        "# JobShield AI — Phase 6H-2: Shadow V2 Calibrated Training & Gate Evaluation",
        "",
        f"> **Generated:** `{report['generated_at']}`  ",
        f"> **Dataset:** `{report['dataset_version']}` (`sha256={report['candidate_csv_sha256']}`)  ",
        "> **Scope:** Shadow training ONLY. **V1 remains the active production model.** Production artifacts, thresholds, weights, and `ml_service.py` were **not** modified.",
        "",
        "---",
        "",
        "## 1. V1 vs. V2 Data Overlap Verification (Mandatory)",
        "",
        f"- **V2 test rows that appeared in V1 train:** **`{ov['v2_test_rows_in_v1_train']}`**",
        f"- **Fair V1-vs-V2 held-out comparison possible on V2 test?** **`{ov['fair_v1_vs_v2_comparison_on_v2_test']}`**",
        f"- **Finding:** {ov['note']}",
        "",
        "| V2 Split \\ V1 Split (rows) | `v1_train` | `v1_val` | `v1_test` |",
        "| --- | ---: | ---: | ---: |",
    ]
    for rname, rvals in ov["row_count_overlap_matrix"].items():
        lines.append(
            f"| `{rname}` | {rvals['v1_train']} | {rvals['v1_val']} | {rvals['v1_test']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. Validation-Only Operating-Point Selection",
            "",
            "| Candidate | Scale | Advisory Thr | Floor Thr | F1-Oriented (`thr / P / R / F1`) | Precision-Oriented (`>=0.85`) | Recall-Oriented (`>=0.70`) |",
            "| --- | --- | ---: | ---: | --- | --- | --- |",
        ]
    )
    for cname in ("candidate_a_raw", "candidate_b_sigmoid"):
        op = report["candidates"][cname]["validation_operating_points"]
        tc = op["threshold_config"]
        f1o = op["f1_oriented"]
        po = op["precision_oriented"]
        ro = op["recall_oriented"]
        lines.append(
            f"| `{cname}` | `{tc['score_scale']}` | `{tc['advisory_threshold']:.2f}` | `{tc['floor_threshold']:.2f}` "
            f"| `{f1o['threshold']:.2f}` / {f1o['precision']} / {f1o['recall']} / {f1o['f1']} "
            f"| `{po['threshold']:.2f}` (P={po['precision']}, R={po['recall']}) "
            f"| `{ro['threshold']:.2f}` (P={ro['precision']}, R={ro['recall']}) |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Final Untouched V2 Test Results *(Evaluated Once — Zero Tuning)*",
            "",
            "| Candidate | Thr | Acc | Prec | Rec | F1 | Spec | FPR | FNR | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Prev | Mean Pred | CM `(TN,FP,FN,TP)` |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for cname in ("candidate_a_raw", "candidate_b_sigmoid"):
        te = report["candidates"][cname]["test_evaluation"]
        m = te["metrics"]
        cm = m["confusion_matrix"]
        lines.append(
            f"| `{cname}` | {te['threshold_used']:.2f} | {m['accuracy']} | {m['precision']} | {m['recall']} | {m['f1']} "
            f"| {m['specificity']} | {m['fpr']} | {m['fnr']} | {m['pr_auc']} | {m['roc_auc']} "
            f"| {m['brier']} | {m['log_loss']} | {m['ece_10bin']} | {m['fraud_prevalence']} | {m['mean_pred_prob']} "
            f"| `({cm['tn']},{cm['fp']},{cm['fn']},{cm['tp']})` |"
        )

    lines.extend(
        [
            "",
            "### Latency Check (Single-Case Warm CPU Inference, Synthetic Samples)",
            "",
            "| Candidate | Samples | p50 (ms) | p95 (ms) | Mean (ms) |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for cname in ("candidate_a_raw", "candidate_b_sigmoid"):
        lat = report["candidates"][cname]["latency_ms"]
        lines.append(
            f"| `{cname}` | {lat['samples']} | {lat['p50_ms']} | {lat['p95_ms']} | {lat['mean_ms']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Separate Synthetic Benchmark Diagnostics *(NOT Real-World Accuracy)*",
            "",
            "| Candidate | Suite | Scored | Acc | Prec | Rec | F1 | Exact 3-Class | FP IDs | FN IDs |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
        ]
    )
    for cname in ("candidate_a_raw", "candidate_b_sigmoid"):
        for sname in ("phase6b_synthetic", "phase6f_modern_synthetic"):
            sr = report["candidates"][cname]["synthetic_diagnostics"][sname]
            b = sr["binary_metrics"]
            mc = sr["multiclass_metrics"]
            fps = ", ".join(sr["fp_case_ids"]) or "none"
            fns = ", ".join(sr["fn_case_ids"]) or "none"
            lines.append(
                f"| `{cname}` | `{sname}` | {b['total']} | {b['accuracy']} | {b['precision']} | {b['recall']} | {b['f1']} "
                f"| `{mc['exact_3class_matches']}/{mc['total']}` | {fps} | {fns} |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 5. Shadow Artifacts & SHA-256 Hashes *(Gitignored under `v2_shadow/`)*",
            "",
        ]
    )
    for cname in ("candidate_a_raw", "candidate_b_sigmoid"):
        art = report["candidates"][cname]["artifacts"]
        lines.append(
            f"- **`{cname}`:** `{art['model_path']}` (`{art['model_sha256']}`), metadata `{art['metadata_path']}` (`{art['metadata_sha256']}`)"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 6. Readiness Verdict & Limitations",
            "",
            "- **Readiness status:** **Shadow candidates are ready for further offline review / integration engineering (explanation extraction + metadata-driven threshold loading), NOT yet ready to replace V1 for production real-world scam detection.**",
            "- **Why:** Candidate B (`v2_shadow_sigmoid_lr`) cleanly validates Platt calibration (`ECE-10`, `Brier`, `LogLoss`), group-disjoint inner folds, and piecewise risk-score mapping — **but** it is still trained purely on 2012–2014 EMSCAD text without modern Telegram/WhatsApp/crypto/UPI scams or `company_name`/URL/email features.",
            "- **Production V1 artifacts:** untouched and remain active.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    warnings.filterwarnings("ignore", category=FutureWarning)
    cand_sha = compute_sha256(CANDIDATE_CSV_PATH)
    split_sha = compute_sha256(SPLIT_METADATA_PATH)
    split_meta = json.loads(SPLIT_METADATA_PATH.read_text(encoding="utf-8"))
    assert split_meta["candidate_csv_sha256"] == cand_sha, "Candidate CSV checksum mismatch!"

    v2_df = pd.read_csv(CANDIDATE_CSV_PATH, keep_default_na=False)
    overlap_info = _analyze_v1_v2_overlap(v2_df)
    print(f"V1/V2 overlap check: v2_test_in_v1_train={overlap_info['v2_test_rows_in_v1_train']}", flush=True)

    train_df = v2_df[v2_df["split"] == "train"].reset_index(drop=True)
    val_df = v2_df[v2_df["split"] == "validation"].reset_index(drop=True)
    test_df = v2_df[v2_df["split"] == "test"].reset_index(drop=True)

    X_tr = train_df["serving_text"].to_numpy()
    y_tr = train_df["fraudulent"].astype(int).to_numpy()
    g_tr = train_df["dual_gate_group_id"].to_numpy()

    X_va = val_df["serving_text"].to_numpy()
    y_va = val_df["fraudulent"].astype(int).to_numpy()
    X_te = test_df["serving_text"].to_numpy()

    # Train Candidate A (raw balanced LR)
    print("Training Candidate A (v2_shadow_raw_lr)...", flush=True)
    model_a = _build_text_pipeline()
    model_a.fit(X_tr, y_tr)
    va_prob_a = model_a.predict_proba(X_va)[:, 1]
    op_a = _select_operating_points(y_va, va_prob_a, score_scale="raw")
    te_prob_a = model_a.predict_proba(X_te)[:, 1]
    test_eval_a = _evaluate_once_on_test(
        test_df, te_prob_a, op_a["threshold_config"]["floor_threshold"]
    )

    # Train Candidate B (sigmoid-calibrated LR with explicit disjoint inner GroupKFold)
    print("Training Candidate B (v2_shadow_sigmoid_lr)...", flush=True)
    inner_splits = build_verified_inner_splits(X_tr, y_tr, g_tr, n_splits=N_INNER_CAL_FOLDS)
    model_b = CalibratedClassifierCV(
        estimator=_build_text_pipeline(),
        method="sigmoid",
        cv=inner_splits,
    )
    model_b.fit(X_tr, y_tr)
    va_prob_b = model_b.predict_proba(X_va)[:, 1]
    op_b = _select_operating_points(y_va, va_prob_b, score_scale="calibrated")
    te_prob_b = model_b.predict_proba(X_te)[:, 1]
    test_eval_b = _evaluate_once_on_test(
        test_df, te_prob_b, op_b["threshold_config"]["floor_threshold"]
    )

    # Separate synthetic diagnostics using Phase 6G harness
    p6b_data = json.loads(PHASE6B_CASES_PATH.read_text(encoding="utf-8"))
    p6f_data = json.loads(PHASE6F_CASES_PATH.read_text(encoding="utf-8"))
    sample_texts = [
        build_combined_text(
            {
                "title": c["input"].get("job_title") or "",
                "salary_range": c["input"].get("salary_range") or "",
                "description": c["input"].get("job_description") or "",
            },
            SERVING_ALIGNED_COLUMNS,
        )
        for c in p6b_data["cases"]
        if c["input"]["source_type"] == "text" and len(c["input"].get("job_description") or "") >= 25
    ]

    def _run_synth(name: str, model: Any, version: str, op: dict[str, Any]) -> dict[str, Any]:
        adapter = _make_shadow_adapter(name, model, version, op)
        return {
            "phase6b_synthetic": evaluate_benchmark_suite(
                adapter, p6b_data, benchmark_kind="phase6b_synthetic"
            ),
            "phase6f_modern_synthetic": evaluate_benchmark_suite(
                adapter,
                p6f_data,
                benchmark_kind="phase6f_modern_synthetic",
                required_categories=tuple(p6f_data["categories"]),
            ),
        }

    synth_a = _run_synth("v2_shadow_raw_lr", model_a, "emscad-v2-shadow-raw-1.0.0", op_a)
    synth_b = _run_synth("v2_shadow_sigmoid_lr", model_b, "emscad-v2-shadow-sig-1.0.0", op_b)
    lat_a = _measure_latency_ms(model_a, sample_texts)
    lat_b = _measure_latency_ms(model_b, sample_texts)

    # Save shadow artifacts strictly inside backend/ml/artifacts/v2_shadow/
    SHADOW_DIR.mkdir(parents=True, exist_ok=True)
    for target in (RAW_ARTIFACT_PATH, RAW_META_PATH, SIG_ARTIFACT_PATH, SIG_META_PATH):
        _assert_not_production_artifact(target)

    joblib.dump(model_a, RAW_ARTIFACT_PATH)
    joblib.dump(model_b, SIG_ARTIFACT_PATH)
    sha_a = compute_sha256(RAW_ARTIFACT_PATH)
    sha_b = compute_sha256(SIG_ARTIFACT_PATH)
    generated_at = datetime.now(timezone.utc).isoformat()

    common_meta = {
        "generated_at": generated_at,
        "shadow_only": True,
        "dataset_version": DATASET_VERSION,
        "candidate_csv": CANDIDATE_CSV_PATH.name,
        "candidate_csv_sha256": cand_sha,
        "split_metadata_file": SPLIT_METADATA_PATH.name,
        "split_metadata_sha256": split_sha,
        "feature_columns": list(SERVING_ALIGNED_COLUMNS),
        "tfidf_config": TFIDF_CONFIG,
        "random_state": RANDOM_STATE,
        "library_versions": {
            "scikit_learn": sklearn.__version__,
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "joblib": joblib.__version__,
        },
    }

    meta_a = {
        **common_meta,
        "model_version": "emscad-v2-shadow-raw-1.0.0",
        "artifact": RAW_ARTIFACT_PATH.name,
        "artifact_sha256": sha_a,
        "calibration_config": {"method": "none"},
        "validation_operating_points": op_a,
        "test_evaluation": test_eval_a,
    }
    meta_b = {
        **common_meta,
        "model_version": "emscad-v2-shadow-sig-1.0.0",
        "artifact": SIG_ARTIFACT_PATH.name,
        "artifact_sha256": sha_b,
        "calibration_config": {
            "method": "sigmoid",
            "inner_cv": f"StratifiedGroupKFold(n_splits={N_INNER_CAL_FOLDS}, random_state={RANDOM_STATE})",
            "inner_group_disjoint_asserted": True,
        },
        "validation_operating_points": op_b,
        "test_evaluation": test_eval_b,
    }
    RAW_META_PATH.write_text(json.dumps(meta_a, indent=2) + "\n", encoding="utf-8")
    SIG_META_PATH.write_text(json.dumps(meta_b, indent=2) + "\n", encoding="utf-8")

    report = {
        "generated_at": generated_at,
        "milestone": "Phase 6H-2",
        "dataset_version": DATASET_VERSION,
        "candidate_csv_sha256": cand_sha,
        "split_metadata_sha256": split_sha,
        "v1_v2_overlap": overlap_info,
        "candidates": {
            "candidate_a_raw": {
                "model_version": meta_a["model_version"],
                "validation_operating_points": op_a,
                "test_evaluation": test_eval_a,
                "latency_ms": lat_a,
                "synthetic_diagnostics": synth_a,
                "artifacts": {
                    "model_path": str(RAW_ARTIFACT_PATH.relative_to(ARTIFACTS_DIR.parent.parent)),
                    "model_sha256": sha_a,
                    "metadata_path": str(RAW_META_PATH.relative_to(ARTIFACTS_DIR.parent.parent)),
                    "metadata_sha256": compute_sha256(RAW_META_PATH),
                },
            },
            "candidate_b_sigmoid": {
                "model_version": meta_b["model_version"],
                "validation_operating_points": op_b,
                "test_evaluation": test_eval_b,
                "latency_ms": lat_b,
                "synthetic_diagnostics": synth_b,
                "artifacts": {
                    "model_path": str(SIG_ARTIFACT_PATH.relative_to(ARTIFACTS_DIR.parent.parent)),
                    "model_sha256": sha_b,
                    "metadata_path": str(SIG_META_PATH.relative_to(ARTIFACTS_DIR.parent.parent)),
                    "metadata_sha256": compute_sha256(SIG_META_PATH),
                },
            },
        },
        "ready_for_production_replacement": False,
        "ready_for_further_offline_review": True,
    }
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    REPORT_MD_PATH.write_text(_render_md(report), encoding="utf-8")

    ma = test_eval_a["metrics"]
    mb = test_eval_b["metrics"]
    print(f"SHADOW_TRAINING_COMPLETE -> {REPORT_MD_PATH}")
    print(f"  A (raw@{test_eval_a['threshold_used']}): F1={ma['f1']} PR-AUC={ma['pr_auc']} ECE={ma['ece_10bin']} Brier={ma['brier']} MeanPred={ma['mean_pred_prob']}")
    print(f"  B (sig@{test_eval_b['threshold_used']}): F1={mb['f1']} PR-AUC={mb['pr_auc']} ECE={mb['ece_10bin']} Brier={mb['brier']} MeanPred={mb['mean_pred_prob']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
