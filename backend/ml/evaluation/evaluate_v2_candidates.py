r"""Phase 6D-3 offline V2 candidate feature & calibrated-model exploration.

Evaluates candidates under the EXACT Phase 6D-2 dual-gate 5-fold StratifiedGroupKFold CV:
  - A_lr_balanced_raw           : v1.0 TF-IDF (serving_text) + balanced LogisticRegression
  - B_lr_balanced_sigmoid       : Candidate A + inner GroupKFold Platt/sigmoid calibration
  - C_text_plus_company_name    : SKIPPED / BLOCKED (`company_name` absent from EMSCAD CSV)
  - D_text_plus_struct_raw      : TF-IDF + 10 serving-compatible structured features + balanced LR
  - D_cal_text_plus_struct_sig  : Candidate D + inner GroupKFold Platt/sigmoid calibration

All vectorizers, scalers, estimators, and calibrators are fit STRICTLY inside each
training fold. Does NOT modify train.py, preprocess.py, ml_service.py, production
artifacts, thresholds, weights, or existing benchmark outputs.

Run from backend/:
    .\venv\Scripts\python.exe -m ml.evaluation.evaluate_v2_candidates
"""

from __future__ import annotations

import argparse
import html
import json
import re
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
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
from sklearn.preprocessing import StandardScaler

from app.models.analysis_model import (
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_HIGH_RISK,
    CLASSIFICATION_SUSPICIOUS,
    SOURCE_TYPE_TEXT,
)
from app.services.analysis_service import _combine_hybrid_result
from app.services.ml_service import MIN_TEXT_LENGTH_FOR_ML
from app.services.rules_engine import analyze_job_posting
from app.utils.analysis_validators import validate_analysis_payload
from ml.evaluation.evaluate_group_cv import (
    N_CV_FOLDS,
    N_INNER_CAL_FOLDS,
    build_dual_gate_groups,
)
from ml.training.preprocess import (
    SERVING_ALIGNED_COLUMNS,
    build_combined_text,
    safe_str,
)
from ml.training.train import (
    DATASET_PATH,
    RANDOM_STATE,
    TFIDF_CONFIG,
    _make_splits,
    _prepare_dataset,
)

EVAL_DIR = Path(__file__).resolve().parent
BENCHMARK_CASES_PATH = EVAL_DIR / "hybrid_benchmark_cases.json"
DEFAULT_JSON_OUT = EVAL_DIR / "v2_candidates_report.json"
DEFAULT_MD_OUT = EVAL_DIR / "v2_candidates_report.md"

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_BULLET_OR_LI_RE = re.compile(r"<\s*li\b|(?m:^\s*[-*•–—]\s+)", re.IGNORECASE)
_REQ_HEADING_RE = re.compile(r"\b(?:requirements?|qualifications?|required\s+skills?)\b", re.IGNORECASE)
_RESP_HEADING_RE = re.compile(r"\b(?:responsibilit(?:y|ies)|duties|what\s+you(?:'ll|\s+will)\s+do)\b", re.IGNORECASE)

STRUCT_FEATURE_NAMES: tuple[str, ...] = (
    "has_salary",
    "log_desc_chars",
    "log_desc_words",
    "log_title_words",
    "exclam_count",
    "uppercase_ratio",
    "url_token_count",
    "email_token_count",
    "phone_token_count",
    "digit_ratio",
    "has_list_format",
    "has_structured_headings",
)

RISKY_CLASSES = frozenset({CLASSIFICATION_SUSPICIOUS, CLASSIFICATION_HIGH_RISK})


def _strip_html_keep_case(raw: Any) -> str:
    text = safe_str(raw)
    if not text:
        return ""
    return re.sub(r"\s+", " ", _HTML_TAG_RE.sub(" ", html.unescape(text))).strip()


