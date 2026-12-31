r"""Phase 6D-2 offline leakage-free Group-CV and calibration evaluation.

Standalone read-only evaluation script that:
  1. Loads the EMSCAD dataset using existing `ml.training.train._prepare_dataset`
     (without modifying `train.py`, `preprocess.py`, or any artifacts).
  2. Builds dual-gate near-duplicate groups:
       - Normalized exact matching (`serving_hash` + `alnum_norm(serving_text)`)
       - `token_cosine(1,2) >= 0.95 AND word_jaccard >= 0.75`
     using descending-similarity Union-Find with a max-group-size chaining guard.
  3. Runs 5-fold `StratifiedGroupKFold` CV comparing BOTH:
       - Original exact `serving_hash` grouping
       - New dual-gate near-duplicate grouping
     across three probability configurations fit strictly inside each training fold:
       a) Balanced Logistic Regression (v1.0 config, raw scores)
       b) Sigmoid/Platt calibration (`CalibratedClassifierCV` w/ inner GroupKFold)
       c) Class-prior log-odds adjustment (using training-fold prevalence ONLY)
  4. Runs a single 7/6 split comparison matching `train.py:_make_splits()` without
     tuning on held-out test labels.

Run from backend/:
    .\venv\Scripts\python.exe -m ml.evaluation.evaluate_group_cv
"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline

from ml.training.preprocess import text_group_hash
from ml.training.train import (
    DATASET_PATH,
    RANDOM_STATE,
    TFIDF_CONFIG,
    _make_splits,
    _prepare_dataset,
    _tune_threshold,
)

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_JSON_OUT = EVAL_DIR / "group_cv_calibration_report.json"
DEFAULT_MD_OUT = EVAL_DIR / "group_cv_calibration_report.md"

TOKEN_COSINE_THR = 0.95
WORD_JACCARD_THR = 0.75
MAX_GROUP_SIZE = 50
N_CV_FOLDS = 5
N_INNER_CAL_FOLDS = 4
MIN_SAFE_FRAUD_PER_FOLD = 50


def _alnum_norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", text.lower())).strip()


def _word_set(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", text.lower()))


def _word_jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    union = len(a | b)
    return len(a & b) / union if union else 0.0


def _build_vectorizer() -> TfidfVectorizer:
    cfg = dict(TFIDF_CONFIG)
    cfg["ngram_range"] = tuple(cfg["ngram_range"])
    return TfidfVectorizer(**cfg)


def _build_lr() -> LogisticRegression:
    return LogisticRegression(
        class_weight="balanced",
        C=2.0,
        max_iter=2000,
        solver="liblinear",
        random_state=RANDOM_STATE,
    )


def _apply_prior_adjustment(raw_proba: np.ndarray, train_prior: float) -> np.ndarray:
    """Adjust balanced-LR (effective prior=0.50) probabilities to training-fold prior."""
    eps = 1e-6
    p = np.clip(raw_proba, eps, 1.0 - eps)
    prior = float(np.clip(train_prior, eps, 1.0 - eps))
    logit = np.log(p / (1.0 - p))
    shift = np.log(prior / (1.0 - prior))  # - logit(0.50) == 0
    return 1.0 / (1.0 + np.exp(-(logit + shift)))


def _expected_calibration_error(
    y_true: np.ndarray, y_proba: np.ndarray, n_bins: int = 10
) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    n = len(y_true)
    ece = 0.0
    for idx in range(n_bins):
        lo, hi = bins[idx], bins[idx + 1]
        if idx == n_bins - 1:
            mask = (y_proba >= lo) & (y_proba <= hi)
        else:
            mask = (y_proba >= lo) & (y_proba < hi)
        if np.any(mask):
            ece += (mask.sum() / n) * abs(
                float(y_true[mask].mean()) - float(y_proba[mask].mean())
            )
    return float(ece)


def _compute_metrics(
    y_true: np.ndarray, y_proba: np.ndarray, threshold: float
) -> dict[str, Any]:
    y_pred = (y_proba >= threshold).astype(int)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
    p_clip = np.clip(y_proba, 1e-6, 1.0 - 1e-6)
    return {
        "threshold": round(float(threshold), 4),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, zero_division=0)),
        "pr_auc": float(average_precision_score(y_true, y_proba)),
        "roc_auc": float(roc_auc_score(y_true, y_proba)),
        "brier": float(brier_score_loss(y_true, y_proba)),
        "log_loss": float(log_loss(y_true, p_clip, labels=[0, 1])),
        "ece_10bin": _expected_calibration_error(y_true, y_proba, n_bins=10),
        "fraud_prevalence": float(y_true.mean()),
        "mean_pred_prob": float(y_proba.mean()),
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
    }


def _aggregate_fold_metrics(fold_metrics: list[dict[str, Any]]) -> dict[str, Any]:
    scalar_keys = (
        "accuracy",
        "precision",
        "recall",
        "f1",
        "pr_auc",
        "roc_auc",
        "brier",
        "log_loss",
        "ece_10bin",
        "fraud_prevalence",
        "mean_pred_prob",
    )
    summary: dict[str, Any] = {
        "threshold": fold_metrics[0]["threshold"],
        "n_folds": len(fold_metrics),
    }
    for key in scalar_keys:
        vals = np.array([m[key] for m in fold_metrics], dtype=float)
        summary[key] = {
            "mean": round(float(vals.mean()), 4),
            "std": round(float(vals.std(ddof=1)) if len(vals) > 1 else 0.0, 4),
        }
    tn = sum(m["tn"] for m in fold_metrics)
    fp = sum(m["fp"] for m in fold_metrics)
    fn = sum(m["fn"] for m in fold_metrics)
    tp = sum(m["tp"] for m in fold_metrics)
    summary["confusion_matrix_sum"] = {
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
        "matrix": [[tn, fp], [fn, tp]],
    }
    return summary


def build_dual_gate_groups(
    serving_texts: list[str],
    serving_hashes: list[str],
    labels: np.ndarray,
    orig_split_of: np.ndarray,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Build leakage-resistant groups via normalized exact + dual-gate similarity.

    Step A: Union rows sharing exact `serving_hash` or `alnum_norm(serving_text)`.
    Step B: Find pairs with `token_cosine(1,2) >= 0.95` AND `word_jaccard >= 0.75`.
    Step C: Merge descending by similarity, blocking any merge that would push a
            connected component above `MAX_GROUP_SIZE` to guard against chaining.
    """
    n = len(serving_texts)
    parent = list(range(n))
    size = [1] * n

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int, *, enforce_cap: bool) -> bool:
        ra, rb = find(a), find(b)
        if ra == rb:
            return False
        if enforce_cap and size[ra] + size[rb] > MAX_GROUP_SIZE:
            return False
        if size[ra] < size[rb]:
            ra, rb = rb, ra
        parent[rb] = ra
        size[ra] += size[rb]
        return True

    # Step A: Exact serving_hash + punctuation-stripped alnum_norm
    exact_merged = 0
    by_hash: dict[str, int] = {}
    for i, h in enumerate(serving_hashes):
        if h in by_hash:
            if union(by_hash[h], i, enforce_cap=False):
                exact_merged += 1
        else:
            by_hash[h] = i

    alnum_merged = 0
    by_alnum: dict[str, int] = {}
    for i, txt in enumerate(serving_texts):
        ah = text_group_hash(_alnum_norm(txt))
        if ah in by_alnum:
            if union(by_alnum[ah], i, enforce_cap=False):
                alnum_merged += 1
        else:
            by_alnum[ah] = i

    # Step B: Sparse TF-IDF token (1,2) cosine >= 0.95 verified by word Jaccard >= 0.75
    vec = _build_vectorizer()
    X = vec.fit_transform(serving_texts).astype(np.float32)
    Xt = X.T.tocsr()
    word_sets = [_word_set(t) for t in serving_texts]

    cosine_candidates = 0
    dual_gate_edges: list[tuple[float, float, int, int]] = []
    rejected_by_jaccard = 0
    chunk_size = 250
    for start in range(0, n, chunk_size):
        end = min(start + chunk_size, n)
        sim = (X[start:end] @ Xt).tocoo()
        mask = (sim.data >= TOKEN_COSINE_THR) & (sim.col > sim.row + start)
        if not np.any(mask):
            continue
        rs = sim.row[mask] + start
        cs = sim.col[mask]
        vs = sim.data[mask]
        for r_idx, c_idx, cos_v in zip(rs.tolist(), cs.tolist(), vs.tolist()):
            if find(r_idx) == find(c_idx):
                continue
            cosine_candidates += 1
            jac_v = _word_jaccard(word_sets[r_idx], word_sets[c_idx])
            if jac_v >= WORD_JACCARD_THR:
                dual_gate_edges.append((float(cos_v), float(jac_v), r_idx, c_idx))
            else:
                rejected_by_jaccard += 1

    # Step C: Merge highest-similarity pairs first with chaining cap safeguard
    dual_gate_edges.sort(key=lambda item: (item[0], item[1]), reverse=True)
    dual_merged = 0
    chaining_blocked = 0
    for _, _, i, j in dual_gate_edges:
        if find(i) == find(j):
            continue
        if union(i, j, enforce_cap=True):
            dual_merged += 1
        else:
            chaining_blocked += 1

    group_ids = np.array([find(i) for i in range(n)], dtype=int)

    # Diagnostics & stats
    comps: dict[int, list[int]] = defaultdict(list)
    for idx, gid in enumerate(group_ids):
        comps[int(gid)].append(idx)

    comp_sizes = sorted((len(m) for m in comps.values()), reverse=True)
    size_hist = {
        "size_1": sum(1 for s in comp_sizes if s == 1),
        "size_2_5": sum(1 for s in comp_sizes if 2 <= s <= 5),
        "size_6_15": sum(1 for s in comp_sizes if 6 <= s <= 15),
        "size_16_30": sum(1 for s in comp_sizes if 16 <= s <= 30),
        "size_31_50": sum(1 for s in comp_sizes if 31 <= s <= 50),
        "size_gt_50": sum(1 for s in comp_sizes if s > 50),
    }

    cross_orig_groups = 0
    val_rows_with_train_orig = 0
    test_rows_with_train_orig = 0
    val_fraud_with_train_orig = 0
    test_fraud_with_train_orig = 0
    conflicting_groups: list[dict[str, Any]] = []

    for gid, members in comps.items():
        sp_set = {str(orig_split_of[m]) for m in members}
        lb_counts = Counter(int(labels[m]) for m in members)
        if len(sp_set) > 1:
            cross_orig_groups += 1
        if "train" in sp_set:
            for m in members:
                if orig_split_of[m] == "val":
                    val_rows_with_train_orig += 1
                    if labels[m] == 1:
                        val_fraud_with_train_orig += 1
                elif orig_split_of[m] == "test":
                    test_rows_with_train_orig += 1
                    if labels[m] == 1:
                        test_fraud_with_train_orig += 1
        if len(lb_counts) > 1:
            conflicting_groups.append(
                {
                    "group_size": len(members),
                    "genuine_count": lb_counts.get(0, 0),
                    "fraud_count": lb_counts.get(1, 0),
                    "orig_splits_present": sorted(sp_set),
                }
            )

    stats = {
        "total_rows": n,
        "token_cosine_threshold": TOKEN_COSINE_THR,
        "word_jaccard_threshold": WORD_JACCARD_THR,
        "max_group_size_cap": MAX_GROUP_SIZE,
        "exact_serving_hash_merges": exact_merged,
        "alnum_norm_extra_merges": alnum_merged,
        "cosine_candidate_pairs_cross_exact": cosine_candidates,
        "rejected_by_jaccard_gate": rejected_by_jaccard,
        "dual_gate_qualifying_edges": len(dual_gate_edges),
        "dual_gate_merges_applied": dual_merged,
        "chaining_blocked_merges": chaining_blocked,
        "total_groups": len(comps),
        "multi_row_groups": sum(1 for s in comp_sizes if s > 1),
        "top_10_group_sizes": comp_sizes[:10],
        "size_distribution": size_hist,
        "conflicting_label_groups_kept": len(conflicting_groups),
        "conflicting_label_group_details": conflicting_groups,
        "exposure_in_original_v1_split": {
            "cross_split_groups": cross_orig_groups,
            "val_rows_with_train_match": val_rows_with_train_orig,
            "val_fraud_with_train_match": val_fraud_with_train_orig,
            "test_rows_with_train_match": test_rows_with_train_orig,
            "test_fraud_with_train_match": test_fraud_with_train_orig,
        },
    }
    return group_ids, stats


