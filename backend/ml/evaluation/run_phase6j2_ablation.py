r"""Phase 6J-2 — Offline Feature, Negation & Regularization Ablation.

Controlled, reproducible offline experiments strictly on the verified Phase 6H-1
EMSCAD candidate dataset (`job_postings_v2_candidate_v1.0.0.csv`):
  - Test split (`1,572` rows) is STRICTLY isolated during all CV, fitting,
    calibration, threshold selection, error analysis, and candidate selection.
  - All experimental outputs are written strictly under
    `backend/ml/artifacts/phase6j2/` (gitignored).
  - Never modifies V1 artifacts, Phase 6H-2 shadow artifacts, original CSV,
    or production inference code.

Run from backend/:
    .\venv\Scripts\python.exe -m ml.evaluation.run_phase6j2_ablation
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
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
from sklearn.pipeline import FeatureUnion, Pipeline

from ml.evaluation.evaluate_group_cv import _expected_calibration_error
from ml.evaluation.evaluation_harness import select_thresholds_from_validation
from ml.training.prepare_v2_dataset import (
    CANDIDATE_CSV_PATH,
    DATASET_VERSION,
    SPLIT_METADATA_PATH,
    compute_sha256,
)
from ml.training.train import (
    ARTIFACTS_DIR,
    RANDOM_STATE,
    TFIDF_CONFIG,
)
from ml.training.train_v2_shadow import build_verified_inner_splits

PHASE6J2_ARTIFACTS_DIR = ARTIFACTS_DIR / "phase6j2"
RESULTS_ARTIFACT_PATH = PHASE6J2_ARTIFACTS_DIR / "ablation_results_raw.json"
REPORT_JSON_PATH = Path(__file__).resolve().parent.parent / "reports" / "phase6j2_ablation_report.json"
REPORT_MD_PATH = Path(__file__).resolve().parent.parent / "reports" / "phase6j2_ablation_report.md"

NEGATION_TOKENS_TO_KEEP = frozenset(
    {
        "no",
        "not",
        "never",
        "nor",
        "neither",
        "none",
        "nothing",
        "without",
        "cannot",
        "zero",
    }
)
ENGLISH_STOP_WORDS_NO_NEG = sorted(ENGLISH_STOP_WORDS - NEGATION_TOKENS_TO_KEEP)

_CONTRACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bdon['’]t\b", re.IGNORECASE), "do not"),
    (re.compile(r"\bwon['’]t\b", re.IGNORECASE), "will not"),
    (re.compile(r"\bcan['’]t\b", re.IGNORECASE), "cannot"),
    (re.compile(r"\bdoesn['’]t\b", re.IGNORECASE), "does not"),
    (re.compile(r"\bdidn['’]t\b", re.IGNORECASE), "did not"),
    (re.compile(r"\bisn['’]t\b", re.IGNORECASE), "is not"),
    (re.compile(r"\baren['’]t\b", re.IGNORECASE), "are not"),
)

_TARGET_NEGATION_PHRASES = (
    "no fee",
    "no fees",
    "never pay",
    "not required",
    "no experience",
    "no deposit",
    "without fee",
    "no charge",
)

_ADMIN_RE = re.compile(r"\b(?:administrative|admin|data\s+entry|clerical|office\s+assistant)\b", re.IGNORECASE)
_REMOTE_RE = re.compile(r"\b(?:remote|work\s+from\s+home|telecommute|home\s+based)\b", re.IGNORECASE)
_NEG_CLAUSE_RE = re.compile(
    r"\b(?:no|not|never|without|cannot)\b[^.]{0,60}\b(?:fee|fees|pay|payment|deposit|charge|cost|required)\b",
    re.IGNORECASE,
)


def normalize_negation_text(text: str) -> str:
    """Expand common English negation contractions without removing any wording."""
    out = text
    for pat, repl in _CONTRACTION_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _assert_isolated_artifact_path(target: Path) -> None:
    resolved = target.resolve()
    if PHASE6J2_ARTIFACTS_DIR.resolve() not in resolved.parents:
        raise RuntimeError(f"Refusing to write artifact outside phase6j2/: {resolved}")


@dataclass(frozen=True)
class AblationSpec:
    """Immutable specification for one controlled ablation experiment."""

    exp_id: str
    preprocessing: str  # "existing" | "negation_preserving"
    feature_mode: str  # "word_only" | "word_plus_char"
    ngram_range: tuple[int, int]
    min_df: int
    max_features: int
    C: float
    class_weight: str | None  # "balanced" | None
    calibrated: bool
    char_max_features: int = 20000
    notes: str = ""


EXPERIMENT_MATRIX: tuple[AblationSpec, ...] = (
    AblationSpec("exp01_baseline_existing_w12_m2_c2_bal", "existing", "word_only", (1, 2), 2, 30000, 2.0, "balanced", False, notes="Exact Phase 6H-2 raw baseline"),
    AblationSpec("exp02_baseline_existing_sigmoid", "existing", "word_only", (1, 2), 2, 30000, 2.0, "balanced", True, notes="Exact Phase 6H-2 sigmoid baseline"),
    AblationSpec("exp03_negation_w12_m2_c2_bal", "negation_preserving", "word_only", (1, 2), 2, 30000, 2.0, "balanced", False, notes="Negation tokens retained (30k)"),
    AblationSpec("exp04_negation_w12_m2_c2_bal_40k", "negation_preserving", "word_only", (1, 2), 2, 40000, 2.0, "balanced", False, notes="Negation tokens + 40k vocab for bigrams"),
    AblationSpec("exp05_negation_w12_m2_c2_bal_sigmoid", "negation_preserving", "word_only", (1, 2), 2, 30000, 2.0, "balanced", True, notes="Negation + Platt sigmoid calibration"),
    AblationSpec("exp06_negation_w11_m2_c2_bal", "negation_preserving", "word_only", (1, 1), 2, 30000, 2.0, "balanced", False, notes="Unigrams only (negation)"),
    AblationSpec("exp07_negation_w12_m1_c2_bal", "negation_preserving", "word_only", (1, 2), 1, 30000, 2.0, "balanced", False, notes="min_df=1 (negation)"),
    AblationSpec("exp08_negation_w12_m3_c2_bal", "negation_preserving", "word_only", (1, 2), 3, 30000, 2.0, "balanced", False, notes="min_df=3 (negation)"),
    AblationSpec("exp09_existing_w11_m2_c2_bal", "existing", "word_only", (1, 1), 2, 30000, 2.0, "balanced", False, notes="Unigrams only (existing)"),
    AblationSpec("exp10_existing_w12_m3_c2_bal", "existing", "word_only", (1, 2), 3, 30000, 2.0, "balanced", False, notes="min_df=3 (existing)"),
    AblationSpec("exp11_negation_w12_m2_c05_bal", "negation_preserving", "word_only", (1, 2), 2, 30000, 0.5, "balanced", False, notes="Stronger L2 regularization C=0.5"),
    AblationSpec("exp12_negation_w12_m2_c10_bal", "negation_preserving", "word_only", (1, 2), 2, 30000, 1.0, "balanced", False, notes="Moderate L2 regularization C=1.0"),
    AblationSpec("exp13_existing_w12_m2_c10_bal", "existing", "word_only", (1, 2), 2, 30000, 1.0, "balanced", False, notes="Isolates C=1.0 on existing stopwords"),
    AblationSpec("exp14_negation_w12_m2_c2_unweighted", "negation_preserving", "word_only", (1, 2), 2, 30000, 2.0, None, False, notes="No class weighting (negation)"),
    AblationSpec("exp15_existing_w12_m2_c2_unweighted", "existing", "word_only", (1, 2), 2, 30000, 2.0, None, False, notes="No class weighting (existing)"),
    AblationSpec("exp16_word_plus_char_neg_c10_bal", "negation_preserving", "word_plus_char", (1, 2), 2, 30000, 1.0, "balanced", False, char_max_features=20000, notes="Word (1,2) + char_wb (3,5)"),
    AblationSpec("exp17_word_plus_char_neg_c10_bal_sigmoid", "negation_preserving", "word_plus_char", (1, 2), 2, 30000, 1.0, "balanced", True, char_max_features=20000, notes="Word+char + Platt sigmoid"),
)


def build_estimator(spec: AblationSpec) -> Pipeline:
    """Construct the scikit-learn Pipeline for an ablation spec (unfitted)."""
    stop_words = "english" if spec.preprocessing == "existing" else ENGLISH_STOP_WORDS_NO_NEG
    word_vec = TfidfVectorizer(
        ngram_range=spec.ngram_range,
        max_features=spec.max_features,
        min_df=spec.min_df,
        max_df=float(TFIDF_CONFIG["max_df"]),
        sublinear_tf=bool(TFIDF_CONFIG["sublinear_tf"]),
        strip_accents=str(TFIDF_CONFIG["strip_accents"]),
        stop_words=stop_words,
        token_pattern=str(TFIDF_CONFIG["token_pattern"]),
    )
    if spec.feature_mode == "word_only":
        features: Any = word_vec
    elif spec.feature_mode == "word_plus_char":
        char_vec = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            max_features=spec.char_max_features,
            min_df=3,
            max_df=0.95,
            sublinear_tf=True,
            strip_accents="unicode",
        )
        features = FeatureUnion([("word", word_vec), ("char", char_vec)])
    else:
        raise ValueError(f"Unsupported feature_mode: {spec.feature_mode}")

    clf = LogisticRegression(
        class_weight=spec.class_weight,
        C=spec.C,
        max_iter=2000,
        solver="liblinear",
        random_state=RANDOM_STATE,
    )
    return Pipeline([("features", features), ("clf", clf)])


def _fit_candidate(
    spec: AblationSpec,
    X_train: np.ndarray,
    y_train: np.ndarray,
    g_train: np.ndarray,
) -> Any:
    base_pipe = build_estimator(spec)
    if not spec.calibrated:
        base_pipe.fit(X_train, y_train)
        return base_pipe
    inner_splits = build_verified_inner_splits(X_train, y_train, g_train, n_splits=4)
    cal = CalibratedClassifierCV(
        estimator=base_pipe,
        method="sigmoid",
        cv=inner_splits,
    )
    cal.fit(X_train, y_train)
    return cal


def _prob_metrics(y_true: np.ndarray, proba: np.ndarray, threshold: float) -> dict[str, Any]:
    pred = (proba >= threshold).astype(int)
    p_clip = np.clip(proba, 1e-6, 1.0 - 1e-6)
    tp = int(((y_true == 1) & (pred == 1)).sum())
    fp = int(((y_true == 0) & (pred == 1)).sum())
    fn = int(((y_true == 1) & (pred == 0)).sum())
    tn = int(((y_true == 0) & (pred == 0)).sum())
    return {
        "threshold": round(float(threshold), 4),
        "precision": round(float(precision_score(y_true, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, pred, zero_division=0)), 4),
        "pr_auc": round(float(average_precision_score(y_true, proba)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, proba)), 4),
        "brier": round(float(brier_score_loss(y_true, proba)), 4),
        "log_loss": round(float(log_loss(y_true, p_clip, labels=[0, 1])), 4),
        "ece_10bin": round(float(_expected_calibration_error(y_true, proba, n_bins=10)), 4),
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
        "fpr": round(fp / (fp + tn), 4) if (fp + tn) else 0.0,
        "fnr": round(fn / (fn + tp), 4) if (fn + tp) else 0.0,
    }


def _check_retained_negation_phrases(model: Any, spec: AblationSpec) -> list[str]:
    pipe = model.calibrated_classifiers_[0].estimator if spec.calibrated else model
    feats = pipe.named_steps["features"]
    vec = feats.transformer_list[0][1] if isinstance(feats, FeatureUnion) else feats
    vocab = vec.vocabulary_
    return [p for p in _TARGET_NEGATION_PHRASES if p in vocab]


def _measure_inference_latency(model: Any, sample_texts: list[str]) -> dict[str, float]:
    # Warm up once
    _ = model.predict_proba(sample_texts[:1])
    times_ms: list[float] = []
    for txt in sample_texts:
        t0 = time.perf_counter()
        _ = model.predict_proba([txt])
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    arr = np.array(times_ms, dtype=np.float64)
    return {
        "samples": len(sample_texts),
        "p50_ms": round(float(np.percentile(arr, 50)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "mean_ms": round(float(arr.mean()), 3),
    }


def _run_cv_on_train_val(
    spec: AblationSpec,
    X_tv: np.ndarray,
    y_tv: np.ndarray,
    g_tv: np.ndarray,
    folds: list[tuple[np.ndarray, np.ndarray]],
) -> dict[str, Any]:
    fold_metrics: list[dict[str, Any]] = []
    t_start = time.perf_counter()
    for itr, iva in folds:
        model = _fit_candidate(spec, X_tv[itr], y_tv[itr], g_tv[itr])
        proba = model.predict_proba(X_tv[iva])[:, 1]
        fold_metrics.append(_prob_metrics(y_tv[iva], proba, 0.50))
    elapsed = time.perf_counter() - t_start

    keys = ("precision", "recall", "f1", "pr_auc", "roc_auc", "brier", "log_loss", "ece_10bin", "fpr", "fnr")
    summary: dict[str, Any] = {
        "n_folds": len(folds),
        "threshold_fixed": 0.50,
        "total_cv_seconds": round(elapsed, 2),
    }
    for k in keys:
        vals = np.array([m[k] for m in fold_metrics], dtype=np.float64)
        summary[f"{k}_mean"] = round(float(vals.mean()), 4)
        summary[f"{k}_std"] = round(float(vals.std(ddof=0)), 4)
    summary["fp_sum"] = int(sum(m["fp"] for m in fold_metrics))
    summary["fn_sum"] = int(sum(m["fn"] for m in fold_metrics))
    return summary


def _analyze_validation_errors(
    val_df: pd.DataFrame,
    proba_val: np.ndarray,
    floor_thr: float,
) -> dict[str, Any]:
    y_val = val_df["fraudulent"].astype(int).to_numpy()
    pred_val = (proba_val >= floor_thr).astype(int)
    fp_mask = (y_val == 0) & (pred_val == 1)
    fn_mask = (y_val == 1) & (pred_val == 0)

    def _profile(mask: np.ndarray) -> dict[str, Any]:
        sub = val_df.loc[mask]
        texts = sub["serving_text"].fillna("").astype(str).tolist()
        return {
            "count": int(mask.sum()),
            "admin_data_entry_matches": sum(1 for t in texts if _ADMIN_RE.search(t)),
            "remote_work_matches": sum(1 for t in texts if _REMOTE_RE.search(t)),
            "long_desc_gt_1500_chars": sum(1 for t in texts if len(t) > 1500),
            "negation_fee_clause_matches": sum(1 for t in texts if _NEG_CLAUSE_RE.search(t)),
            "has_salary_count": int(sub["salary_range"].fillna("").astype(str).str.strip().ne("").sum()),
            "label_conflict_count": int(sub["label_conflict_flag"].astype(str).str.lower().eq("true").sum()),
        }

    def _top_examples(mask: np.ndarray, highest_prob: bool) -> list[dict[str, Any]]:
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
                    "is_admin_match": bool(_ADMIN_RE.search(txt)),
                    "is_remote_match": bool(_REMOTE_RE.search(txt)),
                    "has_negation_fee_clause": bool(_NEG_CLAUSE_RE.search(txt)),
                    "has_salary": bool(str(row["salary_range"]).strip()),
                    "label_conflict_flag": bool(str(row["label_conflict_flag"]).lower() == "true"),
                }
            )
        return out

    return {
        "validation_threshold_used": round(float(floor_thr), 4),
        "fp_profile": _profile(fp_mask),
        "fn_profile": _profile(fn_mask),
        "top_fp_examples_anonymized": _top_examples(fp_mask, highest_prob=True),
        "top_fn_examples_anonymized": _top_examples(fn_mask, highest_prob=False),
    }


def _select_candidate(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare candidates against Phase 6H-2 baselines strictly on train+val CV + val.

    Requires BOTH higher CV PR-AUC (>= +0.005) AND non-degraded CV calibration/F1
    to replace the baseline; otherwise conservatively retains existing V2 baselines.
    """
    by_id = {r["spec"]["exp_id"]: r for r in results}
    raw_base = by_id["exp01_baseline_existing_w12_m2_c2_bal"]
    sig_base = by_id["exp02_baseline_existing_sigmoid"]

    def _beats(cand: dict[str, Any], base: dict[str, Any]) -> bool:
        c_cv, b_cv = cand["cv_train_val"], base["cv_train_val"]
        return (
            c_cv["pr_auc_mean"] >= b_cv["pr_auc_mean"] + 0.005
            and c_cv["f1_mean"] >= b_cv["f1_mean"] - 0.005
            and c_cv["ece_10bin_mean"] <= b_cv["ece_10bin_mean"] + 0.01
        )

    raw_cands = [r for r in results if not r["spec"]["calibrated"] and r["status"] == "ok"]
    sig_cands = [r for r in results if r["spec"]["calibrated"] and r["status"] == "ok"]

    best_raw = max(raw_cands, key=lambda r: (r["cv_train_val"]["pr_auc_mean"], r["cv_train_val"]["f1_mean"]))
    best_sig = max(sig_cands, key=lambda r: (r["cv_train_val"]["pr_auc_mean"], r["cv_train_val"]["f1_mean"]))

    replace_raw = _beats(best_raw, raw_base)
    replace_sig = _beats(best_sig, sig_base)

    selected_id = (
        best_sig["spec"]["exp_id"]
        if replace_sig
        else (best_raw["spec"]["exp_id"] if replace_raw else "RETAIN_EXISTING_V2_BASELINES")
    )
    return {
        "selection_rule": "cv_train_val PR-AUC >= baseline + 0.005, F1 >= baseline - 0.005, ECE <= baseline + 0.01",
        "selected_candidate_id": selected_id,
        "best_raw_candidate_id": best_raw["spec"]["exp_id"],
        "best_raw_beats_baseline": replace_raw,
        "best_raw_delta_cv_pr_auc": round(
            best_raw["cv_train_val"]["pr_auc_mean"] - raw_base["cv_train_val"]["pr_auc_mean"], 4
        ),
        "best_sigmoid_candidate_id": best_sig["spec"]["exp_id"],
        "best_sigmoid_beats_baseline": replace_sig,
        "best_sigmoid_delta_cv_pr_auc": round(
            best_sig["cv_train_val"]["pr_auc_mean"] - sig_base["cv_train_val"]["pr_auc_mean"], 4
        ),
        "rationale": (
            f"Best raw ({best_raw['spec']['exp_id']}, CV PR-AUC={best_raw['cv_train_val']['pr_auc_mean']}) "
            f"vs baseline ({raw_base['cv_train_val']['pr_auc_mean']}); "
            f"best sigmoid ({best_sig['spec']['exp_id']}, CV PR-AUC={best_sig['cv_train_val']['pr_auc_mean']}) "
            f"vs baseline ({sig_base['cv_train_val']['pr_auc_mean']}). "
            + (
                f"Candidate '{selected_id}' cleared the improvement gate for offline consideration."
                if selected_id != "RETAIN_EXISTING_V2_BASELINES"
                else "No candidate reliably beat baseline; retain existing Phase 6H-2 V2 baselines."
            )
        ),
    }