def extract_serving_structured_features(
    titles: list[Any],
    salaries: list[Any],
    descriptions: list[Any],
    cleaned_serving_texts: list[str],
) -> pd.DataFrame:
    """Derive 12 deterministic features available identically in EMSCAD and live API.

    Uses ONLY `title`, `salary_range`, and `description` — zero target info and
    zero unavailable EMSCAD columns (telecommuting, has_company_logo, has_questions,
    company_profile, etc.).
    """
    rows: list[tuple[float, ...]] = []
    for title_raw, sal_raw, desc_raw, clean_serv in zip(
        titles, salaries, descriptions, cleaned_serving_texts
    ):
        title_s = _strip_html_keep_case(title_raw)
        sal_s = safe_str(sal_raw)
        desc_orig = safe_str(desc_raw)
        desc_s = _strip_html_keep_case(desc_raw)
        combined_s = f"{title_s} {desc_s}".strip()

        has_salary = 1.0 if sal_s else 0.0
        log_desc_chars = float(np.log1p(len(desc_s)))
        log_desc_words = float(np.log1p(len(desc_s.split())))
        log_title_words = float(np.log1p(len(title_s.split())))
        exclam_count = float(min(combined_s.count("!"), 20))
        alpha_chars = [ch for ch in combined_s if ch.isalpha()]
        upper_ratio = (
            sum(1 for ch in alpha_chars if ch.isupper()) / len(alpha_chars)
            if alpha_chars
            else 0.0
        )
        url_cnt = float(min(clean_serv.count("__url__"), 10))
        email_cnt = float(min(clean_serv.count("__email__"), 10))
        phone_cnt = float(min(clean_serv.count("__phone__"), 10))
        digit_ratio = (
            sum(1 for ch in combined_s if ch.isdigit()) / len(combined_s)
            if combined_s
            else 0.0
        )
        has_list = 1.0 if _BULLET_OR_LI_RE.search(desc_orig) else 0.0
        has_headings = (
            1.0
            if (_REQ_HEADING_RE.search(desc_s) or _RESP_HEADING_RE.search(desc_s))
            else 0.0
        )

        rows.append(
            (
                has_salary,
                log_desc_chars,
                log_desc_words,
                log_title_words,
                exclam_count,
                upper_ratio,
                url_cnt,
                email_cnt,
                phone_cnt,
                digit_ratio,
                has_list,
                has_headings,
            )
        )
    return pd.DataFrame(rows, columns=list(STRUCT_FEATURE_NAMES))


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


def _build_text_pipeline() -> Pipeline:
    return Pipeline([("tfidf", _build_vectorizer()), ("clf", _build_lr())])


def _build_text_struct_pipeline() -> Pipeline:
    pre = ColumnTransformer(
        transformers=[
            ("tfidf", _build_vectorizer(), "serving_text"),
            ("struct", StandardScaler(), list(STRUCT_FEATURE_NAMES)),
        ],
        sparse_threshold=0.3,
    )
    return Pipeline([("features", pre), ("clf", _build_lr())])


def _ece_10bin(y_true: np.ndarray, y_proba: np.ndarray) -> float:
    bins = np.linspace(0.0, 1.0, 11)
    n = len(y_true)
    ece = 0.0
    for idx in range(10):
        lo, hi = bins[idx], bins[idx + 1]
        mask = (y_proba >= lo) & (y_proba <= hi if idx == 9 else y_proba < hi)
        if np.any(mask):
            ece += (mask.sum() / n) * abs(float(y_true[mask].mean()) - float(y_proba[mask].mean()))
    return float(ece)


def _metrics_at(y_true: np.ndarray, y_proba: np.ndarray, thr: float) -> dict[str, Any]:
    y_pred = (y_proba >= thr).astype(int)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
    p_clip = np.clip(y_proba, 1e-6, 1.0 - 1e-6)
    return {
        "threshold": round(float(thr), 4),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, zero_division=0)),
        "pr_auc": float(average_precision_score(y_true, y_proba)),
        "roc_auc": float(roc_auc_score(y_true, y_proba)),
        "brier": float(brier_score_loss(y_true, y_proba)),
        "log_loss": float(log_loss(y_true, p_clip, labels=[0, 1])),
        "ece_10bin": _ece_10bin(y_true, y_proba),
        "fraud_prevalence": float(y_true.mean()),
        "mean_pred_prob": float(y_proba.mean()),
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
    }


