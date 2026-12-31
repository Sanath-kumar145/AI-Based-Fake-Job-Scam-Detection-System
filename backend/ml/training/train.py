"""Phase 3B offline ML training and evaluation script for JobShield AI.

Features:
- Excludes surrogate `id` and unavailable binary flags.
- Strips HTML and normalizes EMSCAD placeholders consistently.
- Deduplicates normalized records BEFORE splitting.
- Uses two-stage StratifiedGroupKFold grouped by normalized serving-aligned text
  hash so identical job descriptions never leak across train, val, and test.
- Compares LogisticRegression, calibrated LinearSVC, and ComplementNB on BOTH:
  1) `full_text` (title, company_profile, description, requirements, benefits, salary_range)
  2) `serving_aligned` (title, salary_range, description)
- Tunes classification threshold strictly on validation data.
- Evaluates the selected model ONCE on the untouched final test set.
"""

from __future__ import annotations

import json
import sys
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
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

TRAINING_DIR = Path(__file__).resolve().parent
ML_ROOT = TRAINING_DIR.parent
BACKEND_ROOT = ML_ROOT.parent
DATASET_PATH = ML_ROOT / "dataset" / "job_postings_train.csv"
ARTIFACTS_DIR = ML_ROOT / "artifacts"
EVALUATION_DIR = ML_ROOT / "evaluation"

if __package__ in (None, "") and str(BACKEND_ROOT) not in sys.path:
    # Support direct script execution (`python ml/training/train.py`) alongside `python -m ml.training.train`.
    sys.path.insert(0, str(BACKEND_ROOT))

from ml.training.preprocess import (  # noqa: E402
    FULL_TEXT_COLUMNS,
    SERVING_ALIGNED_COLUMNS,
    build_combined_text,
    text_group_hash,
)

RANDOM_STATE = 42
TFIDF_CONFIG: dict[str, Any] = {
    "ngram_range": [1, 2],
    "max_features": 30000,
    "min_df": 2,
    "max_df": 0.95,
    "sublinear_tf": True,
    "strip_accents": "unicode",
    "stop_words": "english",
    "token_pattern": r"(?u)\b[a-zA-Z0-9_]{2,}\b",
}


def _build_vectorizer() -> TfidfVectorizer:
    cfg = dict(TFIDF_CONFIG)
    cfg["ngram_range"] = tuple(cfg["ngram_range"])
    return TfidfVectorizer(**cfg)


def _build_candidates() -> dict[str, Any]:
    return {
        "logistic_regression": LogisticRegression(
            class_weight="balanced",
            C=2.0,
            max_iter=2000,
            solver="liblinear",
            random_state=RANDOM_STATE,
        ),
        "linear_svc_calibrated": CalibratedClassifierCV(
            estimator=LinearSVC(
                class_weight="balanced",
                C=0.5,
                random_state=RANDOM_STATE,
            ),
            cv=5,
            method="sigmoid",
        ),
        "complement_nb": ComplementNB(alpha=0.5),
    }


def _compute_metrics(
    y_true: np.ndarray, y_proba: np.ndarray, threshold: float
) -> dict[str, Any]:
    y_pred = (y_proba >= threshold).astype(int)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
    return {
        "threshold": round(float(threshold), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_proba)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_proba)), 4),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "confusion_matrix": {
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "tp": tp,
            "matrix": [[tn, fp], [fn, tp]],
        },
    }


def _tune_threshold(y_val: np.ndarray, val_proba: np.ndarray) -> float:
    """Select the probability threshold maximizing fraudulent-class F1 on val set."""
    best_threshold = 0.50
    best_f1 = -1.0
    best_recall = -1.0
    for threshold in np.linspace(0.05, 0.95, 91):
        preds = (val_proba >= threshold).astype(int)
        f1 = f1_score(y_val, preds, zero_division=0)
        rec = recall_score(y_val, preds, zero_division=0)
        if f1 > best_f1 or (np.isclose(f1, best_f1) and rec > best_recall):
            best_f1 = f1
            best_recall = rec
            best_threshold = float(threshold)
    return round(best_threshold, 2)


