r"""Phase 6G unified offline evaluation harness for JobShield AI.

Provides a single, reusable, leakage-safe interface to evaluate:
  - Existing V1 raw Logistic Regression (ML-only or hybrid)
  - Future calibrated Logistic Regression (ML-only or hybrid w/ piecewise scaling)
  - Future alternative V2 model candidates (via pluggable predictor functions)
  - Rules-only detector results

Strictly separates benchmark sources (`emscad_grouped_cv`, `phase6b_synthetic`,
`phase6f_modern_synthetic`, `real_world_independent`) and refuses to merge them
into a single combined accuracy figure.

Run from backend/ to generate separate Phase 6G baseline diagnostic outputs:
    .\venv\Scripts\python.exe -m ml.evaluation.evaluation_harness
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    log_loss,
    roc_auc_score,
)

from app import create_app
from app.config import BaseConfig
from app.models.analysis_model import (
    ANALYSIS_ENGINE_HYBRID,
    ANALYSIS_ENGINE_RULES,
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_HIGH_RISK,
    CLASSIFICATION_SUSPICIOUS,
    SOURCE_TYPE_TEXT,
)
from app.services.analysis_service import _combine_hybrid_result
from app.services.ml_service import predict_job_scam, reset_ml_cache
from app.services.rules_engine import analyze_job_posting
from app.utils.analysis_validators import validate_analysis_payload
from ml.training.preprocess import (
    SERVING_ALIGNED_COLUMNS,
    build_combined_text,
    text_group_hash,
)

EVAL_DIR = Path(__file__).resolve().parent
PHASE6B_CASES_PATH = EVAL_DIR / "hybrid_benchmark_cases.json"
PHASE6F_CASES_PATH = EVAL_DIR / "modern_scam_benchmark_v2_cases.json"
GROUP_CV_REPORT_PATH = EVAL_DIR / "group_cv_calibration_report.json"
DEFAULT_JSON_OUT = EVAL_DIR / "phase6g_harness_summary.json"
DEFAULT_MD_OUT = EVAL_DIR / "phase6g_evaluation_report.md"

CLASSES: tuple[str, ...] = (
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_SUSPICIOUS,
    CLASSIFICATION_HIGH_RISK,
)
RISKY_CLASSES = frozenset({CLASSIFICATION_SUSPICIOUS, CLASSIFICATION_HIGH_RISK})
VALID_SCORE_SCALES = frozenset({"raw", "calibrated"})
ALLOWED_THRESHOLD_SOURCES = frozenset(
    {"fixed_reference", "validation_cv", "validation_split"}
)
VALID_BENCHMARK_KINDS = frozenset(
    {
        "emscad_grouped_cv",
        "phase6b_synthetic",
        "phase6f_modern_synthetic",
        "real_world_independent",
    }
)
SYNTHETIC_BENCHMARK_KINDS = frozenset(
    {"phase6b_synthetic", "phase6f_modern_synthetic"}
)
VALID_ADAPTER_MODES = frozenset({"rules-only", "ml-only", "hybrid"})

# Predictor signature: (validated_input) -> (prob_or_none, skip_reason_or_none, top_terms)
PredictorFn = Callable[
    [dict[str, Any]],
    tuple[float | None, str | None, list[str]],
]


@dataclass(frozen=True)
class ThresholdConfig:
    """Validated threshold & score-scale metadata with mandatory provenance."""

    score_scale: str
    advisory_threshold: float
    floor_threshold: float
    selection_source: str
    selection_split_id: str

    def __post_init__(self) -> None:
        validate_threshold_provenance(self)


def validate_threshold_provenance(cfg: ThresholdConfig) -> None:
    """Raise ValueError when thresholds are malformed or sourced from test data."""
    if cfg.score_scale not in VALID_SCORE_SCALES:
        raise ValueError(
            f"Invalid score_scale {cfg.score_scale!r}; expected one of {sorted(VALID_SCORE_SCALES)}."
        )
    if not (0.0 < cfg.advisory_threshold < 1.0):
        raise ValueError(
            f"advisory_threshold must be strictly in (0, 1); got {cfg.advisory_threshold!r}."
        )
    if not (0.0 < cfg.floor_threshold < 1.0):
        raise ValueError(
            f"floor_threshold must be strictly in (0, 1); got {cfg.floor_threshold!r}."
        )
    if cfg.floor_threshold < cfg.advisory_threshold:
        raise ValueError(
            f"floor_threshold ({cfg.floor_threshold}) must be >= advisory_threshold ({cfg.advisory_threshold})."
        )
    if cfg.selection_source not in ALLOWED_THRESHOLD_SOURCES:
        raise ValueError(
            f"Invalid threshold selection_source {cfg.selection_source!r}. "
            f"Test-set threshold selection is forbidden; allowed: {sorted(ALLOWED_THRESHOLD_SOURCES)}."
        )
    if not cfg.selection_split_id or not cfg.selection_split_id.strip():
        raise ValueError("selection_split_id must be a non-empty provenance identifier.")


def map_probability_to_risk_score(prob: float, cfg: ThresholdConfig) -> int:
    """Map a probability in [0, 1] into an operational 0-100 ML risk score.

    - `raw`: exact V1 behavior (`round(prob * 100)`).
    - `calibrated`: piecewise-linear monotone anchor driven strictly by
      validation-selected `(t_adv, t_floor)` so calibrated base-rate-centered
      probabilities are not silently suppressed by raw V1 thresholds:
        [0, t_adv)       -> [0, 49]
        [t_adv, t_floor) -> [50, 68]
        [t_floor, 1.0]   -> [69, 100]
    """
    if not math.isfinite(prob) or not (0.0 <= prob <= 1.0):
        raise ValueError(f"Predicted probability out of [0, 1] bounds: {prob!r}.")
    if cfg.score_scale == "raw":
        return max(0, min(100, round(prob * 100)))

    t_adv = cfg.advisory_threshold
    t_floor = cfg.floor_threshold
    if prob < t_adv:
        scaled = (prob / t_adv) * 49.0
    elif prob < t_floor:
        span = max(t_floor - t_adv, 1e-9)
        scaled = 50.0 + ((prob - t_adv) / span) * 18.0
    else:
        span = max(1.0 - t_floor, 1e-9)
        scaled = 69.0 + ((prob - t_floor) / span) * 31.0
    return max(0, min(100, round(scaled)))


def _safe_ratio(num: float, den: float) -> float | None:
    return round(num / den, 4) if den > 0 else None


def compute_reliability_bins(
    y_true: np.ndarray, y_proba: np.ndarray, n_bins: int = 10
) -> tuple[float | None, list[dict[str, Any]]]:
    """Compute n-bin Expected Calibration Error and per-bin reliability statistics."""
    n = len(y_true)
    if n == 0:
        return None, []
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bins: list[dict[str, Any]] = []
    for idx in range(n_bins):
        lo = float(edges[idx])
        hi = float(edges[idx + 1])
        mask = (y_proba >= lo) & (y_proba <= hi if idx == n_bins - 1 else y_proba < hi)
        cnt = int(mask.sum())
        if cnt > 0:
            mean_p = float(y_proba[mask].mean())
            emp_r = float(y_true[mask].mean())
            ece += (cnt / n) * abs(emp_r - mean_p)
            bins.append(
                {
                    "bin_lo": round(lo, 2),
                    "bin_hi": round(hi, 2),
                    "count": cnt,
                    "mean_pred": round(mean_p, 4),
                    "empirical_rate": round(emp_r, 4),
                }
            )
        else:
            bins.append(
                {
                    "bin_lo": round(lo, 2),
                    "bin_hi": round(hi, 2),
                    "count": 0,
                    "mean_pred": None,
                    "empirical_rate": None,
                }
            )
    return round(float(ece), 4), bins


def compute_binary_metrics(
    y_true: list[int] | np.ndarray,
    y_pred: list[int] | np.ndarray,
    y_proba: list[float] | np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute binary metrics with explicit None for undefined denominators/classes."""
    yt = np.asarray(y_true, dtype=int)
    yp = np.asarray(y_pred, dtype=int)
    if len(yt) != len(yp):
        raise ValueError(f"y_true length ({len(yt)}) != y_pred length ({len(yp)}).")
    if len(yt) == 0:
        raise ValueError("Cannot compute binary metrics on an empty sample.")
    if not set(np.unique(yt)).issubset({0, 1}):
        raise ValueError(f"y_true contains non-binary labels: {np.unique(yt).tolist()}.")
    if not set(np.unique(yp)).issubset({0, 1}):
        raise ValueError(f"y_pred contains non-binary predictions: {np.unique(yp).tolist()}.")

    cm = confusion_matrix(yt, yp, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
    total = tn + fp + fn + tp

    precision = _safe_ratio(tp, tp + fp)
    recall = _safe_ratio(tp, tp + fn)
    specificity = _safe_ratio(tn, tn + fp)
    fpr = _safe_ratio(fp, tn + fp)
    fnr = _safe_ratio(fn, tp + fn)
    f1: float | None = None
    if precision is not None and recall is not None and (precision + recall) > 0:
        f1 = round((2 * precision * recall) / (precision + recall), 4)

    pr_auc: float | None = None
    roc_auc: float | None = None
    brier: float | None = None
    ll: float | None = None
    ece: float | None = None
    mean_pred: float | None = None
    rel_bins: list[dict[str, Any]] = []

    if y_proba is not None:
        pr = np.asarray(y_proba, dtype=float)
        if len(pr) != len(yt):
            raise ValueError(f"y_proba length ({len(pr)}) != y_true length ({len(yt)}).")
        if not np.all(np.isfinite(pr)) or np.any((pr < 0.0) | (pr > 1.0)):
            raise ValueError("y_proba must contain finite probabilities in [0, 1].")
        both_classes = len(np.unique(yt)) == 2
        if both_classes:
            pr_auc = round(float(average_precision_score(yt, pr)), 4)
            roc_auc = round(float(roc_auc_score(yt, pr)), 4)
        brier = round(float(brier_score_loss(yt, pr)), 4)
        ll = round(float(log_loss(yt, np.clip(pr, 1e-6, 1.0 - 1e-6), labels=[0, 1])), 4)
        ece, rel_bins = compute_reliability_bins(yt, pr, n_bins=10)
        mean_pred = round(float(pr.mean()), 4)

    return {
        "total": total,
        "fraud_prevalence": round(float(yt.mean()), 4),
        "mean_pred_prob": mean_pred,
        "accuracy": _safe_ratio(tp + tn, total),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "specificity": specificity,
        "fpr": fpr,
        "fnr": fnr,
        "pr_auc": pr_auc,
        "roc_auc": roc_auc,
        "brier": brier,
        "log_loss": ll,
        "ece_10bin": ece,
        "reliability_bins": rel_bins,
        "confusion_matrix": {
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "tp": tp,
            "matrix": [[tn, fp], [fn, tp]],
        },
    }


def compute_multiclass_metrics(
    y_true_cls: list[str], y_pred_cls: list[str]
) -> dict[str, Any]:
    """Compute 3-class confusion matrix and per-tier diagnostics."""
    if len(y_true_cls) != len(y_pred_cls):
        raise ValueError("y_true_cls and y_pred_cls must have identical length.")
    valid = set(CLASSES)
    bad_true = set(y_true_cls) - valid
    bad_pred = set(y_pred_cls) - valid
    if bad_true:
        raise ValueError(f"Invalid expected classifications: {sorted(bad_true)}.")
    if bad_pred:
        raise ValueError(f"Invalid predicted classifications: {sorted(bad_pred)}.")

    matrix: dict[str, dict[str, int]] = {e: {p: 0 for p in CLASSES} for e in CLASSES}
    exact = 0
    for e, p in zip(y_true_cls, y_pred_cls):
        matrix[e][p] += 1
        if e == p:
            exact += 1

    tier_stats: dict[str, dict[str, Any]] = {}
    for cls in CLASSES:
        exp_indices = [i for i, v in enumerate(y_true_cls) if v == cls]
        pred_count = sum(1 for v in y_pred_cls if v == cls)
        exact_cls = sum(1 for i in exp_indices if y_pred_cls[i] == cls)
        entry: dict[str, Any] = {
            "expected_count": len(exp_indices),
            "predicted_count": pred_count,
            "exact_match_count": exact_cls,
            "exact_match_rate": _safe_ratio(exact_cls, len(exp_indices)),
        }
        if cls == CLASSIFICATION_HIGH_RISK:
            entry["caught_as_suspicious_or_higher"] = sum(
                1 for i in exp_indices if y_pred_cls[i] in RISKY_CLASSES
            )
            entry["missed_as_genuine"] = sum(
                1 for i in exp_indices if y_pred_cls[i] == CLASSIFICATION_GENUINE
            )
        elif cls == CLASSIFICATION_SUSPICIOUS:
            entry["over_escalated_to_high_risk"] = sum(
                1 for i in exp_indices if y_pred_cls[i] == CLASSIFICATION_HIGH_RISK
            )
            entry["missed_as_genuine"] = sum(
                1 for i in exp_indices if y_pred_cls[i] == CLASSIFICATION_GENUINE
            )
        tier_stats[cls] = entry

    return {
        "total": len(y_true_cls),
        "exact_3class_matches": exact,
        "exact_3class_accuracy": _safe_ratio(exact, len(y_true_cls)),
        "matrix": matrix,
        "tier_stats": tier_stats,
    }


def select_thresholds_from_validation(
    y_val: list[int] | np.ndarray,
    proba_val: list[float] | np.ndarray,
    *,
    score_scale: str,
    split_id: str,
    selection_source: str = "validation_cv",
    min_precision_for_floor: float = 0.70,
    recall_target_for_advisory: float = 0.60,
) -> ThresholdConfig:
    """Select advisory & classification-floor thresholds from VALIDATION predictions ONLY."""
    if selection_source not in {"validation_cv", "validation_split"}:
        raise ValueError(
            "select_thresholds_from_validation requires selection_source of "
            "'validation_cv' or 'validation_split' (never test data)."
        )
    yv = np.asarray(y_val, dtype=int)
    pv = np.asarray(proba_val, dtype=float)
    if len(yv) == 0 or len(np.unique(yv)) < 2:
        raise ValueError("Validation threshold selection requires both classes present.")
    if not np.all(np.isfinite(pv)) or np.any((pv < 0.0) | (pv > 1.0)):
        raise ValueError("Validation probabilities must be finite and within [0, 1].")

    grid = np.round(np.linspace(0.05, 0.95, 91), 2)
    best_floor_thr = 0.50
    best_floor_f1 = -1.0
    fallback_floor_thr = 0.50
    fallback_floor_f1 = -1.0

    adv_candidates: list[tuple[float, float]] = []
    for thr in grid:
        pred = (pv >= thr).astype(int)
        tp = int(((yv == 1) & (pred == 1)).sum())
        fp = int(((yv == 0) & (pred == 1)).sum())
        fn = int(((yv == 1) & (pred == 0)).sum())
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0

        if f1 > fallback_floor_f1:
            fallback_floor_f1 = f1
            fallback_floor_thr = float(thr)
        if prec >= min_precision_for_floor and f1 > best_floor_f1:
            best_floor_f1 = f1
            best_floor_thr = float(thr)
        if rec >= recall_target_for_advisory:
            adv_candidates.append((float(thr), f1))

    floor_thr = best_floor_thr if best_floor_f1 >= 0 else fallback_floor_thr

    # Choose highest threshold meeting recall target (tie-broken by F1) at or below floor.
    eligible_adv = [pair for pair in adv_candidates if pair[0] <= floor_thr]
    if eligible_adv:
        advisory_thr = max(eligible_adv, key=lambda pair: (pair[1], pair[0]))[0]
    else:
        advisory_thr = min(0.50, floor_thr)

    return ThresholdConfig(
        score_scale=score_scale,
        advisory_threshold=round(advisory_thr, 2),
        floor_threshold=round(floor_thr, 2),
        selection_source=selection_source,
        selection_split_id=split_id,
    )


def _serving_hash_for_input(inp: dict[str, Any]) -> str:
    txt = build_combined_text(
        {
            "title": inp.get("job_title") or "",
            "salary_range": inp.get("salary_range") or "",
            "description": inp.get("job_description") or "",
        },
        SERVING_ALIGNED_COLUMNS,
    )
    return text_group_hash(txt)


def validate_benchmark_suite(
    suite_data: dict[str, Any],
    *,
    required_categories: tuple[str, ...] | None = None,
    known_train_hashes: set[str] | None = None,
) -> dict[str, Any]:
    """Run automated QC checks on a benchmark JSON object with clear error messages."""
    cases = suite_data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Benchmark suite must contain a non-empty 'cases' list.")

    quarantined = suite_data.get("uncertain_ambiguous_examples", [])
    quarantined_ids = {
        str(item.get("id")) for item in quarantined if isinstance(item, dict) and item.get("id")
    }

    seen_ids: set[str] = set()
    categories_seen: set[str] = set()
    overlapping_train: list[str] = []

    for idx, case in enumerate(cases):
        cid = case.get("id")
        if not isinstance(cid, str) or not cid.strip():
            raise ValueError(f"Case at index {idx} is missing a non-empty string 'id'.")
        if cid in seen_ids:
            raise ValueError(f"Duplicate benchmark case ID detected: {cid!r}.")
        if cid in quarantined_ids:
            raise ValueError(f"Quarantined ambiguous case {cid!r} leaked into scored 'cases'.")
        if case.get("review_status") == "uncertain_needs_human_review":
            raise ValueError(
                f"Case {cid!r} has review_status='uncertain_needs_human_review' inside scored 'cases'."
            )
        seen_ids.add(cid)

        cat = case.get("category")
        if not isinstance(cat, str) or not cat.strip():
            raise ValueError(f"Case {cid!r} is missing a valid 'category'.")
        categories_seen.add(cat)

        exp_cls = case.get("expected_classification")
        if exp_cls not in CLASSES:
            raise ValueError(
                f"Case {cid!r} has missing or invalid expected_classification: {exp_cls!r}."
            )
        if "expected_label" in case:
            exp_lbl = case["expected_label"]
            if exp_lbl not in (0, 1):
                raise ValueError(f"Case {cid!r} has missing or invalid expected_label: {exp_lbl!r}.")
            if exp_lbl == 0 and exp_cls != CLASSIFICATION_GENUINE:
                raise ValueError(f"Case {cid!r} label/classification mismatch: 0 vs {exp_cls!r}.")
            if exp_lbl == 1 and exp_cls not in RISKY_CLASSES:
                raise ValueError(f"Case {cid!r} label/classification mismatch: 1 vs {exp_cls!r}.")

        inp = case.get("input")
        if not isinstance(inp, dict):
            raise ValueError(f"Case {cid!r} is missing an 'input' dict.")
        validated, err = validate_analysis_payload(inp)
        if err or validated is None:
            raise ValueError(f"Case {cid!r} failed payload validation: {err}")

        if known_train_hashes is not None:
            h = _serving_hash_for_input(validated)
            if h in known_train_hashes:
                overlapping_train.append(cid)

    if overlapping_train:
        raise ValueError(
            f"Train/evaluation group overlap detected for case IDs: {overlapping_train}."
        )

    if required_categories:
        missing = [c for c in required_categories if c not in categories_seen]
        if missing:
            raise ValueError(f"Benchmark suite is missing required categories: {missing}.")

    return {
        "scored_count": len(cases),
        "quarantined_excluded_count": len(quarantined),
        "categories_present": sorted(categories_seen),
        "train_overlap_checked": known_train_hashes is not None,
    }


@dataclass(frozen=True)
class EvaluationAdapter:
    """Unified adapter wrapping rules-only, ML-only, or hybrid evaluation."""

    name: str
    mode: str
    model_version: str | None
    threshold_config: ThresholdConfig
    predictor: PredictorFn | None = None

    def __post_init__(self) -> None:
        if self.mode not in VALID_ADAPTER_MODES:
            raise ValueError(
                f"Invalid adapter mode {self.mode!r}; expected one of {sorted(VALID_ADAPTER_MODES)}."
            )
        if self.mode in {"ml-only", "hybrid"} and self.predictor is None:
            raise ValueError(f"Adapter mode {self.mode!r} requires a predictor function.")


def evaluate_benchmark_suite(
    adapter: EvaluationAdapter,
    suite_data: dict[str, Any],
    *,
    benchmark_kind: str,
    required_categories: tuple[str, ...] | None = None,
    known_train_hashes: set[str] | None = None,
) -> dict[str, Any]:
    """Evaluate an adapter against one isolated benchmark suite."""
    if benchmark_kind not in VALID_BENCHMARK_KINDS:
        raise ValueError(
            f"Invalid benchmark_kind {benchmark_kind!r}; expected one of {sorted(VALID_BENCHMARK_KINDS)}."
        )
    qc = validate_benchmark_suite(
        suite_data,
        required_categories=required_categories,
        known_train_hashes=known_train_hashes,
    )

    records: list[dict[str, Any]] = []
    y_true_bin: list[int] = []
    y_pred_bin: list[int] = []
    y_true_cls: list[str] = []
    y_pred_cls: list[str] = []
    ml_y_true: list[int] = []
    ml_y_pred: list[int] = []
    ml_y_proba: list[float] = []

    for case in suite_data["cases"]:
        validated, err = validate_analysis_payload(case["input"])
        assert err is None and validated is not None

        rules_res = analyze_job_posting(validated)
        final_res: dict[str, Any] = {
            **rules_res,
            "ml_probability": None,
            "analysis_engine": ANALYSIS_ENGINE_RULES,
            "model_version": None,
        }
        ml_prob: float | None = None
        ml_score: int | None = None
        ml_skip: str | None = None

        if adapter.mode in {"ml-only", "hybrid"} and adapter.predictor is not None:
            if validated["source_type"] == SOURCE_TYPE_TEXT:
                raw_prob, reason, top_terms = adapter.predictor(validated)
                if raw_prob is not None:
                    if not math.isfinite(raw_prob) or not (0.0 <= raw_prob <= 1.0):
                        raise ValueError(
                            f"Adapter {adapter.name!r} returned invalid probability {raw_prob!r} for {case['id']}."
                        )
                    ml_prob = round(float(raw_prob), 4)
                    ml_score = map_probability_to_risk_score(ml_prob, adapter.threshold_config)
                    if adapter.mode == "ml-only":
                        if ml_prob >= adapter.threshold_config.floor_threshold:
                            ml_cls = CLASSIFICATION_SUSPICIOUS
                        else:
                            ml_cls = CLASSIFICATION_GENUINE
                        final_res = {
                            **rules_res,
                            "risk_score": ml_score,
                            "classification": ml_cls,
                            "ml_probability": ml_prob,
                            "analysis_engine": "ml-only",
                            "model_version": adapter.model_version,
                        }
                    else:
                        final_res = _combine_hybrid_result(
                            rules_result=rules_res,
                            ml_prob=ml_prob,
                            ml_score=ml_score,
                            model_version=adapter.model_version,
                            advisory_threshold=adapter.threshold_config.advisory_threshold,
                            top_terms=top_terms,
                            floor_threshold=adapter.threshold_config.floor_threshold,
                        )
                else:
                    ml_skip = reason or "ml_skipped"
            else:
                ml_skip = "url_mode_rules_only"

        pred_cls = final_res["classification"]
        if pred_cls not in CLASSES:
            raise ValueError(
                f"Adapter {adapter.name!r} produced invalid classification {pred_cls!r} for {case['id']}."
            )
        exp_cls = case["expected_classification"]
        exp_bin = 1 if exp_cls in RISKY_CLASSES else 0
        pred_bin = 1 if pred_cls in RISKY_CLASSES else 0

        y_true_bin.append(exp_bin)
        y_pred_bin.append(pred_bin)
        y_true_cls.append(exp_cls)
        y_pred_cls.append(pred_cls)

        if ml_prob is not None:
            ml_y_true.append(exp_bin)
            ml_y_pred.append(1 if ml_prob >= adapter.threshold_config.floor_threshold else 0)
            ml_y_proba.append(ml_prob)

        records.append(
            {
                "id": case["id"],
                "category": case["category"],
                "source_type": validated["source_type"],
                "expected_label": exp_bin,
                "expected_classification": exp_cls,
                "predicted_classification": pred_cls,
                "predicted_label": pred_bin,
                "binary_match": exp_bin == pred_bin,
                "exact_3class_match": exp_cls == pred_cls,
                "risk_score": int(final_res["risk_score"]),
                "rules_score": int(rules_res["risk_score"]),
                "ml_probability": ml_prob,
                "ml_score": ml_score,
                "ml_skip_reason": ml_skip,
                "analysis_engine": final_res.get("analysis_engine", ANALYSIS_ENGINE_RULES),
            }
        )

    binary = compute_binary_metrics(y_true_bin, y_pred_bin)
    ml_metrics = (
        compute_binary_metrics(ml_y_true, ml_y_pred, ml_y_proba) if ml_y_proba else None
    )
    multiclass = compute_multiclass_metrics(y_true_cls, y_pred_cls)

    # Category-level diagnostics including exact FP / FN case IDs
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        grouped[rec["category"]].append(rec)

    ordered_cats = list(suite_data.get("categories") or sorted(grouped))
    category_diagnostics: list[dict[str, Any]] = []
    for cat in ordered_cats:
        items = grouped.get(cat, [])
        if not items:
            continue
        cb = compute_binary_metrics(
            [r["expected_label"] for r in items],
            [r["predicted_label"] for r in items],
        )
        cat_ml = [r["ml_score"] for r in items if r["ml_score"] is not None]
        category_diagnostics.append(
            {
                "category": cat,
                "total": len(items),
                "genuine_count": sum(1 for r in items if r["expected_label"] == 0),
                "scam_count": sum(1 for r in items if r["expected_label"] == 1),
                "exact_3class_matches": sum(1 for r in items if r["exact_3class_match"]),
                "binary_metrics": cb,
                "fp_case_ids": [
                    r["id"] for r in items if r["expected_label"] == 0 and r["predicted_label"] == 1
                ],
                "fn_case_ids": [
                    r["id"] for r in items if r["expected_label"] == 1 and r["predicted_label"] == 0
                ],
                "avg_risk_score": round(sum(r["risk_score"] for r in items) / len(items), 1),
                "avg_rules_score": round(sum(r["rules_score"] for r in items) / len(items), 1),
                "avg_ml_score": round(sum(cat_ml) / len(cat_ml), 1) if cat_ml else None,
            }
        )

    return {
        "benchmark_name": suite_data.get("benchmark_name", benchmark_kind),
        "benchmark_kind": benchmark_kind,
        "is_synthetic_diagnostic": benchmark_kind in SYNTHETIC_BENCHMARK_KINDS,
        "disclaimer": (
            "Synthetic diagnostic benchmark — MUST NOT be described as real-world accuracy."
            if benchmark_kind in SYNTHETIC_BENCHMARK_KINDS
            else "Non-synthetic evaluation split."
        ),
        "adapter": {
            "name": adapter.name,
            "mode": adapter.mode,
            "model_version": adapter.model_version,
            "threshold_config": {
                "score_scale": adapter.threshold_config.score_scale,
                "advisory_threshold": adapter.threshold_config.advisory_threshold,
                "floor_threshold": adapter.threshold_config.floor_threshold,
                "selection_source": adapter.threshold_config.selection_source,
                "selection_split_id": adapter.threshold_config.selection_split_id,
            },
        },
        "qc": qc,
        "engine_counts": dict(Counter(r["analysis_engine"] for r in records)),
        "binary_metrics": binary,
        "ml_only_probability_metrics": ml_metrics,
        "multiclass_metrics": multiclass,
        "fp_case_ids": [
            r["id"] for r in records if r["expected_label"] == 0 and r["predicted_label"] == 1
        ],
        "fn_case_ids": [
            r["id"] for r in records if r["expected_label"] == 1 and r["predicted_label"] == 0
        ],
        "category_diagnostics": category_diagnostics,
        "case_results": records,
    }


def combine_benchmark_reports(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Safely refuse combining metrics across distinct benchmark kinds."""
    if not reports:
        raise ValueError("No reports supplied.")
    kinds = {r.get("benchmark_kind") for r in reports}
    if len(kinds) > 1:
        raise ValueError(
            f"Cannot combine metrics across distinct benchmark kinds: {sorted(str(k) for k in kinds)}. "
            "Report EMSCAD CV, Phase 6B synthetic, Phase 6F synthetic, and real-world suites separately."
        )
    return {
        "benchmark_kind": next(iter(kinds)),
        "reports_count": len(reports),
        "adapters": [r["adapter"]["name"] for r in reports],
    }


def make_v1_hybrid_adapter(app: Any) -> EvaluationAdapter:
    """Wrap the untouched production V1 ML inference + rules engine."""
    def _predict_v1(validated: dict[str, Any]) -> tuple[float | None, str | None, list[str]]:
        pred = predict_job_scam(
            validated["job_title"],
            validated["salary_range"],
            validated["job_description"],
            app=app,
        )
        if not pred.ok or pred.ml_probability is None:
            return None, pred.reason, []
        return pred.ml_probability, None, list(pred.top_terms)

    return EvaluationAdapter(
        name="v1_hybrid_emscad_lr",
        mode="hybrid",
        model_version="emscad-tfidf-v1.0",
        threshold_config=ThresholdConfig(
            score_scale="raw",
            advisory_threshold=float(app.config.get("ML_THRESHOLD", 0.50)),
            floor_threshold=0.69,
            selection_source="validation_split",
            selection_split_id="emscad_v1_val_f1_optimal",
        ),
        predictor=_predict_v1,
    )


def _render_md(summary: dict[str, Any]) -> str:
    lines = [
        "# JobShield AI — Phase 6G Unified Evaluation Harness Summary",
        "",
        f"> **Generated:** `{summary['generated_at']}`  ",
        "> **Scope:** Evaluation infrastructure only. V1 production code, artifacts, thresholds, and weights remain **unchanged**.",
        "> **Benchmark Separation:** EMSCAD Group-CV, Phase 6B synthetic, and Phase 6F synthetic results are reported **strictly separately** and are **never** combined into a single accuracy number.",
        "",
        "---",
        "",
        "## 1. Separate Suite Overview (Untouched V1 Hybrid Pipeline)",
        "",
        "| Suite | Kind | Synthetic? | Total | Acc | Prec | Rec | F1 | Spec | FPR | FNR | Exact 3-Class | FP IDs | FN IDs |",
        "| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for key in ("phase6b_synthetic", "phase6f_modern_synthetic"):
        r = summary["suites"][key]
        b = r["binary_metrics"]
        m = r["multiclass_metrics"]
        fps = ", ".join(r["fp_case_ids"]) or "none"
        fns = ", ".join(r["fn_case_ids"]) or "none"
        lines.append(
            f"| `{r['benchmark_name']}` | `{r['benchmark_kind']}` | `{r['is_synthetic_diagnostic']}` "
            f"| {b['total']} | {b['accuracy']} | {b['precision']} | {b['recall']} | {b['f1']} "
            f"| {b['specificity']} | {b['fpr']} | {b['fnr']} "
            f"| `{m['exact_3class_matches']}/{m['total']}` | {fps} | {fns} |"
        )

    cv = summary["emscad_group_cv_reference"]
    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. EMSCAD Dual-Gate 5-Fold Group-CV Reference *(from Phase 6D-2, separate)*",
            "",
            f"- **Source:** `{cv['source_file']}` (`{cv['n_splits']}` folds, `100` fraud/fold, `dual_gate_grouped`)",
            f"- **V1 `lr_balanced_raw_0.50`:** PR-AUC `{cv['raw_0_50']['pr_auc']['mean']}±{cv['raw_0_50']['pr_auc']['std']}`, ROC-AUC `{cv['raw_0_50']['roc_auc']['mean']}±{cv['raw_0_50']['roc_auc']['std']}`, F1 `{cv['raw_0_50']['f1']['mean']}±{cv['raw_0_50']['f1']['std']}`, ECE-10 `{cv['raw_0_50']['ece_10bin']['mean']}`",
            f"- **Candidate B `lr_balanced_sigmoid_0.50`:** PR-AUC `{cv['sigmoid_0_50']['pr_auc']['mean']}±{cv['sigmoid_0_50']['pr_auc']['std']}`, ROC-AUC `{cv['sigmoid_0_50']['roc_auc']['mean']}±{cv['sigmoid_0_50']['roc_auc']['std']}`, Brier `{cv['sigmoid_0_50']['brier']['mean']}`, LogLoss `{cv['sigmoid_0_50']['log_loss']['mean']}`, ECE-10 `{cv['sigmoid_0_50']['ece_10bin']['mean']}`",
            "",
            "---",
            "",
            "## 3. Phase 6F Category Diagnostics *(Synthetic — Quarantined 3 Cases Excluded)*",
            "",
            "| Category | Total | Genuine | Scam | Exact 3-Class | FP IDs | FN IDs | Avg Risk | Avg Rules | Avg ML |",
            "| --- | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |",
        ]
    )
    for c in summary["suites"]["phase6f_modern_synthetic"]["category_diagnostics"]:
        fps = ", ".join(c["fp_case_ids"]) or "—"
        fns = ", ".join(c["fn_case_ids"]) or "—"
        ml_s = str(c["avg_ml_score"]) if c["avg_ml_score"] is not None else "n/a"
        lines.append(
            f"| `{c['category']}` | {c['total']} | {c['genuine_count']} | {c['scam_count']} "
            f"| {c['exact_3class_matches']}/{c['total']} | {fps} | {fns} "
            f"| {c['avg_risk_score']} | {c['avg_rules_score']} | {ml_s} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Phase 6G unified evaluation harness.")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD_OUT)
    args = parser.parse_args()

    reset_ml_cache()
    app = create_app("testing")
    app.config["MONGO_ENABLED"] = False
    app.config["ML_ENABLED"] = True
    app.config["ML_MODEL_PATH"] = BaseConfig.ML_MODEL_PATH
    app.config["ML_METADATA_PATH"] = BaseConfig.ML_METADATA_PATH
    app.config["ML_THRESHOLD"] = BaseConfig.ML_THRESHOLD

    v1_adapter = make_v1_hybrid_adapter(app)
    p6b_data = json.loads(PHASE6B_CASES_PATH.read_text(encoding="utf-8"))
    p6f_data = json.loads(PHASE6F_CASES_PATH.read_text(encoding="utf-8"))
    p6f_required = tuple(p6f_data.get("categories", []))

    res_p6b = evaluate_benchmark_suite(
        v1_adapter, p6b_data, benchmark_kind="phase6b_synthetic"
    )
    res_p6f = evaluate_benchmark_suite(
        v1_adapter,
        p6f_data,
        benchmark_kind="phase6f_modern_synthetic",
        required_categories=p6f_required,
    )

    gcv_raw = json.loads(GROUP_CV_REPORT_PATH.read_text(encoding="utf-8"))
    cv_dual = gcv_raw["cv_dual_gate_grouped"]

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "milestone": "Phase 6G",
        "suites": {
            "phase6b_synthetic": res_p6b,
            "phase6f_modern_synthetic": res_p6f,
        },
        "emscad_group_cv_reference": {
            "benchmark_kind": "emscad_grouped_cv",
            "source_file": GROUP_CV_REPORT_PATH.name,
            "n_splits": cv_dual["n_splits"],
            "raw_0_50": cv_dual["models"]["lr_balanced_raw_0.50"],
            "sigmoid_0_50": cv_dual["models"]["lr_balanced_sigmoid_0.50"],
        },
        "notes": [
            "Suites are strictly separated and never merged into a single accuracy figure.",
            "Phase 6B and Phase 6F benchmarks are synthetic diagnostics only.",
            "Three quarantined ambiguous Phase 6F cases remain strictly excluded from scored metrics.",
        ],
    }

    args.json_out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    args.md_out.write_text(_render_md(summary), encoding="utf-8")
    print(f"HARNESS_DONE -> {args.json_out} & {args.md_out}")
    print(f"  Phase 6B (synthetic): Acc={res_p6b['binary_metrics']['accuracy']} F1={res_p6b['binary_metrics']['f1']} FP={res_p6b['fp_case_ids']} FN={res_p6b['fn_case_ids']}")
    print(f"  Phase 6F (synthetic): Acc={res_p6f['binary_metrics']['accuracy']} F1={res_p6f['binary_metrics']['f1']} FP={res_p6f['fp_case_ids']} FN={res_p6f['fn_case_ids']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