def _render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 6J-2 — Offline Feature, Negation & Regularization Ablation Report",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        f"- **Dataset:** `{report['dataset']['version']}` (`sha256={report['dataset']['candidate_csv_sha256']}`)",
        f"- **Split Metadata SHA-256:** `{report['dataset']['split_metadata_sha256']}`",
        f"- **Random State:** `{report['random_state']}`",
        "- **Test Set Isolation:** Held-out `test` split (`1,572` rows) was **never** used for CV, vectorization, calibration, threshold selection, error analysis, or candidate selection.",
        "- **Production Status:** V1 active model and Phase 6H-2 shadow artifacts **unchanged**. Zero candidates activated.",
        "",
        "---",
        "",
        "## 1. Controlled Ablation Results — 5-Fold `dual_gate_grouped` CV (Strictly `train ∪ validation`, `n=9,433`)",
        "",
        "| Experiment | Prep / Feat | ngram / min_df / C / wt | Cal | PR-AUC | ROC-AUC | F1@0.50 | Prec | Rec | Brier | LogLoss | ECE-10 | FP | FN | CV (s) |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in report["experiments"]:
        s = r["spec"]
        if r["status"] != "ok":
            lines.append(f"| `{s['exp_id']}` | {s['preprocessing']} / {s['feature_mode']} | skipped/failed: {r.get('error')} | — | — | — | — | — | — | — | — | — | — | — | — |")
            continue
        cv = r["cv_train_val"]
        wt = s["class_weight"] or "none"
        lines.append(
            f"| `{s['exp_id']}` | {s['preprocessing']} / {s['feature_mode']} | "
            f"`{tuple(s['ngram_range'])}` / `{s['min_df']}` / `{s['C']}` / `{wt}` | {'sig' if s['calibrated'] else 'raw'} | "
            f"{cv['pr_auc_mean']:.4f}±{cv['pr_auc_std']:.4f} | {cv['roc_auc_mean']:.4f} | "
            f"{cv['f1_mean']:.4f} | {cv['precision_mean']:.4f} | {cv['recall_mean']:.4f} | "
            f"{cv['brier_mean']:.4f} | {cv['log_loss_mean']:.4f} | {cv['ece_10bin_mean']:.4f} | "
            f"{cv['fp_sum']} | {cv['fn_sum']} | {cv['total_cv_seconds']:.1f} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. Single `train → validation` Split Metrics & Latency (`n_val=1,572`, Threshold Selected on Validation)",
            "",
            "| Experiment | Val Adv/Floor Thr | Val Prec | Val Rec | Val F1 | Val PR-AUC | Val Brier | Val ECE-10 | Train (s) | p50 (ms) | p95 (ms) | Neg Phrases Kept |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in report["experiments"]:
        if r["status"] != "ok":
            continue
        s = r["spec"]
        vm = r["validation_eval"]
        lat = r["inference_latency_ms"]
        lines.append(
            f"| `{s['exp_id']}` | `{vm['advisory_threshold']}/{vm['floor_threshold']}` | "
            f"{vm['precision']:.4f} | {vm['recall']:.4f} | {vm['f1']:.4f} | "
            f"{vm['pr_auc']:.4f} | {vm['brier']:.4f} | {vm['ece_10bin']:.4f} | "
            f"{r['train_time_seconds']:.2f} | {lat['p50_ms']:.3f} | {lat['p95_ms']:.3f} | "
            f"{len(r['retained_negation_phrases'])}/{len(_TARGET_NEGATION_PHRASES)} |"
        )

    sel = report["candidate_selection"]
    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Candidate Selection Decision (Before Any Test Evaluation)",
            "",
            f"- **Decision:** **`{sel['selected_candidate_id']}`**",
            f"- **Rule:** `{sel['selection_rule']}`",
            f"- **Best raw candidate:** `{sel['best_raw_candidate_id']}` (`Δ CV PR-AUC = {sel['best_raw_delta_cv_pr_auc']:+.4f}`, beats baseline: `{sel['best_raw_beats_baseline']}`)",
            f"- **Best sigmoid candidate:** `{sel['best_sigmoid_candidate_id']}` (`Δ CV PR-AUC = {sel['best_sigmoid_delta_cv_pr_auc']:+.4f}`, beats baseline: `{sel['best_sigmoid_beats_baseline']}`)",
            f"- **Rationale:** {sel['rationale']}",
        ]
    )

    if report.get("untouched_test_evaluation_post_selection"):
        te = report["untouched_test_evaluation_post_selection"]
        lines.extend(
            [
                "",
                "---",
                "",
                "## 4. Post-Selection Untouched Held-Out Test Evaluation (`n=1,572`, Evaluated Once)",
                "",
                "| Candidate | Floor Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | FP | FN |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for cid, m in te.items():
            lines.append(
                f"| `{cid}` | {m['threshold']:.2f} | {m['precision']:.4f} | {m['recall']:.4f} | "
                f"{m['f1']:.4f} | {m['pr_auc']:.4f} | {m['roc_auc']:.4f} | {m['brier']:.4f} | "
                f"{m['log_loss']:.4f} | {m['ece_10bin']:.4f} | {m['fp']} | {m['fn']} |"
            )

    ea = report["validation_error_analysis"]
    lines.extend(
        [
            "",
            "---",
            "",
            f"## 5. Validation Error Analysis (Strongest Candidate: `{ea['candidate_id']}`, `thr={ea['validation_threshold_used']}`)",
            "",
            f"- **False Positives (`{ea['fp_profile']['count']}`):** admin/data-entry=`{ea['fp_profile']['admin_data_entry_matches']}`, remote=`{ea['fp_profile']['remote_work_matches']}`, long>1500=`{ea['fp_profile']['long_desc_gt_1500_chars']}`, negation-fee clause=`{ea['fp_profile']['negation_fee_clause_matches']}`, has_salary=`{ea['fp_profile']['has_salary_count']}`, label_conflict=`{ea['fp_profile']['label_conflict_count']}`",
            f"- **False Negatives (`{ea['fn_profile']['count']}`):** admin/data-entry=`{ea['fn_profile']['admin_data_entry_matches']}`, remote=`{ea['fn_profile']['remote_work_matches']}`, long>1500=`{ea['fn_profile']['long_desc_gt_1500_chars']}`, negation-fee clause=`{ea['fn_profile']['negation_fee_clause_matches']}`, has_salary=`{ea['fn_profile']['has_salary_count']}`, label_conflict=`{ea['fn_profile']['label_conflict_count']}`",
            "",
            "---",
            "",
            "## 6. Key Limitations",
            "",
            "- All experiments use `2012–2014` EMSCAD text (`4.54%` fraud prevalence, `500` total positive rows) without modern Telegram/WhatsApp/crypto/UPI scams.",
            "- Results cannot claim real-world performance on modern recruitment platforms.",
            "- No model was activated; V1 remains active production model.",
            "",
        ]
    )
    return "\n".join(lines)


def run_ablation() -> dict[str, Any]:
    df = pd.read_csv(CANDIDATE_CSV_PATH)
    split_meta = json.loads(SPLIT_METADATA_PATH.read_text(encoding="utf-8"))

    train_df = df[df["split"] == "train"].reset_index(drop=True)
    val_df = df[df["split"] == "validation"].reset_index(drop=True)
    test_df = df[df["split"] == "test"].reset_index(drop=True)
    tv_df = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)

    # Assert strict group isolation between train/val and untouched test
    tv_groups = set(tv_df["dual_gate_group_id"])
    test_groups = set(test_df["dual_gate_group_id"])
    assert tv_groups.isdisjoint(test_groups), "Group leakage detected between train/val and test!"

    y_tr = train_df["fraudulent"].astype(int).to_numpy()
    g_tr = train_df["dual_gate_group_id"].astype(str).to_numpy()
    y_va = val_df["fraudulent"].astype(int).to_numpy()
    y_tv = tv_df["fraudulent"].astype(int).to_numpy()
    g_tv = tv_df["dual_gate_group_id"].astype(str).to_numpy()

    # Fixed 5-fold dual-gate StratifiedGroupKFold on train ∪ validation ONLY
    sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    cv_folds: list[tuple[np.ndarray, np.ndarray]] = []
    for itr, iva in sgkf.split(np.zeros(len(tv_df)), y_tv, g_tv):
        assert set(g_tv[itr]).isdisjoint(set(g_tv[iva]))
        cv_folds.append((itr, iva))

    texts_raw = {
        "train": train_df["serving_text"].fillna("").astype(str).to_numpy(),
        "val": val_df["serving_text"].fillna("").astype(str).to_numpy(),
        "tv": tv_df["serving_text"].fillna("").astype(str).to_numpy(),
        "test": test_df["serving_text"].fillna("").astype(str).to_numpy(),
    }
    texts_neg = {
        k: np.array([normalize_negation_text(t) for t in arr], dtype=object)
        for k, arr in texts_raw.items()
    }
    latency_sample_raw = texts_raw["val"][:40].tolist()
    latency_sample_neg = texts_neg["val"][:40].tolist()

    results: list[dict[str, Any]] = []
    fitted_models: dict[str, tuple[AblationSpec, Any, float, np.ndarray]] = {}

    for spec in EXPERIMENT_MATRIX:
        tmap = texts_raw if spec.preprocessing == "existing" else texts_neg
        lat_samples = latency_sample_raw if spec.preprocessing == "existing" else latency_sample_neg
        try:
            cv_summary = _run_cv_on_train_val(spec, tmap["tv"], y_tv, g_tv, cv_folds)

            t0 = time.perf_counter()
            model = _fit_candidate(spec, tmap["train"], y_tr, g_tr)
            train_time_s = round(time.perf_counter() - t0, 3)

            proba_val = model.predict_proba(tmap["val"])[:, 1]
            scale = "calibrated" if spec.calibrated else "raw"
            thr_cfg = select_thresholds_from_validation(
                y_va,
                proba_val,
                score_scale=scale,
                split_id=f"{DATASET_VERSION}_validation",
                selection_source="validation_split",
                min_precision_for_floor=0.70,
                recall_target_for_advisory=0.60,
            )
            val_metrics = _prob_metrics(y_va, proba_val, thr_cfg.floor_threshold)
            val_metrics["advisory_threshold"] = thr_cfg.advisory_threshold
            val_metrics["floor_threshold"] = thr_cfg.floor_threshold
            latency = _measure_inference_latency(model, lat_samples)
            retained = _check_retained_negation_phrases(model, spec)

            results.append(
                {
                    "spec": asdict(spec),
                    "status": "ok",
                    "cv_train_val": cv_summary,
                    "validation_eval": val_metrics,
                    "train_time_seconds": train_time_s,
                    "inference_latency_ms": latency,
                    "retained_negation_phrases": retained,
                }
            )
            fitted_models[spec.exp_id] = (spec, model, thr_cfg.floor_threshold, proba_val)
        except Exception as exc:
            results.append(
                {
                    "spec": asdict(spec),
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )

    # Candidate selection STRICTLY before any test-set evaluation
    selection = _select_candidate(results)

    # Validation error analysis on strongest raw/selected candidate
    err_cand_id = (
        selection["selected_candidate_id"]
        if selection["selected_candidate_id"] in fitted_models
        else selection["best_raw_candidate_id"]
    )
    _, _, err_thr, err_proba_val = fitted_models[err_cand_id]
    error_analysis = {
        "candidate_id": err_cand_id,
        **_analyze_validation_errors(val_df, err_proba_val, err_thr),
    }

    # Evaluate untouched held-out test split ONCE — only for baseline(s) + selected candidate (if any)
    test_eval_ids = ["exp01_baseline_existing_w12_m2_c2_bal", "exp02_baseline_existing_sigmoid"]
    sel_id = selection["selected_candidate_id"]
    if sel_id in fitted_models and sel_id not in test_eval_ids:
        test_eval_ids.append(sel_id)
    y_te = test_df["fraudulent"].astype(int).to_numpy()
    post_selection_test: dict[str, Any] = {}
    for cid in test_eval_ids:
        spec, model, floor_thr, _ = fitted_models[cid]
        t_te = texts_raw["test"] if spec.preprocessing == "existing" else texts_neg["test"]
        proba_te = model.predict_proba(t_te)[:, 1]
        post_selection_test[cid] = _prob_metrics(y_te, proba_te, floor_thr)

    report: dict[str, Any] = {
        "milestone": "Phase 6J-2",
        "title": "Offline Feature, Negation & Regularization Ablation",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "random_state": RANDOM_STATE,
        "dataset": {
            "version": DATASET_VERSION,
            "candidate_csv": CANDIDATE_CSV_PATH.name,
            "candidate_csv_sha256": compute_sha256(CANDIDATE_CSV_PATH),
            "split_metadata_sha256": compute_sha256(SPLIT_METADATA_PATH),
            "splitter": split_meta["splitter"],
            "group_column": split_meta["group_column"],
            "train_rows": int(len(train_df)),
            "validation_rows": int(len(val_df)),
            "test_rows": int(len(test_df)),
            "cv_train_val_rows": int(len(tv_df)),
        },
        "experiments_total": len(EXPERIMENT_MATRIX),
        "experiments_ok": sum(1 for r in results if r["status"] == "ok"),
        "experiments_failed": sum(1 for r in results if r["status"] != "ok"),
        "experiments": results,
        "candidate_selection": selection,
        "validation_error_analysis": error_analysis,
        "untouched_test_evaluation_post_selection": post_selection_test,
        "production_unchanged": True,
        "v1_v2_artifacts_unchanged": True,
        "candidate_activated": False,
    }

    PHASE6J2_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    _assert_isolated_artifact_path(RESULTS_ARTIFACT_PATH)
    RESULTS_ARTIFACT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_MD_PATH.write_text(_render_markdown(report), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = run_ablation()
    print(
        f"Phase 6J-2 complete | ok={out['experiments_ok']}/{out['experiments_total']} "
        f"| decision={out['candidate_selection']['selected_candidate_id']}"
    )