def _split_stats(y: np.ndarray, name: str) -> dict[str, Any]:
    total = int(len(y))
    fraud = int(y.sum())
    genuine = total - fraud
    return {
        "split": name,
        "total": total,
        "genuine": genuine,
        "fraudulent": fraud,
        "fraud_pct": round((fraud / total) * 100, 2) if total else 0.0,
    }


def _extract_top_lr_features(pipeline: Pipeline, top_n: int = 25) -> dict[str, list[dict[str, Any]]]:
    tfidf: TfidfVectorizer = pipeline.named_steps["tfidf"]
    clf: LogisticRegression = pipeline.named_steps["clf"]
    feature_names = np.array(tfidf.get_feature_names_out())
    coefs = clf.coef_[0]
    top_pos_idx = np.argsort(coefs)[-top_n:][::-1]
    top_neg_idx = np.argsort(coefs)[:top_n]
    return {
        "fraud_indicative": [
            {"term": str(feature_names[i]), "weight": round(float(coefs[i]), 4)}
            for i in top_pos_idx
        ],
        "genuine_indicative": [
            {"term": str(feature_names[i]), "weight": round(float(coefs[i]), 4)}
            for i in top_neg_idx
        ],
    }


def _prepare_dataset(csv_path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw_df = pd.read_csv(csv_path)
    raw_rows = int(len(raw_df))

    # Drop rows missing/invalid target.
    df = raw_df.dropna(subset=["fraudulent"]).copy()
    df["fraudulent"] = df["fraudulent"].astype(int)
    df = df[df["fraudulent"].isin([0, 1])].copy()

    # Explicitly exclude surrogate `id` from model features.
    if "id" in df.columns:
        df = df.drop(columns=["id"])

    records = df.to_dict(orient="records")
    df["full_text"] = [build_combined_text(r, FULL_TEXT_COLUMNS) for r in records]
    df["serving_text"] = [build_combined_text(r, SERVING_ALIGNED_COLUMNS) for r in records]

    # Remove completely empty cleaned text rows.
    empty_full = int((df["full_text"].str.len() == 0).sum())
    df = df[df["full_text"].str.len() > 0].copy()

    df["full_hash"] = df["full_text"].map(text_group_hash)
    df["serving_hash"] = df["serving_text"].map(text_group_hash)

    # Check & remove any conflicting-label groups if present.
    label_counts = df.groupby("full_hash")["fraudulent"].nunique()
    conflicting_hashes = set(label_counts[label_counts > 1].index)
    conflicting_rows_removed = 0
    if conflicting_hashes:
        conflicting_rows_removed = int(df["full_hash"].isin(conflicting_hashes).sum())
        df = df[~df["full_hash"].isin(conflicting_hashes)].copy()

    before_dedup = int(len(df))
    df = df.drop_duplicates(subset=["full_hash"], keep="first").reset_index(drop=True)
    duplicates_removed = before_dedup - int(len(df))

    prep_stats = {
        "raw_rows": raw_rows,
        "empty_text_rows_removed": empty_full,
        "conflicting_label_rows_removed": conflicting_rows_removed,
        "duplicate_full_text_rows_removed": duplicates_removed,
        "deduplicated_rows": int(len(df)),
        "unique_serving_text_groups": int(df["serving_hash"].nunique()),
        "columns_excluded": [
            "id",
            "telecommuting",
            "has_company_logo",
            "has_questions",
        ],
    }
    return df, prep_stats


def _make_splits(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Two-stage StratifiedGroupKFold (~71% train / ~14% val / ~14% test)."""
    y = df["fraudulent"].to_numpy()
    groups = df["serving_hash"].to_numpy()

    outer = StratifiedGroupKFold(n_splits=7, shuffle=True, random_state=RANDOM_STATE)
    dev_idx, test_idx = next(outer.split(df, y, groups))

    inner = StratifiedGroupKFold(n_splits=6, shuffle=True, random_state=RANDOM_STATE)
    dev_y = y[dev_idx]
    dev_groups = groups[dev_idx]
    train_rel, val_rel = next(inner.split(dev_idx, dev_y, dev_groups))

    train_idx = dev_idx[train_rel]
    val_idx = dev_idx[val_rel]

    # Assert zero leakage by normalized serving_hash AND full_hash.
    assert set(groups[train_idx]).isdisjoint(set(groups[val_idx]))
    assert set(groups[train_idx]).isdisjoint(set(groups[test_idx]))
    assert set(groups[val_idx]).isdisjoint(set(groups[test_idx]))

    full_hashes = df["full_hash"].to_numpy()
    assert set(full_hashes[train_idx]).isdisjoint(set(full_hashes[val_idx]))
    assert set(full_hashes[train_idx]).isdisjoint(set(full_hashes[test_idx]))
    assert set(full_hashes[val_idx]).isdisjoint(set(full_hashes[test_idx]))

    return train_idx, val_idx, test_idx


def _evaluate_feature_set(
    feature_set_name: str,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
) -> tuple[list[dict[str, Any]], dict[str, Pipeline]]:
    results: list[dict[str, Any]] = []
    fitted_pipelines: dict[str, Pipeline] = {}

    for model_name, estimator in _build_candidates().items():
        pipeline = Pipeline(
            [
                ("tfidf", _build_vectorizer()),
                ("clf", estimator),
            ]
        )
        pipeline.fit(X_train, y_train)
        val_proba = pipeline.predict_proba(X_val)[:, 1]

        default_metrics = _compute_metrics(y_val, val_proba, threshold=0.50)
        tuned_threshold = _tune_threshold(y_val, val_proba)
        tuned_metrics = _compute_metrics(y_val, val_proba, threshold=tuned_threshold)

        results.append(
            {
                "feature_set": feature_set_name,
                "model_name": model_name,
                "val_default_threshold": default_metrics,
                "val_tuned_threshold": tuned_metrics,
                "selected_threshold": tuned_threshold,
            }
        )
        fitted_pipelines[model_name] = pipeline

    return results, fitted_pipelines


def _pick_best(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Select winner by validation PR-AUC, then tuned fraudulent-class F1, then recall."""
    return max(
        results,
        key=lambda r: (
            r["val_tuned_threshold"]["pr_auc"],
            r["val_tuned_threshold"]["f1"],
            r["val_tuned_threshold"]["recall"],
        ),
    )


def _write_markdown_summary(report: dict[str, Any], out_path: Path) -> None:
    lines = [
        "# Phase 3B — ML Model Evaluation Summary",
        "",
        f"- **Generated:** {report['generated_at']}",
        f"- **Dataset:** `{report['dataset']}`",
        f"- **Raw rows:** {report['preprocessing']['raw_rows']:,}",
        f"- **Deduplicated rows:** {report['preprocessing']['deduplicated_rows']:,}",
        f"- **Duplicates removed:** {report['preprocessing']['duplicate_full_text_rows_removed']:,}",
        f"- **Group leakage check:** Passed (0 overlapping `serving_hash` and `full_hash` across splits)",
        "",
        "## Split Statistics",
        "",
        "| Split | Total | Genuine (0) | Fraudulent (1) | Fraud % |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for s in report["splits"]:
        lines.append(
            f"| {s['split']} | {s['total']:,} | {s['genuine']:,} | {s['fraudulent']:,} | {s['fraud_pct']:.2f}% |"
        )

    lines.extend(
        [
            "",
            "## Validation Model Comparison (Tuned Threshold on Validation Set Only)",
            "",
            "| Feature Set | Model | Threshold | Precision | Recall | F1 (Fraud) | Macro F1 | PR-AUC | ROC-AUC | Accuracy* |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for r in report["validation_results"]:
        m = r["val_tuned_threshold"]
        lines.append(
            f"| `{r['feature_set']}` | `{r['model_name']}` | {m['threshold']:.2f} | "
            f"{m['precision']:.4f} | {m['recall']:.4f} | {m['f1']:.4f} | "
            f"{m['macro_f1']:.4f} | {m['pr_auc']:.4f} | {m['roc_auc']:.4f} | {m['accuracy']:.4f} |"
        )

    lines.extend(["", "*Accuracy is shown for transparency only and was NOT used for model selection.*"])

    for label, block in (
        ("Selected Primary Model (Final Untouched Test Set)", report["final_test_evaluation"]["primary"]),
        ("Best Serving-Aligned Model (Final Untouched Test Set)", report["final_test_evaluation"]["serving_aligned"]),
    ):
        m = block["metrics"]
        cm = m["confusion_matrix"]
        lines.extend(
            [
                "",
                f"## {label}",
                "",
                f"- **Feature set:** `{block['feature_set']}`",
                f"- **Model:** `{block['model_name']}`",
                f"- **Validation-tuned threshold:** `{m['threshold']:.2f}`",
                f"- **Precision (fraud):** `{m['precision']:.4f}`",
                f"- **Recall (fraud):** `{m['recall']:.4f}`",
                f"- **F1 (fraud):** `{m['f1']:.4f}`",
                f"- **Macro F1:** `{m['macro_f1']:.4f}`",
                f"- **PR-AUC:** `{m['pr_auc']:.4f}`",
                f"- **ROC-AUC:** `{m['roc_auc']:.4f}`",
                f"- **Accuracy:** `{m['accuracy']:.4f}`",
                f"- **Confusion Matrix:** `TN={cm['tn']}, FP={cm['fp']}, FN={cm['fn']}, TP={cm['tp']}`",
            ]
        )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    EVALUATION_DIR.mkdir(parents=True, exist_ok=True)

    if not DATASET_PATH.exists():
        print(f"ERROR: Dataset not found at {DATASET_PATH}")
        return 1

    print("Loading and preprocessing dataset...")
    df, prep_stats = _prepare_dataset(DATASET_PATH)
    train_idx, val_idx, test_idx = _make_splits(df)

    y_train = df["fraudulent"].to_numpy()[train_idx]
    y_val = df["fraudulent"].to_numpy()[val_idx]
    y_test = df["fraudulent"].to_numpy()[test_idx]

    splits = [
        _split_stats(y_train, "train"),
        _split_stats(y_val, "validation"),
        _split_stats(y_test, "test"),
    ]
    print("Splits:", json.dumps(splits))

    print("Training & comparing full_text models...")
    full_results, full_pipes = _evaluate_feature_set(
        "full_text",
        df["full_text"].to_numpy()[train_idx],
        y_train,
        df["full_text"].to_numpy()[val_idx],
        y_val,
    )

    print("Training & comparing serving_aligned models...")
    serving_results, serving_pipes = _evaluate_feature_set(
        "serving_aligned",
        df["serving_text"].to_numpy()[train_idx],
        y_train,
        df["serving_text"].to_numpy()[val_idx],
        y_val,
    )

    best_full = _pick_best(full_results)
    best_serving = _pick_best(serving_results)
    best_overall = _pick_best(full_results + serving_results)

    # Evaluate selected primary & best serving-aligned ONCE on the untouched final test set.
    primary_pipe = (
        full_pipes[best_overall["model_name"]]
        if best_overall["feature_set"] == "full_text"
        else serving_pipes[best_overall["model_name"]]
    )
    primary_X_test = (
        df["full_text"].to_numpy()[test_idx]
        if best_overall["feature_set"] == "full_text"
        else df["serving_text"].to_numpy()[test_idx]
    )
    primary_test_proba = primary_pipe.predict_proba(primary_X_test)[:, 1]
    primary_test_metrics = _compute_metrics(
        y_test, primary_test_proba, best_overall["selected_threshold"]
    )

    serving_best_pipe = serving_pipes[best_serving["model_name"]]
    serving_test_proba = serving_best_pipe.predict_proba(
        df["serving_text"].to_numpy()[test_idx]
    )[:, 1]
    serving_test_metrics = _compute_metrics(
        y_test, serving_test_proba, best_serving["selected_threshold"]
    )

    # Save artifacts
    primary_artifact_path = ARTIFACTS_DIR / "job_scam_pipeline.joblib"
    serving_artifact_path = ARTIFACTS_DIR / "serving_aligned_pipeline.joblib"
    joblib.dump(primary_pipe, primary_artifact_path)
    joblib.dump(serving_best_pipe, serving_artifact_path)

    top_features = {
        "full_text_logistic_regression": _extract_top_lr_features(
            full_pipes["logistic_regression"]
        ),
        "serving_aligned_logistic_regression": _extract_top_lr_features(
            serving_pipes["logistic_regression"]
        ),
    }
    (EVALUATION_DIR / "top_features.json").write_text(
        json.dumps(top_features, indent=2), encoding="utf-8"
    )

    generated_at = datetime.now(timezone.utc).isoformat()
    metadata = {
        "model_version": "emscad-tfidf-v1.0",
        "generated_at": generated_at,
        "dataset": DATASET_PATH.name,
        "random_state": RANDOM_STATE,
        "tfidf_config": TFIDF_CONFIG,
        "primary_model": {
            "artifact": primary_artifact_path.name,
            "feature_set": best_overall["feature_set"],
            "input_columns": list(
                FULL_TEXT_COLUMNS
                if best_overall["feature_set"] == "full_text"
                else SERVING_ALIGNED_COLUMNS
            ),
            "model_name": best_overall["model_name"],
            "threshold": best_overall["selected_threshold"],
            "test_metrics": primary_test_metrics,
        },
        "serving_aligned_model": {
            "artifact": serving_artifact_path.name,
            "feature_set": "serving_aligned",
            "input_columns": list(SERVING_ALIGNED_COLUMNS),
            "model_name": best_serving["model_name"],
            "threshold": best_serving["selected_threshold"],
            "test_metrics": serving_test_metrics,
        },
        "library_versions": {
            "scikit_learn": sklearn.__version__,
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "joblib": joblib.__version__,
        },
        "splits": splits,
        "preprocessing": prep_stats,
    }
    (ARTIFACTS_DIR / "metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    report = {
        "generated_at": generated_at,
        "dataset": DATASET_PATH.name,
        "preprocessing": prep_stats,
        "tfidf_config": TFIDF_CONFIG,
        "splits": splits,
        "validation_results": full_results + serving_results,
        "selection_criterion": "validation pr_auc, tie-broken by validation fraudulent-class f1 then recall",
        "selected_best_full_text": {
            "model_name": best_full["model_name"],
            "threshold": best_full["selected_threshold"],
            "val_metrics": best_full["val_tuned_threshold"],
        },
        "final_test_evaluation": {
            "primary": {
                "feature_set": best_overall["feature_set"],
                "model_name": best_overall["model_name"],
                "threshold": best_overall["selected_threshold"],
                "metrics": primary_test_metrics,
            },
            "serving_aligned": {
                "feature_set": "serving_aligned",
                "model_name": best_serving["model_name"],
                "threshold": best_serving["selected_threshold"],
                "metrics": serving_test_metrics,
            },
        },
    }
    (EVALUATION_DIR / "evaluation_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    _write_markdown_summary(report, EVALUATION_DIR / "evaluation_summary.md")

    print("TRAINING_COMPLETE")
    print(json.dumps(report["final_test_evaluation"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