def _aggregate(fold_list: list[dict[str, Any]]) -> dict[str, Any]:
    keys = (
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
    out: dict[str, Any] = {"threshold": fold_list[0]["threshold"], "n_folds": len(fold_list)}
    for k in keys:
        vals = np.array([m[k] for m in fold_list], dtype=float)
        out[k] = {
            "mean": round(float(vals.mean()), 4),
            "std": round(float(vals.std(ddof=1)) if len(vals) > 1 else 0.0, 4),
        }
    tn = sum(m["tn"] for m in fold_list)
    fp = sum(m["fp"] for m in fold_list)
    fn = sum(m["fn"] for m in fold_list)
    tp = sum(m["tp"] for m in fold_list)
    out["confusion_matrix_sum"] = {
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
        "matrix": [[tn, fp], [fn, tp]],
    }
    return out


def _eval_on_synthetic_benchmark(
    model_name: str,
    fitted_model: Any,
    *,
    uses_struct: bool,
    cases: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run an offline in-memory candidate against Phase 6B synthetic benchmark cases."""
    hybrid_records: list[dict[str, Any]] = []
    ml_only_scores: dict[str, int] = {}
    ml_eligible = 0
    for case in cases:
        validated, err = validate_analysis_payload(case["input"])
        if err or validated is None:
            continue
        rules_res = analyze_job_posting(validated)
        final_res = dict(rules_res)
        if validated["source_type"] == SOURCE_TYPE_TEXT:
            clean_serv = build_combined_text(
                {
                    "title": validated["job_title"] or "",
                    "salary_range": validated["salary_range"] or "",
                    "description": validated["job_description"] or "",
                },
                SERVING_ALIGNED_COLUMNS,
            )
            if len(clean_serv) >= MIN_TEXT_LENGTH_FOR_ML:
                ml_eligible += 1
                if uses_struct:
                    s_df = extract_serving_structured_features(
                        [validated["job_title"]],
                        [validated["salary_range"]],
                        [validated["job_description"]],
                        [clean_serv],
                    )
                    s_df["serving_text"] = [clean_serv]
                    prob = float(fitted_model.predict_proba(s_df)[0][1])
                else:
                    prob = float(fitted_model.predict_proba([clean_serv])[0][1])
                prob_r = round(prob, 4)
                ml_sc = max(0, min(100, round(prob * 100)))
                ml_only_scores[case["id"]] = ml_sc
                final_res = _combine_hybrid_result(
                    rules_result=rules_res,
                    ml_prob=prob_r,
                    ml_score=ml_sc,
                    model_version=model_name,
                    advisory_threshold=0.50,
                    top_terms=[],
                    floor_threshold=0.69,
                )
        exp_cls = case["expected_classification"]
        pred_cls = final_res["classification"]
        hybrid_records.append(
            {
                "id": case["id"],
                "category": case["category"],
                "expected": exp_cls,
                "predicted": pred_cls,
                "expected_risky": exp_cls in RISKY_CLASSES,
                "predicted_risky": pred_cls in RISKY_CLASSES,
                "risk_score": int(final_res["risk_score"]),
                "ml_score": ml_only_scores.get(case["id"]),
            }
        )

    tn = sum(1 for r in hybrid_records if not r["expected_risky"] and not r["predicted_risky"])
    fp = sum(1 for r in hybrid_records if not r["expected_risky"] and r["predicted_risky"])
    fn = sum(1 for r in hybrid_records if r["expected_risky"] and not r["predicted_risky"])
    tp = sum(1 for r in hybrid_records if r["expected_risky"] and r["predicted_risky"])
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    exact_3 = sum(1 for r in hybrid_records if r["expected"] == r["predicted"])

    # Spot-check key diagnostic cases (clerical FPs + disclaimer + modern scam FNs)
    spotlight_ids = ("AD-01", "AD-02", "AD-03", "AD-04", "PD-01", "WT-03", "RF-04", "EW-01", "HR-01")
    spotlight = {
        r["id"]: {"risk": r["risk_score"], "ml": r["ml_score"], "pred": r["predicted"]}
        for r in hybrid_records
        if r["id"] in spotlight_ids
    }
    return {
        "model": model_name,
        "cases_total": len(hybrid_records),
        "ml_eligible_text_cases": ml_eligible,
        "binary_accuracy": round((tp + tn) / len(hybrid_records), 4),
        "binary_precision": round(prec, 4),
        "binary_recall": round(rec, 4),
        "binary_f1": round(f1, 4),
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
        "exact_3class_matches": exact_3,
        "exact_3class_accuracy": round(exact_3 / len(hybrid_records), 4),
        "spotlight": spotlight,
    }


def _render_md(report: dict[str, Any]) -> str:
    lines = [
        "# JobShield AI — Phase 6D-3 V2 Candidate Exploration Report",
        "",
        f"> **Generated:** `{report['generated_at']}`  ",
        f"> **Dataset:** `{report['dataset']}` (`{report['n_rows']}` rows, `{report['grouping_summary']['total_groups']}` dual-gate groups)  ",
        "> **Scope:** Strictly offline experiment. Production `serving_aligned_pipeline.joblib`, `metadata.json`, thresholds, and weights were **not** modified.",
        "",
        "---",
        "",
        "## 1. Candidate Summary & Feature Availability",
        "",
        "| Candidate | Status | Features | Calibration |",
        "| --- | --- | --- | --- |",
        "| `A_lr_balanced_raw` | Evaluated | `serving_text` TF-IDF (`30k`, `(1,2)`-grams) | None (balanced raw) |",
        "| `B_lr_balanced_sigmoid` | Evaluated | Same as A | Platt/sigmoid (`inner StratifiedGroupKFold(4)`) |",
        "| `C_text_plus_company_name` | **Blocked / Skipped** | `company_name` does **not** exist in `job_postings_train.csv` | n/a |",
        "| `D_text_plus_struct_raw` | Evaluated | `serving_text` TF-IDF + 12 serving-compatible structured features (`StandardScaler` per fold) | None (balanced raw) |",
        "| `D_cal_text_plus_struct_sigmoid` | Evaluated | Same as D | Platt/sigmoid (`inner StratifiedGroupKFold(4)`) |",
        "",
        "---",
        "",
        "## 2. 5-Fold Dual-Gate Group-CV Results (Mean ± Std)",
        "",
        "| Candidate | Thr | Acc | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | Prev | Mean Pred | CM Sum `(TN,FP,FN,TP)` |",
        "| --- | ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: | --- |",
    ]
    for label, ms in report["cv_results"].items():
        cm = ms["confusion_matrix_sum"]
        lines.append(
            f"| `{label}` | {ms['threshold']:.2f} "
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

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Synthetic Phase 6B Benchmark Diagnostics *(NOT real-world accuracy)*",
            "",
            "> Models below were fit in-memory on all `11,005` EMSCAD rows solely to compare behavior on the 39 synthetic cases (`33` ML-eligible text cases, `6` rules-only) using the untouched `_combine_hybrid_result()` (`advisory=0.50`, `floor=0.69`). Calibrated models use un-remapped `0.50`/`0.69` thresholds here to isolate raw score behavior.",
            "",
            "| Candidate | Bin Acc | Prec | Rec | F1 | FP | FN | Exact 3-Class | AD-01 (risk/ml) | AD-02 (risk/ml) | WT-03 (risk/ml) | RF-04 (risk/ml) | HR-01 (risk/ml) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- |",
        ]
    )
    for item in report["synthetic_benchmark"]:
        sp = item["spotlight"]
        lines.append(
            f"| `{item['model']}` | {item['binary_accuracy']:.4f} | {item['binary_precision']:.4f} | "
            f"{item['binary_recall']:.4f} | {item['binary_f1']:.4f} | {item['fp']} | {item['fn']} | "
            f"{item['exact_3class_matches']}/{item['cases_total']} "
            f"| {sp['AD-01']['risk']}/{sp['AD-01']['ml']} "
            f"| {sp['AD-02']['risk']}/{sp['AD-02']['ml']} "
            f"| {sp['WT-03']['risk']}/{sp['WT-03']['ml']} "
            f"| {sp['RF-04']['risk']}/{sp['RF-04']['ml']} "
            f"| {sp['HR-01']['risk']}/{sp['HR-01']['ml']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Structured Feature Means (Genuine vs. Fraudulent, Diagnostic Only)",
            "",
            "| Feature | Genuine Mean | Fraud Mean |",
            "| --- | ---: | ---: |",
        ]
    )
    for fname, vals in report["structured_feature_diagnostics"].items():
        lines.append(f"| `{fname}` | {vals['genuine_mean']:.4f} | {vals['fraud_mean']:.4f} |")

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    warnings.filterwarnings("ignore", category=FutureWarning)
    parser = argparse.ArgumentParser(description="Phase 6D-3 offline V2 candidate exploration")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD_OUT)
    args = parser.parse_args()

    t0 = time.time()
    print("Loading EMSCAD dataset (read-only)...", flush=True)
    df, _ = _prepare_dataset(DATASET_PATH)
    orig_tr, orig_va, orig_te = _make_splits(df)
    orig_split = np.empty(len(df), dtype=object)
    orig_split[orig_tr] = "train"
    orig_split[orig_va] = "val"
    orig_split[orig_te] = "test"

    texts = df["serving_text"].tolist()
    y = df["fraudulent"].to_numpy()
    orig_hashes = df["serving_hash"].tolist()

    print("Building Phase 6D-2 dual-gate groups...", flush=True)
    groups, gstats = build_dual_gate_groups(texts, orig_hashes, y, orig_split)

    struct_df = extract_serving_structured_features(
        df["title"].tolist(),
        df["salary_range"].tolist(),
        df["description"].tolist(),
        texts,
    )
    combined_df = struct_df.copy()
    combined_df["serving_text"] = texts
    texts_arr = np.array(texts, dtype=object)

    # Purely descriptive feature diagnostic (not used for feature selection on test labels)
    feat_diag = {
        col: {
            "genuine_mean": round(float(struct_df.loc[y == 0, col].mean()), 4),
            "fraud_mean": round(float(struct_df.loc[y == 1, col].mean()), 4),
        }
        for col in STRUCT_FEATURE_NAMES
    }

    sgkf = StratifiedGroupKFold(n_splits=N_CV_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    folds = list(sgkf.split(texts_arr, y, groups))
    fold_dist = [
        {
            "fold": idx + 1,
            "total": int(len(va)),
            "fraud": int(y[va].sum()),
            "fraud_pct": round(float(y[va].mean()) * 100, 2),
        }
        for idx, (_, va) in enumerate(folds)
    ]

    metrics: dict[str, list[dict[str, Any]]] = {
        "A_raw@0.50": [],
        "A_raw@0.69": [],
        "B_sigmoid@0.20": [],
        "B_sigmoid@0.25": [],
        "B_sigmoid@0.50": [],
        "D_struct_raw@0.50": [],
        "D_struct_raw@0.69": [],
        "D_cal_sigmoid@0.20": [],
        "D_cal_sigmoid@0.25": [],
        "D_cal_sigmoid@0.50": [],
    }

    for fold_idx, (tr, va) in enumerate(folds, start=1):
        assert set(groups[tr]).isdisjoint(set(groups[va]))
        print(f"Running fold {fold_idx}/{N_CV_FOLDS}...", flush=True)

        inner = list(
            StratifiedGroupKFold(
                n_splits=N_INNER_CAL_FOLDS, shuffle=True, random_state=RANDOM_STATE + fold_idx
            ).split(texts_arr[tr], y[tr], groups[tr])
        )

        # A: Raw balanced LR (v1.0)
        pipe_a = _build_text_pipeline()
        pipe_a.fit(texts_arr[tr], y[tr])
        pa = pipe_a.predict_proba(texts_arr[va])[:, 1]
        metrics["A_raw@0.50"].append(_metrics_at(y[va], pa, 0.50))
        metrics["A_raw@0.69"].append(_metrics_at(y[va], pa, 0.69))

        # B: Sigmoid-calibrated text LR
        cal_b = CalibratedClassifierCV(_build_text_pipeline(), method="sigmoid", cv=inner)
        cal_b.fit(texts_arr[tr], y[tr])
        pb = cal_b.predict_proba(texts_arr[va])[:, 1]
        for thr in (0.20, 0.25, 0.50):
            metrics[f"B_sigmoid@{thr:.2f}"].append(_metrics_at(y[va], pb, thr))

        # D: Raw balanced LR + 12 serving-compatible structured features
        X_tr_d = combined_df.iloc[tr]
        X_va_d = combined_df.iloc[va]
        pipe_d = _build_text_struct_pipeline()
        pipe_d.fit(X_tr_d, y[tr])
        pd_prob = pipe_d.predict_proba(X_va_d)[:, 1]
        metrics["D_struct_raw@0.50"].append(_metrics_at(y[va], pd_prob, 0.50))
        metrics["D_struct_raw@0.69"].append(_metrics_at(y[va], pd_prob, 0.69))

        # D-cal: Sigmoid-calibrated text + structured features LR
        cal_d = CalibratedClassifierCV(_build_text_struct_pipeline(), method="sigmoid", cv=inner)
        cal_d.fit(X_tr_d, y[tr])
        pd_cal = cal_d.predict_proba(X_va_d)[:, 1]
        for thr in (0.20, 0.25, 0.50):
            metrics[f"D_cal_sigmoid@{thr:.2f}"].append(_metrics_at(y[va], pd_cal, thr))

    cv_results = {k: _aggregate(v) for k, v in metrics.items()}

    # Synthetic benchmark diagnostics (in-memory only, never persisted as model artifact)
    print("Evaluating candidates on Phase 6B synthetic benchmark (in-memory)...", flush=True)
    bench_cases = json.loads(BENCHMARK_CASES_PATH.read_text(encoding="utf-8"))["cases"]
    inner_full = list(
        StratifiedGroupKFold(n_splits=N_INNER_CAL_FOLDS, shuffle=True, random_state=RANDOM_STATE).split(
            texts_arr, y, groups
        )
    )
    full_a = _build_text_pipeline().fit(texts_arr, y)
    full_b = CalibratedClassifierCV(_build_text_pipeline(), method="sigmoid", cv=inner_full).fit(texts_arr, y)
    full_d = _build_text_struct_pipeline().fit(combined_df, y)
    full_d_cal = CalibratedClassifierCV(_build_text_struct_pipeline(), method="sigmoid", cv=inner_full).fit(combined_df, y)

    synth_results = [
        _eval_on_synthetic_benchmark("A_lr_balanced_raw", full_a, uses_struct=False, cases=bench_cases),
        _eval_on_synthetic_benchmark("B_lr_balanced_sigmoid", full_b, uses_struct=False, cases=bench_cases),
        _eval_on_synthetic_benchmark("D_text_plus_struct_raw", full_d, uses_struct=True, cases=bench_cases),
        _eval_on_synthetic_benchmark("D_cal_text_plus_struct_sigmoid", full_d_cal, uses_struct=True, cases=bench_cases),
    ]

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": DATASET_PATH.name,
        "n_rows": len(df),
        "elapsed_seconds": round(time.time() - t0, 1),
        "grouping_summary": {
            "total_groups": gstats["total_groups"],
            "chaining_blocked_merges": gstats["chaining_blocked_merges"],
            "max_group_size_cap": gstats["max_group_size_cap"],
            "conflicting_label_groups_kept": gstats["conflicting_label_groups_kept"],
        },
        "candidate_c_status": "BLOCKED: company_name column is absent from job_postings_train.csv (only company_profile bio prose exists, which POST /api/analyses does not collect).",
        "structured_features": list(STRUCT_FEATURE_NAMES),
        "structured_feature_diagnostics": feat_diag,
        "fold_distributions": fold_dist,
        "cv_results": cv_results,
        "synthetic_benchmark": synth_results,
    }

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    args.md_out.write_text(_render_md(report), encoding="utf-8")
    print(f"DONE in {report['elapsed_seconds']}s -> {args.json_out} & {args.md_out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
