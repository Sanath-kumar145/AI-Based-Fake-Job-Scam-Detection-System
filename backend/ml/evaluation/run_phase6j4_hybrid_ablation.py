r"""Phase 6J-4 — Offline Hybrid ML + Rules Scoring Improvement Audit.

Strictly offline, read-only experimentation comparing the active V1 hybrid
scoring formula (`analysis_service._combine_hybrid_result`) against 6
principled scoring alternatives across:
  1. Phase 6B synthetic diagnostic benchmark (`39` cases, separate).
  2. Phase 6F modern synthetic diagnostic benchmark (`27` scored cases, separate).
  3. EMSCAD V2 candidate validation (`1,572` rows) & post-selection untouched
     test (`1,572` rows) using text-only rules + V2 shadow raw LR (separate;
     metadata fields `website`/`contact_email`/`application_link` absent in EMSCAD).

NEVER modifies production inference code, weights, thresholds, V1/V2 artifacts,
datasets, or existing benchmark records. Outputs saved strictly under
`backend/ml/artifacts/phase6j4/` (gitignored) and `backend/ml/reports/`.

Run from backend/:
    .\venv\Scripts\python.exe -m ml.evaluation.run_phase6j4_hybrid_ablation
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score

from app.models.analysis_model import (
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_HIGH_RISK,
    CLASSIFICATION_SUSPICIOUS,
)
from app.services.analysis_service import (
    _HYBRID_WEIGHTS,
    _combine_hybrid_result,
    _extract_factor_score,
)
from app.services.rules_engine import analyze_job_posting
from app.utils.analysis_validators import validate_analysis_payload
from ml.evaluation.evaluation_harness import PHASE6B_CASES_PATH, PHASE6F_CASES_PATH
from ml.training.prepare_v2_dataset import CANDIDATE_CSV_PATH, DATASET_VERSION, compute_sha256
from ml.training.preprocess import build_combined_text, SERVING_ALIGNED_COLUMNS
from ml.training.train import ARTIFACTS_DIR
from ml.training.train_v2_shadow import RAW_ARTIFACT_PATH

PHASE6J4_ARTIFACTS_DIR = ARTIFACTS_DIR / "phase6j4"
RAW_RESULTS_PATH = PHASE6J4_ARTIFACTS_DIR / "phase6j4_results_raw.json"
REPORT_JSON_PATH = Path(__file__).resolve().parent.parent / "reports" / "phase6j4_hybrid_scoring_report.json"
REPORT_MD_PATH = Path(__file__).resolve().parent.parent / "reports" / "phase6j4_hybrid_scoring_report.md"

V1_SERVING_ARTIFACT = ARTIFACTS_DIR / "serving_aligned_pipeline.joblib"

_STRONG_CATEGORIES = frozenset(
    {
        "Payment Demand",
        "Untraceable Payment",
        "Check Fraud Pattern",
        "Reshipping Mule Pattern",
        "Identity Theft Risk",
    }
)
_ADVISORY_THR = 0.50
_V1_FLOOR_THR = 0.69


def _assert_phase6j4_path(target: Path) -> None:
    resolved = target.resolve()
    if PHASE6J4_ARTIFACTS_DIR.resolve() not in resolved.parents:
        raise RuntimeError(f"Refusing to write outside phase6j4/: {resolved}")


def _classify(score: int) -> str:
    if score >= 70:
        return CLASSIFICATION_HIGH_RISK
    if score >= 40:
        return CLASSIFICATION_SUSPICIOUS
    return CLASSIFICATION_GENUINE


def _extract_signals(rules_result: dict[str, Any]) -> dict[str, Any]:
    breakdown = list(rules_result.get("feature_breakdown", []))
    kws = rules_result.get("flagged_keywords", [])
    strong_hits = [k for k in kws if k.get("category") in _STRONG_CATEGORIES]
    payment_hits = [
        k
        for k in kws
        if k.get("category") in {"Payment Demand", "Untraceable Payment", "Check Fraud Pattern"}
    ]
    email_score = _extract_factor_score(breakdown, "Email Credibility")
    contact_score = _extract_factor_score(breakdown, "Contact Channel Risk")
    return {
        "keyword_score": _extract_factor_score(breakdown, "Rule-Based Scam Keywords"),
        "url_score": _extract_factor_score(breakdown, "URL & Domain Metadata"),
        "email_score": email_score,
        "salary_score": _extract_factor_score(breakdown, "Salary Anomaly Rules"),
        "contact_score": contact_score,
        "rules_score": int(rules_result.get("risk_score", 0)),
        "has_strong_hit": bool(strong_hits),
        "has_payment_hit": bool(payment_hits),
        "strong_hit_count": len(strong_hits),
        "has_unverified_channel": email_score >= 65 or contact_score >= 80,
    }


def _score_h0_baseline(rules_result: dict[str, Any], ml_prob: float | None) -> tuple[int, str]:
    if ml_prob is None:
        return int(rules_result["risk_score"]), str(rules_result["classification"])
    ml_score = round(ml_prob * 100)
    res = _combine_hybrid_result(
        rules_result, ml_prob, ml_score, "emscad-tfidf-v1.0", _ADVISORY_THR, [], _V1_FLOOR_THR
    )
    return int(res["risk_score"]), str(res["classification"])


def _score_h1_strong_evidence_floor(rules_result: dict[str, Any], ml_prob: float | None) -> tuple[int, str]:
    """H0 + active non-negated critical payment/identity/mule evidence floor at 40."""
    score, _ = _score_h0_baseline(rules_result, ml_prob)
    sig = _extract_signals(rules_result)
    if sig["has_strong_hit"]:
        score = max(score, 40)
    score = max(0, min(100, score))
    return score, _classify(score)


def _score_h2_dup_suppression(rules_result: dict[str, Any], ml_prob: float | None) -> tuple[int, str]:
    """H0 without double-counting free consumer email inside contact_score=64."""
    if ml_prob is None:
        return int(rules_result["risk_score"]), str(rules_result["classification"])
    sig = _extract_signals(rules_result)
    ml_score = round(ml_prob * 100)
    adj_contact = sig["contact_score"] if sig["contact_score"] >= 80 else 10
    text_risk = max(ml_score, sig["keyword_score"])
    bonus = 12 if sig["has_payment_hit"] and sig["has_unverified_channel"] else 0
    raw = (
        text_risk * _HYBRID_WEIGHTS["text"]
        + sig["url_score"] * _HYBRID_WEIGHTS["url"]
        + sig["email_score"] * _HYBRID_WEIGHTS["email"]
        + sig["salary_score"] * _HYBRID_WEIGHTS["salary"]
        + adj_contact * _HYBRID_WEIGHTS["contact"]
        + bonus
    )
    if ml_prob >= _V1_FLOOR_THR:
        ml_floor = 40 + (ml_score - round(_V1_FLOOR_THR * 100)) * 0.60
        raw = max(raw, ml_floor)
        if sig["rules_score"] < 40:
            raw = min(raw, 69)
    score = max(0, min(100, round(raw)))
    return score, _classify(score)


def _score_h3_weak_vs_strong_guard(rules_result: dict[str, Any], ml_prob: float | None) -> tuple[int, str]:
    """Suppress ML-only Suspicious floor when rules show zero corroboration (rules<15 and ml<0.85)."""
    if ml_prob is None:
        return int(rules_result["risk_score"]), str(rules_result["classification"])
    sig = _extract_signals(rules_result)
    ml_score = round(ml_prob * 100)
    text_risk = max(ml_score, sig["keyword_score"])
    bonus = 12 if sig["has_payment_hit"] and sig["has_unverified_channel"] else 0
    raw = (
        text_risk * _HYBRID_WEIGHTS["text"]
        + sig["url_score"] * _HYBRID_WEIGHTS["url"]
        + sig["email_score"] * _HYBRID_WEIGHTS["email"]
        + sig["salary_score"] * _HYBRID_WEIGHTS["salary"]
        + sig["contact_score"] * _HYBRID_WEIGHTS["contact"]
        + bonus
    )
    if ml_prob >= _V1_FLOOR_THR and (sig["rules_score"] >= 15 or ml_prob >= 0.85):
        ml_floor = 40 + (ml_score - round(_V1_FLOOR_THR * 100)) * 0.60
        raw = max(raw, ml_floor)
        if sig["rules_score"] < 40:
            raw = min(raw, 69)
    score = max(0, min(100, round(raw)))
    return score, _classify(score)


def _score_h4_confidence_blend(rules_result: dict[str, Any], ml_prob: float | None) -> tuple[int, str]:
    """Confidence-aware blend: moderate ML (0.40-0.84) blended 50/50 with keywords unless rules corroborates."""
    if ml_prob is None:
        return int(rules_result["risk_score"]), str(rules_result["classification"])
    sig = _extract_signals(rules_result)
    ml_score = round(ml_prob * 100)
    if 0.40 <= ml_prob < 0.85 and sig["rules_score"] < 20:
        text_risk = round(0.5 * ml_score + 0.5 * sig["keyword_score"])
    else:
        text_risk = max(ml_score, sig["keyword_score"])
    bonus = 12 if sig["has_payment_hit"] and sig["has_unverified_channel"] else 0
    raw = (
        text_risk * _HYBRID_WEIGHTS["text"]
        + sig["url_score"] * _HYBRID_WEIGHTS["url"]
        + sig["email_score"] * _HYBRID_WEIGHTS["email"]
        + sig["salary_score"] * _HYBRID_WEIGHTS["salary"]
        + sig["contact_score"] * _HYBRID_WEIGHTS["contact"]
        + bonus
    )
    if ml_prob >= 0.85:
        raw = min(69, max(raw, 40)) if sig["rules_score"] < 40 else max(raw, 40)
    score = max(0, min(100, round(raw)))
    return score, _classify(score)


def _score_h5_missing_neutral(rules_result: dict[str, Any], ml_prob: float | None) -> tuple[int, str]:
    """Treat absent email/salary baseline penalties (35/10) neutrally (0) inside hybrid score."""
    if ml_prob is None:
        return int(rules_result["risk_score"]), str(rules_result["classification"])
    sig = _extract_signals(rules_result)
    ml_score = round(ml_prob * 100)
    adj_email = 0 if sig["email_score"] == 35 else sig["email_score"]
    adj_salary = 0 if sig["salary_score"] == 10 else sig["salary_score"]
    text_risk = max(ml_score, sig["keyword_score"])
    bonus = 12 if sig["has_payment_hit"] and sig["has_unverified_channel"] else 0
    raw = (
        text_risk * _HYBRID_WEIGHTS["text"]
        + sig["url_score"] * _HYBRID_WEIGHTS["url"]
        + adj_email * _HYBRID_WEIGHTS["email"]
        + adj_salary * _HYBRID_WEIGHTS["salary"]
        + sig["contact_score"] * _HYBRID_WEIGHTS["contact"]
        + bonus
    )
    if ml_prob >= _V1_FLOOR_THR:
        ml_floor = 40 + (ml_score - round(_V1_FLOOR_THR * 100)) * 0.60
        raw = max(raw, ml_floor)
        if sig["rules_score"] < 40:
            raw = min(raw, 69)
    score = max(0, min(100, round(raw)))
    return score, _classify(score)


def _score_h6_combined(rules_result: dict[str, Any], ml_prob: float | None) -> tuple[int, str]:
    """Combine H1 (strong active evidence floor) + H2 (no free-email dup count) + H3 (ML-only guard)."""
    score, _ = _score_h2_dup_suppression(rules_result, ml_prob)
    sig = _extract_signals(rules_result)
    if ml_prob is not None and ml_prob >= _V1_FLOOR_THR and sig["rules_score"] < 15 and ml_prob < 0.85:
        # Remove uncorroborated ML-only floor
        ml_score = round(ml_prob * 100)
        adj_contact = sig["contact_score"] if sig["contact_score"] >= 80 else 10
        raw = (
            max(ml_score, sig["keyword_score"]) * _HYBRID_WEIGHTS["text"]
            + sig["url_score"] * _HYBRID_WEIGHTS["url"]
            + sig["email_score"] * _HYBRID_WEIGHTS["email"]
            + sig["salary_score"] * _HYBRID_WEIGHTS["salary"]
            + adj_contact * _HYBRID_WEIGHTS["contact"]
        )
        score = round(raw)
    if sig["has_strong_hit"]:
        score = max(score, 40)
    score = max(0, min(100, score))
    return score, _classify(score)


STRATEGIES: dict[str, Callable[[dict[str, Any], float | None], tuple[int, str]]] = {
    "H0_current_v1_baseline": _score_h0_baseline,
    "H1_strong_evidence_floor": _score_h1_strong_evidence_floor,
    "H2_duplicate_signal_suppression": _score_h2_dup_suppression,
    "H3_weak_vs_strong_ml_guard": _score_h3_weak_vs_strong_guard,
    "H4_confidence_aware_blend": _score_h4_confidence_blend,
    "H5_missing_signal_neutral": _score_h5_missing_neutral,
    "H6_combined_h1_h2_h3": _score_h6_combined,
}


def _eval_synthetic_suite(
    cases_path: Path,
    v1_model: Any,
    strategy_fn: Callable[[dict[str, Any], float | None], tuple[int, str]],
) -> dict[str, Any]:
    raw = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = raw["cases"]

    y_true: list[int] = []
    y_pred: list[int] = []
    scores: list[int] = []
    exact_3 = 0
    fp_ids: list[str] = []
    fn_ids: list[str] = []
    by_cat: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "fp": 0, "fn": 0, "exact3": 0})
    times_ms: list[float] = []

    for c in cases:
        validated, err = validate_analysis_payload(c["input"])
        assert err is None and validated is not None, f"Invalid case {c['id']}: {err}"
        t0 = time.perf_counter()
        rules_res = analyze_job_posting(validated)
        is_text = validated["source_type"] == "text"
        desc = (validated.get("job_description") or "").strip()
        ml_prob: float | None = None
        if is_text and len(desc) >= 25:
            row = {col: (validated.get("job_title") if col == "title" else validated.get("salary_range") if col == "salary_range" else validated.get("job_description")) or "" for col in SERVING_ALIGNED_COLUMNS}
            comb = build_combined_text(row, SERVING_ALIGNED_COLUMNS)
            if len(comb.strip()) >= 25:
                ml_prob = float(v1_model.predict_proba([comb])[0, 1])
        score, cls = strategy_fn(rules_res, ml_prob)
        times_ms.append((time.perf_counter() - t0) * 1000.0)

        exp_lbl = (
            int(c["expected_label"])
            if "expected_label" in c
            else (0 if c["expected_classification"] == CLASSIFICATION_GENUINE else 1)
        )
        pred_lbl = 0 if cls == CLASSIFICATION_GENUINE else 1
        y_true.append(exp_lbl)
        y_pred.append(pred_lbl)
        scores.append(score)

        cat = str(c["category"])
        by_cat[cat]["total"] += 1
        if cls == c["expected_classification"]:
            exact_3 += 1
            by_cat[cat]["exact3"] += 1
        if exp_lbl == 0 and pred_lbl == 1:
            fp_ids.append(str(c["id"]))
            by_cat[cat]["fp"] += 1
        elif exp_lbl == 1 and pred_lbl == 0:
            fn_ids.append(str(c["id"]))
            by_cat[cat]["fn"] += 1

    yt = np.array(y_true)
    yp = np.array(y_pred)
    sc = np.array(scores) / 100.0
    arr_t = np.array(times_ms)
    return {
        "is_synthetic_diagnostic": True,
        "total": len(cases),
        "precision": round(float(precision_score(yt, yp, zero_division=0)), 4),
        "recall": round(float(recall_score(yt, yp, zero_division=0)), 4),
        "f1": round(float(f1_score(yt, yp, zero_division=0)), 4),
        "pr_auc": round(float(average_precision_score(yt, sc)), 4),
        "fp": len(fp_ids),
        "fn": len(fn_ids),
        "fp_ids": fp_ids,
        "fn_ids": fn_ids,
        "exact_3class": f"{exact_3}/{len(cases)}",
        "exact_3class_rate": round(exact_3 / len(cases), 4),
        "latency_p50_ms": round(float(np.percentile(arr_t, 50)), 3),
        "latency_p95_ms": round(float(np.percentile(arr_t, 95)), 3),
        "by_category": dict(by_cat),
    }


def _eval_emscad_split(
    split_df: pd.DataFrame,
    rules_cache: list[dict[str, Any]],
    ml_probs: np.ndarray,
    strategy_fn: Callable[[dict[str, Any], float | None], tuple[int, str]],
) -> dict[str, Any]:
    y_true = split_df["fraudulent"].astype(int).to_numpy()
    y_pred = np.zeros(len(split_df), dtype=int)
    scores = np.zeros(len(split_df), dtype=np.float64)
    for i, (r_res, mp) in enumerate(zip(rules_cache, ml_probs)):
        sc, cls = strategy_fn(r_res, float(mp))
        scores[i] = sc / 100.0
        y_pred[i] = 0 if cls == CLASSIFICATION_GENUINE else 1
    fp = int(((y_true == 0) & (y_pred == 1)).sum())
    fn = int(((y_true == 1) & (y_pred == 0)).sum())
    return {
        "total": int(len(split_df)),
        "metadata_available": False,
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "pr_auc": round(float(average_precision_score(y_true, scores)), 4),
        "fp": fp,
        "fn": fn,
    }


def _precompute_emscad_rules(split_df: pd.DataFrame) -> list[dict[str, Any]]:
    cached: list[dict[str, Any]] = []
    for row in split_df.itertuples(index=False):
        payload = {
            "source_type": "text",
            "job_title": str(getattr(row, "title", "") or "")[:180],
            "company_name": "",
            "website": "",
            "contact_email": "",
            "salary_range": str(getattr(row, "salary_range", "") or "")[:120],
            "application_link": "",
            "job_description": str(getattr(row, "description", "") or "")[:12000],
            "job_url": "",
        }
        validated, err = validate_analysis_payload(payload)
        if err or validated is None:
            cached.append({"risk_score": 0, "classification": CLASSIFICATION_GENUINE, "feature_breakdown": [], "flagged_keywords": []})
        else:
            cached.append(analyze_job_posting(validated))
    return cached


def _render_md(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 6J-4 — Hybrid ML + Rules Scoring Improvement Audit",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        "- **Mode:** Offline evaluation & experimentation only. Zero production weights, thresholds, or inference code modified.",
        "- **Synthetic Disclaimer:** Phase 6B (`39` cases) and Phase 6F (`27` cases) are **synthetic diagnostic suites** evaluated separately from EMSCAD (`2012–2014`) and MUST NOT be merged or claimed as real-world performance.",
        "",
        "---",
        "",
        "## 1. Audited Live Scoring Architecture",
        "",
        "- **Active Hybrid (`analysis_service._combine_hybrid_result`):** `text=0.45` (`max(ml_score, keyword_score)`), `url=0.25`, `email=0.15`, `salary=0.07`, `contact=0.08`, `+12` payment bonus when critical payment flag co-occurs with `email>=65` or `contact>=80`. Soft Suspicious floor `40 + (ml_score - 69)*0.60` when `ml_prob >= 0.69`, capped at `69` if `rules_score < 40`. Advisory warning at `ml_prob >= 0.50`.",
        "- **Rules Engine (`rules_engine.py`):** Text mode `keyword=0.42, url=0.23, email=0.15, salary=0.12, contact=0.08` (`+12` bonus); URL-only mode `url=0.65, email=0.20, contact=0.15`. Word-boundary + clause-scoped negation.",
        "- **Confirmed Structural Friction:** (1) `contact_risk=64` duplicates `email_score=82` on free consumer email; (2) `ml_floor` forces `AD-01`/`AD-02` (`rules=5`) straight into `Suspicious`; (3) active single critical payment keywords (`M2-RA-02`, `RF-04`) drop to `13–15/100` when domain/email match.",
        "",
        "---",
        "",
        "## 2. Synthetic Diagnostic Benchmark Results *(Separate — NOT Real-World Accuracy)*",
        "",
        "### A. Phase 6B Synthetic (`n=39`)",
        "",
        "| Strategy | Prec | Rec | F1 | PR-AUC | Exact 3-Class | FP | FN | FP IDs | FN IDs | p50 (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|",
    ]
    for name, res in report["phase6b_synthetic"].items():
        lines.append(
            f"| `{name}` | {res['precision']:.4f} | {res['recall']:.4f} | {res['f1']:.4f} | {res['pr_auc']:.4f} | "
            f"`{res['exact_3class']}` | {res['fp']} | {res['fn']} | {', '.join(res['fp_ids']) or '—'} | {', '.join(res['fn_ids']) or '—'} | {res['latency_p50_ms']:.3f} |"
        )

    lines.extend(
        [
            "",
            "### B. Phase 6F Modern Synthetic (`n=27` scored)",
            "",
            "| Strategy | Prec | Rec | F1 | PR-AUC | Exact 3-Class | FP | FN | FP IDs | FN IDs | p50 (ms) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|",
        ]
    )
    for name, res in report["phase6f_modern_synthetic"].items():
        lines.append(
            f"| `{name}` | {res['precision']:.4f} | {res['recall']:.4f} | {res['f1']:.4f} | {res['pr_auc']:.4f} | "
            f"`{res['exact_3class']}` | {res['fp']} | {res['fn']} | {', '.join(res['fp_ids']) or '—'} | {', '.join(res['fn_ids']) or '—'} | {res['latency_p50_ms']:.3f} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. EMSCAD V2 Text-Only Evaluation *(Metadata Absent — Separate)*",
            "",
            "### Validation (`n=1,572`)",
            "",
            "| Strategy | Prec | Rec | F1 | PR-AUC | FP | FN |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, res in report["emscad_validation_text_only"].items():
        lines.append(f"| `{name}` | {res['precision']:.4f} | {res['recall']:.4f} | {res['f1']:.4f} | {res['pr_auc']:.4f} | {res['fp']} | {res['fn']} |")

    lines.extend(
        [
            "",
            "### Post-Selection Untouched Held-Out Test (`n=1,572`)",
            "",
            "| Strategy | Prec | Rec | F1 | PR-AUC | FP | FN |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, res in report["emscad_test_text_only_post_selection"].items():
        lines.append(f"| `{name}` | {res['precision']:.4f} | {res['recall']:.4f} | {res['f1']:.4f} | {res['pr_auc']:.4f} | {res['fp']} | {res['fn']} |")

    dec = report["candidate_decision"]
    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Candidate Decision",
            "",
            f"- **Decision:** **`{dec['decision']}`**",
            f"- **Rationale:** {dec['rationale']}",
            "",
            "---",
            "",
            "## 5. Limitations",
            "",
            "- EMSCAD lacks `company_name`, `website`, `contact_email`, `application_link`, and `job_url`; metadata rules cannot be validated on EMSCAD.",
            "- Phase 6B (`39`) and Phase 6F (`27`) are small, author-written synthetic diagnostic suites and cannot establish real-world production weights.",
            "- Production V1 hybrid scoring remains active and unchanged.",
            "",
        ]
    )
    return "\n".join(lines)


def run_phase6j4() -> dict[str, Any]:
    v1_model = joblib.load(V1_SERVING_ARTIFACT)
    v2_raw_model = joblib.load(RAW_ARTIFACT_PATH)
    df = pd.read_csv(CANDIDATE_CSV_PATH)
    val_df = df[df["split"] == "validation"].reset_index(drop=True)
    test_df = df[df["split"] == "test"].reset_index(drop=True)

    # Precompute rules + V2 raw ML probabilities once on EMSCAD validation & test
    val_rules = _precompute_emscad_rules(val_df)
    test_rules = _precompute_emscad_rules(test_df)
    val_probs = v2_raw_model.predict_proba(val_df["serving_text"].fillna("").astype(str).to_numpy())[:, 1]
    test_probs = v2_raw_model.predict_proba(test_df["serving_text"].fillna("").astype(str).to_numpy())[:, 1]

    res_6b: dict[str, Any] = {}
    res_6f: dict[str, Any] = {}
    res_emscad_val: dict[str, Any] = {}
    for name, fn in STRATEGIES.items():
        res_6b[name] = _eval_synthetic_suite(PHASE6B_CASES_PATH, v1_model, fn)
        res_6f[name] = _eval_synthetic_suite(PHASE6F_CASES_PATH, v1_model, fn)
        res_emscad_val[name] = _eval_emscad_split(val_df, val_rules, val_probs, fn)

    # Decision made strictly on synthetic diagnostics + EMSCAD validation (BEFORE test evaluation)
    base_6b, base_6f, base_val = res_6b["H0_current_v1_baseline"], res_6f["H0_current_v1_baseline"], res_emscad_val["H0_current_v1_baseline"]
    h6_6b, h6_6f, h6_val = res_6b["H6_combined_h1_h2_h3"], res_6f["H6_combined_h1_h2_h3"], res_emscad_val["H6_combined_h1_h2_h3"]
    beats_all = (
        h6_6b["f1"] > base_6b["f1"]
        and h6_6f["f1"] > base_6f["f1"]
        and h6_val["f1"] >= base_val["f1"]
        and h6_val["fp"] <= base_val["fp"]
    )
    decision_str = (
        "RECOMMEND_H6_FOR_INDEPENDENT_VALIDATION"
        if beats_all
        else "RETAIN_EXISTING_HYBRID_SCORING"
    )
    decision = {
        "decision": decision_str,
        "activated_in_production": False,
        "h6_vs_h0_phase6b_f1_delta": round(h6_6b["f1"] - base_6b["f1"], 4),
        "h6_vs_h0_phase6f_f1_delta": round(h6_6f["f1"] - base_6f["f1"], 4),
        "h6_vs_h0_emscad_val_f1_delta": round(h6_val["f1"] - base_val["f1"], 4),
        "rationale": (
            f"H6 vs H0: Phase 6B F1 {base_6b['f1']:.4f}->{h6_6b['f1']:.4f}, "
            f"Phase 6F F1 {base_6f['f1']:.4f}->{h6_6f['f1']:.4f}, "
            f"EMSCAD val F1 {base_val['f1']:.4f}->{h6_val['f1']:.4f} (FP {base_val['fp']}->{h6_val['fp']}). "
            + (
                "H6 improves both synthetic diagnostic suites without EMSCAD validation regression; recommend testing on independent modern real-world data before any production change."
                if beats_all
                else "Results across synthetic suites and EMSCAD validation are mixed/inconclusive; retain existing hybrid scoring without modification."
            )
        ),
    }

    # Post-selection single check on untouched held-out EMSCAD test (baseline + H6 only)
    res_emscad_test = {
        "H0_current_v1_baseline": _eval_emscad_split(test_df, test_rules, test_probs, STRATEGIES["H0_current_v1_baseline"]),
        "H6_combined_h1_h2_h3": _eval_emscad_split(test_df, test_rules, test_probs, STRATEGIES["H6_combined_h1_h2_h3"]),
    }

    report: dict[str, Any] = {
        "milestone": "Phase 6J-4",
        "title": "Hybrid ML + Rules Scoring Improvement Audit",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "version": DATASET_VERSION,
            "candidate_csv_sha256": compute_sha256(CANDIDATE_CSV_PATH),
        },
        "phase6b_synthetic": res_6b,
        "phase6f_modern_synthetic": res_6f,
        "emscad_validation_text_only": res_emscad_val,
        "emscad_test_text_only_post_selection": res_emscad_test,
        "candidate_decision": decision,
        "production_unchanged": True,
        "v1_v2_artifacts_unchanged": True,
        "existing_benchmarks_unchanged": True,
    }

    PHASE6J4_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    _assert_phase6j4_path(RAW_RESULTS_PATH)
    RAW_RESULTS_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_MD_PATH.write_text(_render_md(report), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = run_phase6j4()
    print(f"Phase 6J-4 complete | decision={out['candidate_decision']['decision']}")