def _run_group_cv(
    scheme_name: str,
    texts: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    n_splits: int = N_CV_FOLDS,
) -> dict[str, Any]:
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=RANDOM_STATE)
    fold_distributions: list[dict[str, Any]] = []
    warnings: list[str] = []

    metrics_by_model: dict[str, list[dict[str, Any]]] = {
        "lr_balanced_raw_0.50": [],
        "lr_balanced_raw_0.69": [],
        "lr_balanced_sigmoid_0.50": [],
        "lr_balanced_prior_adj_0.50": [],
    }

    for fold_idx, (tr_idx, va_idx) in enumerate(sgkf.split(texts, y, groups), start=1):
        # Strictly verify zero group overlap across folds.
        assert set(groups[tr_idx]).isdisjoint(set(groups[va_idx]))

        X_tr, y_tr, g_tr = texts[tr_idx], y[tr_idx], groups[tr_idx]
        X_va, y_va = texts[va_idx], y[va_idx]

        va_fraud = int(y_va.sum())
        if va_fraud < MIN_SAFE_FRAUD_PER_FOLD:
            warnings.append(
                f"{scheme_name} fold {fold_idx} has only {va_fraud} fraud examples (< {MIN_SAFE_FRAUD_PER_FOLD})."
            )
        fold_distributions.append(
            {
                "fold": fold_idx,
                "total": int(len(y_va)),
                "genuine": int(len(y_va) - va_fraud),
                "fraudulent": va_fraud,
                "fraud_pct": round(va_fraud / len(y_va) * 100, 2),
                "unique_groups": int(len(set(groups[va_idx]))),
            }
        )

        # 1) Balanced LR (v1.0 config) fit strictly on training fold.
        raw_pipe = Pipeline([("tfidf", _build_vectorizer()), ("clf", _build_lr())])
        raw_pipe.fit(X_tr, y_tr)
        raw_proba = raw_pipe.predict_proba(X_va)[:, 1]
        metrics_by_model["lr_balanced_raw_0.50"].append(
            _compute_metrics(y_va, raw_proba, threshold=0.50)
        )
        metrics_by_model["lr_balanced_raw_0.69"].append(
            _compute_metrics(y_va, raw_proba, threshold=0.69)
        )

        # 2) Class-prior log-odds adjustment using training-fold prevalence ONLY.
        train_prior = float(y_tr.mean())
        prior_proba = _apply_prior_adjustment(raw_proba, train_prior)
        metrics_by_model["lr_balanced_prior_adj_0.50"].append(
            _compute_metrics(y_va, prior_proba, threshold=0.50)
        )

        # 3) Sigmoid/Platt calibration with inner StratifiedGroupKFold (leakage-free).
        inner_sgkf = StratifiedGroupKFold(
            n_splits=N_INNER_CAL_FOLDS, shuffle=True, random_state=RANDOM_STATE + fold_idx
        )
        inner_splits = list(inner_sgkf.split(X_tr, y_tr, g_tr))
        base_pipe = Pipeline([("tfidf", _build_vectorizer()), ("clf", _build_lr())])
        cal_model = CalibratedClassifierCV(
            estimator=base_pipe,
            method="sigmoid",
            cv=inner_splits,
        )
        cal_model.fit(X_tr, y_tr)
        cal_proba = cal_model.predict_proba(X_va)[:, 1]
        metrics_by_model["lr_balanced_sigmoid_0.50"].append(
            _compute_metrics(y_va, cal_proba, threshold=0.50)
        )

    return {
        "scheme": scheme_name,
        "n_splits": n_splits,
        "fold_distributions": fold_distributions,
        "warnings": warnings,
        "models": {
            name: _aggregate_fold_metrics(fm) for name, fm in metrics_by_model.items()
        },
    }


