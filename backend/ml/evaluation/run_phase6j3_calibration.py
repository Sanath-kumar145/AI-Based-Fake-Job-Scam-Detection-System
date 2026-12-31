r"""Phase 6J-3 — Negation Candidate Calibration & Threshold Evaluation.

Evaluates Platt/sigmoid calibration and validation-only threshold selection for
the Phase 6J-2 selected experimental candidate `exp04_negation_w12_m2_c2_bal_40k`
against the existing Phase 6H-2 V2 raw and sigmoid-calibrated shadow baselines.

Strict isolation:
  - Production V1 artifacts and `ml_service.py` are NEVER modified.
  - Phase 6H-2 `v2_shadow/` artifacts are read-only and NEVER overwritten.
  - Held-out `test` split (`1,572` rows) is untouched until calibration,
    threshold selection, error analysis, and candidate decision are finalized.
  - Experimental artifacts are saved strictly under
    `backend/ml/artifacts/phase6j3/` (gitignored).

Run from backend/:
    .\venv\Scripts\python.exe -m ml.evaluation.run_phase6j3_calibration
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedGroupKFold

from ml.evaluation.evaluate_group_cv import _expected_calibration_error
from ml.evaluation.run_phase6j2_ablation import (
    EXPERIMENT_MATRIX,
    _measure_inference_latency,
    build_estimator,
    normalize_negation_text,
)
from ml.training.prepare_v2_dataset import (
    CANDIDATE_CSV_PATH,
    DATASET_VERSION,
    SPLIT_METADATA_PATH,
    compute_sha256,
)
from ml.training.train import ARTIFACTS_DIR, RANDOM_STATE
from ml.training.train_v2_shadow import (
    RAW_ARTIFACT_PATH,
    SIG_ARTIFACT_PATH,
    build_verified_inner_splits,
)

PHASE6J3_ARTIFACTS_DIR = ARTIFACTS_DIR / "phase6j3"
NEG_RAW_ARTIFACT_PATH = PHASE6J3_ARTIFACTS_DIR / "neg40k_raw_lr_v1.0.0.joblib"
NEG_SIG_ARTIFACT_PATH = PHASE6J3_ARTIFACTS_DIR / "neg40k_sigmoid_lr_v1.0.0.joblib"
RAW_RESULTS_PATH = PHASE6J3_ARTIFACTS_DIR / "phase6j3_results_raw.json"

PHASE6J2_REPORT_PATH = Path(__file__).resolve().parent.parent / "reports" / "phase6j2_ablation_report.json"
REPORT_JSON_PATH = Path(__file__).resolve().parent.parent / "reports" / "phase6j3_calibration_report.json"
REPORT_MD_PATH = Path(__file__).resolve().parent.parent / "reports" / "phase6j3_calibration_report.md"

_ADMIN_RE = re.compile(r"\b(?:administrative|admin|data\s+entry|clerical|office\s+assistant)\b", re.IGNORECASE)
_REMOTE_RE = re.compile(r"\b(?:remote|work\s+from\s+home|telecommute|home\s+based)\b", re.IGNORECASE)
_NEG_MIXED_RE = re.compile(
    r"\b(?:no|not|never|without|cannot)\b[^.]{0,60}\b(?:fee|fees|pay|payment|deposit|charge|cost|required|experience)\b",
    re.IGNORECASE,
)

N_INNER_CAL_FOLDS = 4


def _assert_phase6j3_path(target: Path) -> None:
    resolved = target.resolve()
    if PHASE6J3_ARTIFACTS_DIR.resolve() not in resolved.parents:
        raise RuntimeError(f"Refusing to write outside phase6j3/: {resolved}")


def _reliability_bins(y_true: np.ndarray, proba: np.ndarray, n_bins: int = 10) -> list[dict[str, Any]]:
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins: list[dict[str, Any]] = []
    for idx in range(n_bins):
        lo, hi = float(edges[idx]), float(edges[idx + 1])
        mask = (proba >= lo) & (proba <= hi) if idx == n_bins - 1 else (proba >= lo) & (proba < hi)
        cnt = int(mask.sum())
        bins.append(
            {
                "bin_lo": round(lo, 2),
                "bin_hi": round(hi, 2),
                "count": cnt,
                "mean_pred": round(float(proba[mask].mean()), 4) if cnt else None,
                "empirical_rate": round(float(y_true[mask].mean()), 4) if cnt else None,
            }
        )
    return bins


def _full_metrics(y_true: np.ndarray, proba: np.ndarray, threshold: float) -> dict[str, Any]:
    pred = (proba >= threshold).astype(int)
    p_clip = np.clip(proba, 1e-6, 1.0 - 1e-6)
    tp = int(((y_true == 1) & (pred == 1)).sum())
    fp = int(((y_true == 0) & (pred == 1)).sum())
    fn = int(((y_true == 1) & (pred == 0)).sum())
    tn = int(((y_true == 0) & (pred == 0)).sum())
    return {
        "threshold": round(float(threshold), 2),
        "precision": round(float(precision_score(y_true, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, pred, zero_division=0)), 4),
        "pr_auc": round(float(average_precision_score(y_true, proba)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, proba)), 4),
        "brier": round(float(brier_score_loss(y_true, proba)), 4),
        "log_loss": round(float(log_loss(y_true, p_clip, labels=[0, 1])), 4),
        "ece_10bin": round(float(_expected_calibration_error(y_true, proba, n_bins=10)), 4),
        "mean_pred_prob": round(float(proba.mean()), 4),
        "fraud_prevalence": round(float(y_true.mean()), 4),
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
        "fpr": round(fp / (fp + tn), 4) if (fp + tn) else 0.0,
        "fnr": round(fn / (fn + tp), 4) if (fn + tp) else 0.0,
        "reliability_bins": _reliability_bins(y_true, proba, n_bins=10),
    }


def select_validation_thresholds(
    y_val: np.ndarray, proba_val: np.ndarray
) -> dict[str, dict[str, Any]]:
    """Select 3 distinct operating points strictly on validation data."""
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
                "fp": fp,
                "fn": fn,
            }
        )

    # 1. Balanced P/R (max F1 with smallest |P - R| tiebreak)
    bal_pt = max(rows, key=lambda r: (r["f1"], -abs(r["precision"] - r["recall"])))

    # 2. Higher recall with acceptable precision (>= 0.60)
    hi_rec_pool = [r for r in rows if r["precision"] >= 0.60]
    hi_rec_pt = (
        max(hi_rec_pool, key=lambda r: (r["recall"], r["precision"], r["f1"]))
        if hi_rec_pool
        else max(rows, key=lambda r: (r["recall"], r["precision"]))
    )

    # 3. Higher precision with acceptable recall (>= 0.45, fallback max precision)
    hi_prec_pool = [r for r in rows if r["precision"] >= 0.85 and r["recall"] >= 0.45]
    if not hi_prec_pool:
        hi_prec_pool = [r for r in rows if r["precision"] >= 0.85]
    hi_prec_pt = (
        max(hi_prec_pool, key=lambda r: (r["f1"], r["recall"]))
        if hi_prec_pool
        else max(rows, key=lambda r: (r["precision"], r["recall"]))
    )

    return {
        "balanced_f1": bal_pt,
        "higher_recall_prec_ge_060": hi_rec_pt,
        "higher_precision_ge_085": hi_prec_pt,
    }


def _profile_validation_errors(
    val_df: pd.DataFrame, proba_val: np.ndarray, threshold: float
) -> dict[str, Any]:
    y_val = val_df["fraudulent"].astype(int).to_numpy()
    pred_val = (proba_val >= threshold).astype(int)
    fp_mask = (y_val == 0) & (pred_val == 1)
    fn_mask = (y_val == 1) & (pred_val == 0)

    def _stats(mask: np.ndarray) -> dict[str, Any]:
        sub = val_df.loc[mask]
        texts = sub["serving_text"].fillna("").astype(str).tolist()
        return {
            "count": int(mask.sum()),
            "admin_data_entry": sum(1 for t in texts if _ADMIN_RE.search(t)),
            "remote_work": sum(1 for t in texts if _REMOTE_RE.search(t)),
            "has_salary": int(sub["salary_range"].fillna("").astype(str).str.strip().ne("").sum()),
            "long_desc_gt_1500": sum(1 for t in texts if len(t) > 1500),
            "negation_mixed_clause": sum(1 for t in texts if _NEG_MIXED_RE.search(t)),
            "label_conflict": int(sub["label_conflict_flag"].astype(str).str.lower().eq("true").sum()),
        }

    def _samples(mask: np.ndarray, highest_prob: bool) -> list[dict[str, Any]]:
        idxs = np.where(mask)[0]
        ordered = sorted(idxs.tolist(), key=lambda i: float(proba_val[i]), reverse=highest_prob)[:5]
        out: list[dict[str, Any]] = []
        for i in ordered:
            row = val_df.iloc[i]
            txt = str(row["serving_text"])
            out.append(
                {
                    "record_id": str(row["record_id"]),
                    "dual_gate_group_id": str(row["dual_gate_group_id"]),
                    "true_label": int(y_val[i]),
                    "pred_prob": round(float(proba_val[i]), 4),
                    "serving_text_chars": len(txt),
                    "is_admin": bool(_ADMIN_RE.search(txt)),
                    "is_remote": bool(_REMOTE_RE.search(txt)),
                    "has_salary": bool(str(row["salary_range"]).strip()),
                    "has_negation_clause": bool(_NEG_MIXED_RE.search(txt)),
                }
            )
        return out

    return {
        "threshold_used": round(float(threshold), 2),
        "fp_profile": _stats(fp_mask),
        "fn_profile": _stats(fn_mask),
        "top_fp_anonymized": _samples(fp_mask, highest_prob=True),
        "top_fn_anonymized": _samples(fn_mask, highest_prob=False),
    }


def _cv_eval_calibrated_pair(
    spec_raw: Any,
    X_tv: np.ndarray,
    y_tv: np.ndarray,
    g_tv: np.ndarray,
    folds: list[tuple[np.ndarray, np.ndarray]],
) -> dict[str, Any]:
    raw_ms: list[dict[str, Any]] = []
    sig_ms: list[dict[str, Any]] = []
    t0 = time.perf_counter()
    for itr, iva in folds:
        est_raw = build_estimator(spec_raw)
        est_raw.fit(X_tv[itr], y_tv[itr])
        raw_ms.append(_full_metrics(y_tv[iva], est_raw.predict_proba(X_tv[iva])[:, 1], 0.50))

        inner = build_verified_inner_splits(X_tv[itr], y_tv[itr], g_tv[itr], n_splits=N_INNER_CAL_FOLDS)
        cal = CalibratedClassifierCV(
            estimator=build_estimator(spec_raw),
            method="sigmoid",
            cv=inner,
        )
        cal.fit(X_tv[itr], y_tv[itr])
        sig_ms.append(_full_metrics(y_tv[iva], cal.predict_proba(X_tv[iva])[:, 1], 0.50))

    elapsed = round(time.perf_counter() - t0, 2)

    def _agg(ms: list[dict[str, Any]]) -> dict[str, Any]:
        keys = ("precision", "recall", "f1", "pr_auc", "roc_auc", "brier", "log_loss", "ece_10bin", "mean_pred_prob")
        out: dict[str, Any] = {"n_folds": len(ms), "threshold_fixed": 0.50}
        for k in keys:
            vals = np.array([m[k] for m in ms], dtype=np.float64)
            out[f"{k}_mean"] = round(float(vals.mean()), 4)
            out[f"{k}_std"] = round(float(vals.std(ddof=0)), 4)
        out["fp_sum"] = int(sum(m["fp"] for m in ms))
        out["fn_sum"] = int(sum(m["fn"] for m in ms))
        return out

    return {
        "total_cv_seconds": elapsed,
        "neg40k_raw": _agg(raw_ms),
        "neg40k_sigmoid": _agg(sig_ms),
    }


def _make_decision(
    val_metrics: dict[str, dict[str, Any]],
    cv_neg: dict[str, Any],
    j2_baselines: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    sig_neg_val = val_metrics["neg40k_sigmoid_balanced"]
    sig_base_val = val_metrics["baseline_v2_sigmoid_ref_038"]
    raw_neg_cv = cv_neg["neg40k_raw"]
    sig_neg_cv = cv_neg["neg40k_sigmoid"]
    sig_base_cv = j2_baselines["exp02_baseline_existing_sigmoid"]

    improves_reliability = (
        sig_neg_val["ece_10bin"] < val_metrics["neg40k_raw_ref_066"]["ece_10bin"]
        and sig_neg_val["brier"] < val_metrics["neg40k_raw_ref_066"]["brier"]
        and sig_neg_val["log_loss"] < val_metrics["neg40k_raw_ref_066"]["log_loss"]
    )
    beats_sig_baseline_cv = (
        sig_neg_cv["pr_auc_mean"] >= sig_base_cv["pr_auc_mean"] + 0.005
        and sig_neg_cv["ece_10bin_mean"] <= sig_base_cv["ece_10bin_mean"] + 0.005
    )

    decision = (
        "PROMOTE_TO_OFFLINE_SHADOW_CANDIDATE"
        if (improves_reliability and beats_sig_baseline_cv)
        else "RETAIN_EXISTING_V2_CANDIDATES"
    )
    return {
        "decision": decision,
        "candidate_activated_in_production": False,
        "improves_probability_reliability_over_raw": improves_reliability,
        "neg40k_sigmoid_beats_v2_sigmoid_baseline_cv": beats_sig_baseline_cv,
        "cv_pr_auc_delta_vs_v2_sigmoid_baseline": round(
            sig_neg_cv["pr_auc_mean"] - sig_base_cv["pr_auc_mean"], 4
        ),
        "cv_ece_delta_vs_v2_sigmoid_baseline": round(
            sig_neg_cv["ece_10bin_mean"] - sig_base_cv["ece_10bin_mean"], 4
        ),
        "cv_raw_vs_sigmoid_ece_drop": round(
            raw_neg_cv["ece_10bin_mean"] - sig_neg_cv["ece_10bin_mean"], 4
        ),
        "rationale": (
            f"Platt sigmoid calibration reduces ECE-10 from {raw_neg_cv['ece_10bin_mean']:.4f} "
            f"to {sig_neg_cv['ece_10bin_mean']:.4f} (CV) and Brier from "
            f"{val_metrics['neg40k_raw_ref_066']['brier']:.4f} to {sig_neg_val['brier']:.4f} (val). "
            f"Compared to baseline V2 sigmoid CV PR-AUC ({sig_base_cv['pr_auc_mean']:.4f}), "
            f"neg40k_sigmoid achieved {sig_neg_cv['pr_auc_mean']:.4f} "
            f"(delta={sig_neg_cv['pr_auc_mean'] - sig_base_cv['pr_auc_mean']:+.4f}). "
            + (
                "Recommended as an offline shadow candidate pending independent modern data (NOT activated)."
                if decision == "PROMOTE_TO_OFFLINE_SHADOW_CANDIDATE"
                else "Difference vs existing V2 sigmoid baseline is below the +0.005 CV PR-AUC gate; retain existing V2 candidates without activation."
            )
        ),
    }


def _render_md(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 6J-3 — Negation Candidate Calibration & Threshold Evaluation Report",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        f"- **Candidate:** `exp04_negation_w12_m2_c2_bal_40k` (raw & Platt sigmoid-calibrated)",
        f"- **Dataset:** `{report['dataset']['version']}` (`sha256={report['dataset']['candidate_csv_sha256']}`)",
        f"- **Random State:** `{report['random_state']}` | **Inner Calibration Folds:** `{N_INNER_CAL_FOLDS}` (group-disjoint `StratifiedGroupKFold`)",
        f"- **Phase 6J-2 Reproducibility Match:** `{report['reproducibility_check']['exact_match']}`",
        "- **Test Set Isolation:** Held-out `test` split (`1,572` rows) was untouched until calibration, threshold selection, error analysis, and candidate decision were completed.",
        "- **Production Status:** Active V1 model and Phase 6H-2 shadow artifacts **unchanged**. Zero candidates activated.",
        "",
        "---",
        "",
        "## 1. 5-Fold `dual_gate_grouped` CV (`train ∪ validation`, `n=9,433`)",
        "",
        "| Model | PR-AUC | ROC-AUC | F1@0.50 | Brier | LogLoss | ECE-10 | Mean Pred | FP / FN |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    cv_rows = [
        ("baseline_v2_raw (6J-2 ref)", report["phase6j2_cv_baselines"]["exp01_baseline_existing_w12_m2_c2_bal"]),
        ("baseline_v2_sigmoid (6J-2 ref)", report["phase6j2_cv_baselines"]["exp02_baseline_existing_sigmoid"]),
        ("neg40k_raw", report["cv_train_val"]["neg40k_raw"]),
        ("neg40k_sigmoid", report["cv_train_val"]["neg40k_sigmoid"]),
    ]
    for name, m in cv_rows:
        lines.append(
            f"| `{name}` | {m['pr_auc_mean']:.4f}±{m['pr_auc_std']:.4f} | {m['roc_auc_mean']:.4f} | "
            f"{m['f1_mean']:.4f} | {m['brier_mean']:.4f} | {m['log_loss_mean']:.4f} | "
            f"{m['ece_10bin_mean']:.4f} | {m.get('mean_pred_prob_mean', 'n/r')} | {m['fp_sum']} / {m['fn_sum']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. Validation-Only Threshold Selection (`n_val=1,572`)",
            "",
            "| Model | Objective | Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Mean Pred | Prev | FP / FN |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for key, m in report["validation_evaluations"].items():
        lines.append(
            f"| `{key}` | — | `{m['threshold']:.2f}` | {m['precision']:.4f} | {m['recall']:.4f} | "
            f"{m['f1']:.4f} | {m['pr_auc']:.4f} | {m['roc_auc']:.4f} | {m['brier']:.4f} | "
            f"{m['log_loss']:.4f} | {m['ece_10bin']:.4f} | {m['mean_pred_prob']:.4f} | "
            f"{m['fraud_prevalence']:.4f} | {m['fp']} / {m['fn']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Reliability Table — `neg40k_raw` vs. `neg40k_sigmoid` (Validation)",
            "",
            "| Bin | Raw Count | Raw Mean Pred | Raw Emp Rate | Sigmoid Count | Sigmoid Mean Pred | Sigmoid Emp Rate |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    rb_raw = report["validation_evaluations"]["neg40k_raw_ref_066"]["reliability_bins"]
    rb_sig = report["validation_evaluations"]["neg40k_sigmoid_balanced"]["reliability_bins"]
    for a, b in zip(rb_raw, rb_sig):
        rm = f"{a['mean_pred']:.4f}" if a["mean_pred"] is not None else "—"
        re_ = f"{a['empirical_rate']:.4f}" if a["empirical_rate"] is not None else "—"
        sm = f"{b['mean_pred']:.4f}" if b["mean_pred"] is not None else "—"
        se = f"{b['empirical_rate']:.4f}" if b["empirical_rate"] is not None else "—"
        lines.append(
            f"| `[{a['bin_lo']:.1f}, {a['bin_hi']:.1f}]` | {a['count']} | {rm} | {re_} | {b['count']} | {sm} | {se} |"
        )

    lat = report["inference_latency_ms"]
    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Warm Single-Case CPU Latency",
            "",
            "| Model | Samples | p50 (ms) | p95 (ms) | Mean (ms) |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for k, lv in lat.items():
        lines.append(f"| `{k}` | {lv['samples']} | {lv['p50_ms']:.3f} | {lv['p95_ms']:.3f} | {lv['mean_ms']:.3f} |")

    dec = report["candidate_decision"]
    lines.extend(
        [
            "",
            "---",
            "",
            "## 5. Candidate Decision (Finalized Before Held-Out Test Evaluation)",
            "",
            f"- **Decision:** **`{dec['decision']}`**",
            f"- **Improves probability reliability over raw?** `{dec['improves_probability_reliability_over_raw']}`",
            f"- **Beats existing V2 sigmoid baseline on CV (`>= +0.005 PR-AUC`)?** `{dec['neg40k_sigmoid_beats_v2_sigmoid_baseline_cv']}` (`Δ={dec['cv_pr_auc_delta_vs_v2_sigmoid_baseline']:+.4f}`)",
            f"- **Rationale:** {dec['rationale']}",
            "",
            "---",
            "",
            "## 6. Post-Selection Untouched Held-Out Test Evaluation (`n=1,572`, Evaluated Once)",
            "",
            "| Evaluation | Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Mean Pred | FP / FN |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for k, m in report["post_selection_test_evaluations"].items():
        lines.append(
            f"| `{k}` | `{m['threshold']:.2f}` | {m['precision']:.4f} | {m['recall']:.4f} | "
            f"{m['f1']:.4f} | {m['pr_auc']:.4f} | {m['roc_auc']:.4f} | {m['brier']:.4f} | "
            f"{m['log_loss']:.4f} | {m['ece_10bin']:.4f} | {m['mean_pred_prob']:.4f} | {m['fp']} / {m['fn']} |"
        )

    ea = report["validation_error_analysis"]["neg40k_sigmoid_balanced"]
    lines.extend(
        [
            "",
            "---",
            "",
            f"## 7. Validation Error Profile (`neg40k_sigmoid`, `thr={ea['threshold_used']:.2f}`)",
            "",
            f"- **False Positives (`{ea['fp_profile']['count']}`):** admin/data-entry=`{ea['fp_profile']['admin_data_entry']}`, remote=`{ea['fp_profile']['remote_work']}`, salary=`{ea['fp_profile']['has_salary']}`, long>1500=`{ea['fp_profile']['long_desc_gt_1500']}`, negation/mixed-clause=`{ea['fp_profile']['negation_mixed_clause']}`, label_conflict=`{ea['fp_profile']['label_conflict']}`",
            f"- **False Negatives (`{ea['fn_profile']['count']}`):** admin/data-entry=`{ea['fn_profile']['admin_data_entry']}`, remote=`{ea['fn_profile']['remote_work']}`, salary=`{ea['fn_profile']['has_salary']}`, long>1500=`{ea['fn_profile']['long_desc_gt_1500']}`, negation/mixed-clause=`{ea['fn_profile']['negation_mixed_clause']}`, label_conflict=`{ea['fn_profile']['label_conflict']}`",
            "",
            "---",
            "",
            "## 8. Limitations",
            "",
            "- All metrics are computed on `2012–2014` EMSCAD data (`4.54%` fraud prevalence) without modern Telegram/WhatsApp/crypto/UPI scams.",
            "- Calibration improves EMSCAD probability reliability, **not** out-of-distribution modern scam recall.",
            "- V1 remains active in production; no Phase 6J-3 candidate was activated.",
            "",
        ]
    )
    return "\n".join(lines)


def run_phase6j3() -> dict[str, Any]:
    df = pd.read_csv(CANDIDATE_CSV_PATH)
    split_meta = json.loads(SPLIT_METADATA_PATH.read_text(encoding="utf-8"))
    j2 = json.loads(PHASE6J2_REPORT_PATH.read_text(encoding="utf-8"))
    j2_baselines = {
        r["spec"]["exp_id"]: r["cv_train_val"]
        for r in j2["experiments"]
        if r["spec"]["exp_id"] in {
            "exp01_baseline_existing_w12_m2_c2_bal",
            "exp02_baseline_existing_sigmoid",
        }
    }
    j2_exp04_val = next(
        r["validation_eval"]
        for r in j2["experiments"]
        if r["spec"]["exp_id"] == "exp04_negation_w12_m2_c2_bal_40k"
    )

    train_df = df[df["split"] == "train"].reset_index(drop=True)
    val_df = df[df["split"] == "validation"].reset_index(drop=True)
    test_df = df[df["split"] == "test"].reset_index(drop=True)
    tv_df = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)

    assert set(train_df["dual_gate_group_id"]).isdisjoint(set(val_df["dual_gate_group_id"]))
    assert set(tv_df["dual_gate_group_id"]).isdisjoint(set(test_df["dual_gate_group_id"]))

    y_tr = train_df["fraudulent"].astype(int).to_numpy()
    g_tr = train_df["dual_gate_group_id"].astype(str).to_numpy()
    y_va = val_df["fraudulent"].astype(int).to_numpy()
    y_te = test_df["fraudulent"].astype(int).to_numpy()
    y_tv = tv_df["fraudulent"].astype(int).to_numpy()
    g_tv = tv_df["dual_gate_group_id"].astype(str).to_numpy()

    X_raw_val = val_df["serving_text"].fillna("").astype(str).to_numpy()
    X_raw_te = test_df["serving_text"].fillna("").astype(str).to_numpy()

    X_neg_tr = np.array([normalize_negation_text(t) for t in train_df["serving_text"].fillna("").astype(str)], dtype=object)
    X_neg_val = np.array([normalize_negation_text(t) for t in X_raw_val], dtype=object)
    X_neg_te = np.array([normalize_negation_text(t) for t in X_raw_te], dtype=object)
    X_neg_tv = np.array([normalize_negation_text(t) for t in tv_df["serving_text"].fillna("").astype(str)], dtype=object)

    # Load existing Phase 6H-2 shadow baselines READ-ONLY
    base_raw = joblib.load(RAW_ARTIFACT_PATH)
    base_sig = joblib.load(SIG_ARTIFACT_PATH)

    spec_neg = next(s for s in EXPERIMENT_MATRIX if s.exp_id == "exp04_negation_w12_m2_c2_bal_40k")

    # Fit neg40k raw & sigmoid strictly on train split (group-disjoint inner folds)
    t0 = time.perf_counter()
    neg_raw = build_estimator(spec_neg)
    neg_raw.fit(X_neg_tr, y_tr)
    raw_fit_s = round(time.perf_counter() - t0, 3)

    t1 = time.perf_counter()
    inner_splits = build_verified_inner_splits(X_neg_tr, y_tr, g_tr, n_splits=N_INNER_CAL_FOLDS)
    neg_sig = CalibratedClassifierCV(estimator=build_estimator(spec_neg), method="sigmoid", cv=inner_splits)
    neg_sig.fit(X_neg_tr, y_tr)
    sig_fit_s = round(time.perf_counter() - t1, 3)

    # Reproducibility check vs Phase 6J-2 exp04 validation metrics
    p_va_neg_raw = neg_raw.predict_proba(X_neg_val)[:, 1]
    repro_m = _full_metrics(y_va, p_va_neg_raw, float(j2_exp04_val["floor_threshold"]))
    repro_match = (
        abs(repro_m["pr_auc"] - j2_exp04_val["pr_auc"]) < 1e-4
        and abs(repro_m["f1"] - j2_exp04_val["f1"]) < 1e-4
        and abs(repro_m["brier"] - j2_exp04_val["brier"]) < 1e-4
    )

    p_va_base_raw = base_raw.predict_proba(X_raw_val)[:, 1]
    p_va_base_sig = base_sig.predict_proba(X_raw_val)[:, 1]
    p_va_neg_sig = neg_sig.predict_proba(X_neg_val)[:, 1]

    # Validation-only threshold selection (3 separate objectives)
    thrs_neg_raw = select_validation_thresholds(y_va, p_va_neg_raw)
    thrs_neg_sig = select_validation_thresholds(y_va, p_va_neg_sig)

    val_evals = {
        "baseline_v2_raw_ref_066": _full_metrics(y_va, p_va_base_raw, 0.66),
        "baseline_v2_sigmoid_ref_038": _full_metrics(y_va, p_va_base_sig, 0.38),
        "neg40k_raw_ref_066": _full_metrics(y_va, p_va_neg_raw, 0.66),
        "neg40k_raw_balanced": _full_metrics(y_va, p_va_neg_raw, thrs_neg_raw["balanced_f1"]["threshold"]),
        "neg40k_raw_hi_recall": _full_metrics(y_va, p_va_neg_raw, thrs_neg_raw["higher_recall_prec_ge_060"]["threshold"]),
        "neg40k_raw_hi_prec": _full_metrics(y_va, p_va_neg_raw, thrs_neg_raw["higher_precision_ge_085"]["threshold"]),
        "neg40k_sigmoid_ref_038": _full_metrics(y_va, p_va_neg_sig, 0.38),
        "neg40k_sigmoid_balanced": _full_metrics(y_va, p_va_neg_sig, thrs_neg_sig["balanced_f1"]["threshold"]),
        "neg40k_sigmoid_hi_recall": _full_metrics(y_va, p_va_neg_sig, thrs_neg_sig["higher_recall_prec_ge_060"]["threshold"]),
        "neg40k_sigmoid_hi_prec": _full_metrics(y_va, p_va_neg_sig, thrs_neg_sig["higher_precision_ge_085"]["threshold"]),
    }

    # 5-fold dual-gate CV strictly on train ∪ validation
    sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    cv_folds = [(itr, iva) for itr, iva in sgkf.split(np.zeros(len(tv_df)), y_tv, g_tv)]
    for itr, iva in cv_folds:
        assert set(g_tv[itr]).isdisjoint(set(g_tv[iva]))
    cv_neg = _cv_eval_calibrated_pair(spec_neg, X_neg_tv, y_tv, g_tv, cv_folds)

    # Validation error analysis (anonymized)
    val_errors = {
        "neg40k_raw_balanced": _profile_validation_errors(val_df, p_va_neg_raw, thrs_neg_raw["balanced_f1"]["threshold"]),
        "neg40k_sigmoid_balanced": _profile_validation_errors(val_df, p_va_neg_sig, thrs_neg_sig["balanced_f1"]["threshold"]),
    }

    # Warm CPU latency
    lat_raw = X_raw_val[:40].tolist()
    lat_neg = X_neg_val[:40].tolist()
    latency = {
        "baseline_v2_raw": _measure_inference_latency(base_raw, lat_raw),
        "baseline_v2_sigmoid": _measure_inference_latency(base_sig, lat_raw),
        "neg40k_raw": _measure_inference_latency(neg_raw, lat_neg),
        "neg40k_sigmoid": _measure_inference_latency(neg_sig, lat_neg),
    }

    # Candidate decision STRICTLY before any test-set evaluation
    decision = _make_decision(val_evals, cv_neg, j2_baselines)

    # Post-selection single evaluation on untouched held-out test split
    p_te_base_raw = base_raw.predict_proba(X_raw_te)[:, 1]
    p_te_base_sig = base_sig.predict_proba(X_raw_te)[:, 1]
    p_te_neg_raw = neg_raw.predict_proba(X_neg_te)[:, 1]
    p_te_neg_sig = neg_sig.predict_proba(X_neg_te)[:, 1]

    test_evals = {
        "baseline_v2_raw_ref_066": _full_metrics(y_te, p_te_base_raw, 0.66),
        "baseline_v2_sigmoid_ref_038": _full_metrics(y_te, p_te_base_sig, 0.38),
        "neg40k_raw_balanced": _full_metrics(y_te, p_te_neg_raw, thrs_neg_raw["balanced_f1"]["threshold"]),
        "neg40k_sigmoid_balanced": _full_metrics(y_te, p_te_neg_sig, thrs_neg_sig["balanced_f1"]["threshold"]),
        "neg40k_sigmoid_ref_038": _full_metrics(y_te, p_te_neg_sig, 0.38),
    }

    # Save experimental artifacts strictly under gitignored phase6j3/
    PHASE6J3_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    for target in (NEG_RAW_ARTIFACT_PATH, NEG_SIG_ARTIFACT_PATH, RAW_RESULTS_PATH):
        _assert_phase6j3_path(target)
    joblib.dump(neg_raw, NEG_RAW_ARTIFACT_PATH)
    joblib.dump(neg_sig, NEG_SIG_ARTIFACT_PATH)

    report: dict[str, Any] = {
        "milestone": "Phase 6J-3",
        "title": "Negation Candidate Calibration & Threshold Evaluation",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "candidate_id": "exp04_negation_w12_m2_c2_bal_40k",
        "random_state": RANDOM_STATE,
        "calibration_method": "sigmoid",
        "inner_calibration_folds": N_INNER_CAL_FOLDS,
        "dataset": {
            "version": DATASET_VERSION,
            "candidate_csv_sha256": compute_sha256(CANDIDATE_CSV_PATH),
            "split_metadata_sha256": compute_sha256(SPLIT_METADATA_PATH),
            "splitter": split_meta["splitter"],
            "train_rows": int(len(train_df)),
            "validation_rows": int(len(val_df)),
            "test_rows": int(len(test_df)),
        },
        "reproducibility_check": {
            "exact_match": repro_match,
            "j2_val_pr_auc": j2_exp04_val["pr_auc"],
            "j3_val_pr_auc": repro_m["pr_auc"],
            "j2_val_f1": j2_exp04_val["f1"],
            "j3_val_f1": repro_m["f1"],
            "j2_val_brier": j2_exp04_val["brier"],
            "j3_val_brier": repro_m["brier"],
        },
        "fit_time_seconds": {"neg40k_raw": raw_fit_s, "neg40k_sigmoid": sig_fit_s},
        "validation_thresholds": {
            "neg40k_raw": thrs_neg_raw,
            "neg40k_sigmoid": thrs_neg_sig,
        },
        "phase6j2_cv_baselines": j2_baselines,
        "cv_train_val": cv_neg,
        "validation_evaluations": val_evals,
        "validation_error_analysis": val_errors,
        "inference_latency_ms": latency,
        "candidate_decision": decision,
        "post_selection_test_evaluations": test_evals,
        "artifacts_saved_under": "backend/ml/artifacts/phase6j3/",
        "candidate_activated": False,
        "production_unchanged": True,
        "v1_v2_artifacts_unchanged": True,
    }

    RAW_RESULTS_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_MD_PATH.write_text(_render_md(report), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = run_phase6j3()
    print(
        f"Phase 6J-3 complete | repro={out['reproducibility_check']['exact_match']} "
        f"| decision={out['candidate_decision']['decision']}"
    )