def _run_single_7_6_split(
    name: str,
    texts: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    explicit_splits: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None,
) -> dict[str, Any]:
    if explicit_splits is not None:
        tr_idx, va_idx, te_idx = explicit_splits
    else:
        outer = StratifiedGroupKFold(n_splits=7, shuffle=True, random_state=RANDOM_STATE)
        dev_idx, te_idx = next(outer.split(texts, y, groups))
        inner = StratifiedGroupKFold(n_splits=6, shuffle=True, random_state=RANDOM_STATE)
        tr_rel, va_rel = next(inner.split(dev_idx, y[dev_idx], groups[dev_idx]))
        tr_idx = dev_idx[tr_rel]
        va_idx = dev_idx[va_rel]

    assert set(groups[tr_idx]).isdisjoint(set(groups[va_idx]))
    assert set(groups[tr_idx]).isdisjoint(set(groups[te_idx]))
    assert set(groups[va_idx]).isdisjoint(set(groups[te_idx]))

    X_tr, y_tr, g_tr = texts[tr_idx], y[tr_idx], groups[tr_idx]
    X_va, y_va = texts[va_idx], y[va_idx]
    X_te, y_te = texts[te_idx], y[te_idx]

    pipe = Pipeline([("tfidf", _build_vectorizer()), ("clf", _build_lr())])
    pipe.fit(X_tr, y_tr)
    va_proba = pipe.predict_proba(X_va)[:, 1]
    te_proba = pipe.predict_proba(X_te)[:, 1]

    # Threshold tuned STRICTLY on validation fold — never on test.
    val_thr = _tune_threshold(y_va, va_proba)
    raw_test_050 = _compute_metrics(y_te, te_proba, threshold=0.50)
    raw_test_valthr = _compute_metrics(y_te, te_proba, threshold=val_thr)

    prior_te = _apply_prior_adjustment(te_proba, float(y_tr.mean()))
    prior_test_050 = _compute_metrics(y_te, prior_te, threshold=0.50)

    inner_cal = StratifiedGroupKFold(
        n_splits=N_INNER_CAL_FOLDS, shuffle=True, random_state=RANDOM_STATE
    )
    cal_pipe = CalibratedClassifierCV(
        estimator=Pipeline([("tfidf", _build_vectorizer()), ("clf", _build_lr())]),
        method="sigmoid",
        cv=list(inner_cal.split(X_tr, y_tr, g_tr)),
    )
    cal_pipe.fit(X_tr, y_tr)
    cal_te = cal_pipe.predict_proba(X_te)[:, 1]
    cal_test_050 = _compute_metrics(y_te, cal_te, threshold=0.50)

    def _round_dict(d: dict[str, Any]) -> dict[str, Any]:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in d.items()}

    return {
        "scheme": name,
        "splits": [
            {
                "split": sname,
                "total": int(len(idx)),
                "genuine": int(len(idx) - y[idx].sum()),
                "fraudulent": int(y[idx].sum()),
                "fraud_pct": round(float(y[idx].mean()) * 100, 2),
            }
            for sname, idx in (("train", tr_idx), ("val", va_idx), ("test", te_idx))
        ],
        "val_tuned_threshold": val_thr,
        "test_raw_at_0.50": _round_dict(raw_test_050),
        "test_raw_at_val_tuned_threshold": _round_dict(raw_test_valthr),
        "test_prior_adj_at_0.50": _round_dict(prior_test_050),
        "test_sigmoid_at_0.50": _round_dict(cal_test_050),
    }


def _render_markdown(report: dict[str, Any]) -> str:
    gs = report["grouping_stats"]
    exp = gs["exposure_in_original_v1_split"]
    lines = [
        "# JobShield AI — Phase 6D-2 Group-CV & Calibration Evaluation",
        "",
        f"> **Generated:** `{report['generated_at']}`  ",
        f"> **Dataset:** `{report['dataset']}` (`{gs['total_rows']}` deduplicated rows, `random_state={RANDOM_STATE}`)  ",
        "> **Scope:** Offline evaluation only — production artifacts, thresholds, and weights were **not** modified. No test labels were used for tuning.",
        "",
        "---",
        "",
        "## 1. Dual-Gate Near-Duplicate Grouping Summary",
        "",
        f"- **Exact merges:** `serving_hash={gs['exact_serving_hash_merges']}`, `alnum_norm={gs['alnum_norm_extra_merges']}`",
        f"- **Similarity gate:** `token_cosine(1,2) >= {gs['token_cosine_threshold']}` AND `word_jaccard >= {gs['word_jaccard_threshold']}` (max group size cap: `{gs['max_group_size_cap']}`)",
        f"- **Candidate pairs cross-exact:** `{gs['cosine_candidate_pairs_cross_exact']}` (`{gs['rejected_by_jaccard_gate']}` rejected by Jaccard gate)",
        f"- **Dual-gate merges applied:** `{gs['dual_gate_merges_applied']}` (`{gs['chaining_blocked_merges']}` blocked by size cap)",
        f"- **Total groups:** `{gs['total_groups']}` (`{gs['multi_row_groups']}` multi-row; top 10 sizes: `{gs['top_10_group_sizes']}`)",
        f"- **Size histogram:** `{gs['size_distribution']}`",
        f"- **Conflicting-label groups kept (not dropped):** `{gs['conflicting_label_groups_kept']}`",
        f"- **Original `v1.0` split exposure:** `{exp['cross_split_groups']}` cross-split groups; `val={exp['val_rows_with_train_match']} ({exp['val_fraud_with_train_match']} fraud)`, `test={exp['test_rows_with_train_match']} ({exp['test_fraud_with_train_match']} fraud)` match a row in `train`",
        "",
    ]
    if gs["conflicting_label_group_details"]:
        lines.append("### Flagged Conflicting-Label Groups (Anonymized)")
        lines.append("")
        lines.append("| Size | Genuine | Fraud | Original v1.0 Splits |")
        lines.append("| ---: | ---: | ---: | --- |")
        for item in gs["conflicting_label_group_details"]:
            lines.append(
                f"| {item['group_size']} | {item['genuine_count']} | {item['fraud_count']} | `{', '.join(item['orig_splits_present'])}` |"
            )
        lines.append("")

    for cv_key in ("cv_exact_serving_hash", "cv_dual_gate_grouped"):
        cv = report[cv_key]
        lines.extend(
            [
                "---",
                "",
                f"## 2. 5-Fold StratifiedGroupKFold CV — `{cv['scheme']}`",
                "",
                "| Fold | Total | Genuine | Fraud | Fraud % | Unique Groups |",
                "| ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for fd in cv["fold_distributions"]:
            lines.append(
                f"| {fd['fold']} | {fd['total']} | {fd['genuine']} | {fd['fraudulent']} | {fd['fraud_pct']:.2f}% | {fd['unique_groups']} |"
            )
        lines.extend(
            [
                "",
                "| Model / Calibration | Thr | Acc | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Prev | Mean Pred | CM Sum `(TN,FP,FN,TP)` |",
                "| --- | ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for mname, ms in cv["models"].items():
            cm = ms["confusion_matrix_sum"]
            lines.append(
                f"| `{mname}` | {ms['threshold']:.2f} "
                f"| {ms['accuracy']['mean']:.4f}±{ms['accuracy']['std']:.4f} "
                f"| {ms['precision']['mean']:.4f}±{ms['precision']['std']:.4f} "
                f"| {ms['recall']['mean']:.4f}±{ms['recall']['std']:.4f} "
                f"| {ms['f1']['mean']:.4f}±{ms['f1']['std']:.4f} "
                f"| {ms['pr_auc']['mean']:.4f}±{ms['pr_auc']['std']:.4f} "
                f"| {ms['roc_auc']['mean']:.4f}±{ms['roc_auc']['std']:.4f} "
                f"| {ms['brier']['mean']:.4f}±{ms['brier']['std']:.4f} "
                f"| {ms['log_loss']['mean']:.4f}±{ms['log_loss']['std']:.4f} "
                f"| {ms['ece_10bin']['mean']:.4f}±{ms['ece_10bin']['std']:.4f} "
                f"| {ms['fraud_prevalence']['mean']:.4f} "
                f"| {ms['mean_pred_prob']['mean']:.4f} "
                f"| `({cm['tn']},{cm['fp']},{cm['fn']},{cm['tp']})` |"
            )
        lines.append("")

    lines.extend(
        [
            "---",
            "",
            "## 3. Single 7/6 Split Comparison (`serving_hash` v1.0 vs. `dual_gate`)",
            "",
            "| Scheme | Eval Config | Thr | Acc | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Mean Pred | CM `(TN,FP,FN,TP)` |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
        ]
    )
    for sp_key in ("single_split_v1_serving_hash", "single_split_dual_gate"):
        sp = report[sp_key]
        for label, m in (
            ("raw@0.50", sp["test_raw_at_0.50"]),
            (f"raw@val_thr", sp["test_raw_at_val_tuned_threshold"]),
            ("prior_adj@0.50", sp["test_prior_adj_at_0.50"]),
            ("sigmoid@0.50", sp["test_sigmoid_at_0.50"]),
        ):
            lines.append(
                f"| `{sp['scheme']}` | `{label}` | {m['threshold']:.2f} | {m['accuracy']:.4f} | "
                f"{m['precision']:.4f} | {m['recall']:.4f} | {m['f1']:.4f} | "
                f"{m['pr_auc']:.4f} | {m['roc_auc']:.4f} | {m['brier']:.4f} | "
                f"{m['log_loss']:.4f} | {m['ece_10bin']:.4f} | {m['mean_pred_prob']:.4f} | "
                f"`({m['tn']},{m['fp']},{m['fn']},{m['tp']})` |"
            )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 6D-2 Group-CV & calibration evaluation")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD_OUT)
    args = parser.parse_args()

    t0 = time.time()
    print("Loading dataset via existing train._prepare_dataset()...", flush=True)
    df, prep_stats = _prepare_dataset(DATASET_PATH)
    orig_tr, orig_va, orig_te = _make_splits(df)
    orig_split_of = np.empty(len(df), dtype=object)
    orig_split_of[orig_tr] = "train"
    orig_split_of[orig_va] = "val"
    orig_split_of[orig_te] = "test"

    texts = df["serving_text"].to_numpy()
    y = df["fraudulent"].to_numpy()
    orig_groups = df["serving_hash"].to_numpy()

    print("Building dual-gate near-duplicate groups...", flush=True)
    dual_groups, grouping_stats = build_dual_gate_groups(
        serving_texts=texts.tolist(),
        serving_hashes=orig_groups.tolist(),
        labels=y,
        orig_split_of=orig_split_of,
    )
    print(
        f"Groups built: {grouping_stats['total_groups']} total "
        f"({grouping_stats['dual_gate_merges_applied']} dual-gate merges, "
        f"{grouping_stats['rejected_by_jaccard_gate']} rejected by Jaccard, "
        f"{grouping_stats['chaining_blocked_merges']} chaining-blocked, "
        f"{grouping_stats['conflicting_label_groups_kept']} conflicting kept).",
        flush=True,
    )

    print("Running 5-fold Group-CV on exact serving_hash grouping...", flush=True)
    cv_exact = _run_group_cv("exact_serving_hash", texts, y, orig_groups)

    print("Running 5-fold Group-CV on dual_gate grouping...", flush=True)
    cv_dual = _run_group_cv("dual_gate_grouped", texts, y, dual_groups)

    print("Running single 7/6 split comparisons...", flush=True)
    sp_orig = _run_single_7_6_split(
        "v1_serving_hash", texts, y, orig_groups, explicit_splits=(orig_tr, orig_va, orig_te)
    )
    sp_dual = _run_single_7_6_split("dual_gate_grouped", texts, y, dual_groups)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": DATASET_PATH.name,
        "random_state": RANDOM_STATE,
        "elapsed_seconds": round(time.time() - t0, 1),
        "preprocessing_stats": prep_stats,
        "grouping_stats": grouping_stats,
        "cv_exact_serving_hash": cv_exact,
        "cv_dual_gate_grouped": cv_dual,
        "single_split_v1_serving_hash": sp_orig,
        "single_split_dual_gate": sp_dual,
    }

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    args.md_out.write_text(_render_markdown(report), encoding="utf-8")
    print(f"DONE in {report['elapsed_seconds']}s -> {args.json_out} & {args.md_out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
