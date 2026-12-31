r"""Phase 6B-1 offline benchmark evaluator for the JobShield AI hybrid detector.

Evaluates the EXISTING untouched detection pipeline:
  1. validate_analysis_payload() from app.utils.analysis_validators
  2. analyze_job_posting()       from app.services.rules_engine
  3. predict_job_scam()          from app.services.ml_service (active serving artifact)
  4. _combine_hybrid_result()    from app.services.analysis_service

Does NOT connect to MongoDB, does NOT modify production code/models/thresholds,
and does NOT tune anything. Run from backend/:

    .\venv\Scripts\python.exe -m ml.evaluation.evaluate_hybrid_benchmark

NOTE: All cases in hybrid_benchmark_cases.json are synthetic diagnostic cases.
Results MUST NOT be used to claim real-world production accuracy.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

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

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_CASES_PATH = EVAL_DIR / "hybrid_benchmark_cases.json"
DEFAULT_JSON_OUT = EVAL_DIR / "hybrid_benchmark_baseline.json"
DEFAULT_MD_OUT = EVAL_DIR / "hybrid_benchmark_baseline.md"

CLASSES = (
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_SUSPICIOUS,
    CLASSIFICATION_HIGH_RISK,
)
RISKY_CLASSES = frozenset({CLASSIFICATION_SUSPICIOUS, CLASSIFICATION_HIGH_RISK})


def _safe_div(num: float, den: float) -> float:
    return round(num / den, 4) if den else 0.0


def _build_eval_app():
    """Create an isolated Testing Flask app with ONLY the default ML artifact enabled."""
    app = create_app("testing")
    app.config["MONGO_ENABLED"] = False
    app.config["ML_ENABLED"] = True
    app.config["ML_MODEL_PATH"] = BaseConfig.ML_MODEL_PATH
    app.config["ML_METADATA_PATH"] = BaseConfig.ML_METADATA_PATH
    app.config["ML_THRESHOLD"] = BaseConfig.ML_THRESHOLD
    return app


def _compute_binary_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Positive class = risky (Suspicious or High Risk); Negative = Potentially Genuine."""
    tn = fp = fn = tp = 0
    for rec in records:
        exp = rec["expected_risky"]
        pred = rec["predicted_risky"]
        if not exp and not pred:
            tn += 1
        elif not exp and pred:
            fp += 1
        elif exp and not pred:
            fn += 1
        else:
            tp += 1
    total = tn + fp + fn + tp
    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    f1 = _safe_div(2 * precision * recall, precision + recall)
    accuracy = _safe_div(tp + tn, total)
    return {
        "total": total,
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
        "confusion_matrix": [[tn, fp], [fn, tp]],
        "labels": ["genuine (0)", "risky (1: Suspicious|High Risk)"],
    }


def _compute_multiclass_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    matrix: dict[str, dict[str, int]] = {
        exp: {pred: 0 for pred in CLASSES} for exp in CLASSES
    }
    exact = 0
    for rec in records:
        exp = rec["expected_classification"]
        pred = rec["predicted_classification"]
        matrix[exp][pred] += 1
        if exp == pred:
            exact += 1

    tier_stats: dict[str, dict[str, Any]] = {}
    for cls in CLASSES:
        exp_items = [r for r in records if r["expected_classification"] == cls]
        pred_items = [r for r in records if r["predicted_classification"] == cls]
        exact_cls = sum(1 for r in exp_items if r["predicted_classification"] == cls)
        entry: dict[str, Any] = {
            "expected_count": len(exp_items),
            "predicted_count": len(pred_items),
            "exact_match_count": exact_cls,
            "exact_match_rate": _safe_div(exact_cls, len(exp_items)),
        }
        if cls == CLASSIFICATION_HIGH_RISK:
            caught_at_least_suspicious = sum(
                1 for r in exp_items if r["predicted_classification"] in RISKY_CLASSES
            )
            entry["caught_as_suspicious_or_higher"] = caught_at_least_suspicious
            entry["missed_as_genuine"] = len(exp_items) - caught_at_least_suspicious
        elif cls == CLASSIFICATION_SUSPICIOUS:
            entry["over_escalated_to_high_risk"] = sum(
                1 for r in exp_items if r["predicted_classification"] == CLASSIFICATION_HIGH_RISK
            )
            entry["missed_as_genuine"] = sum(
                1 for r in exp_items if r["predicted_classification"] == CLASSIFICATION_GENUINE
            )
        tier_stats[cls] = entry

    return {
        "exact_3class_matches": exact,
        "exact_3class_accuracy": _safe_div(exact, len(records)),
        "matrix": matrix,
        "tier_stats": tier_stats,
    }


def _evaluate_cases(
    cases: list[dict[str, Any]], app: Any
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    skipped_invalid: list[dict[str, Any]] = []

    for case in cases:
        validated, err = validate_analysis_payload(case["input"])
        if err or validated is None:
            skipped_invalid.append(
                {
                    "id": case["id"],
                    "category": case["category"],
                    "reason": err or "Validation failed.",
                }
            )
            continue

        rules_result = analyze_job_posting(validated)
        final_result: dict[str, Any] = {
            **rules_result,
            "confidence": None,
            "ml_probability": None,
            "analysis_engine": ANALYSIS_ENGINE_RULES,
            "model_version": None,
        }
        ml_skip_reason: str | None = None
        ml_score: int | None = None
        ml_top_terms: list[str] = []

        if validated["source_type"] == SOURCE_TYPE_TEXT:
            ml_pred = predict_job_scam(
                job_title=validated["job_title"],
                salary_range=validated["salary_range"],
                job_description=validated["job_description"],
                app=app,
            )
            if (
                ml_pred.ok
                and ml_pred.ml_probability is not None
                and ml_pred.ml_score is not None
            ):
                ml_score = ml_pred.ml_score
                ml_top_terms = list(ml_pred.top_terms)
                kwargs: dict[str, Any] = {
                    "rules_result": rules_result,
                    "ml_prob": ml_pred.ml_probability,
                    "ml_score": ml_pred.ml_score,
                    "model_version": ml_pred.model_version,
                    "advisory_threshold": ml_pred.threshold or 0.50,
                    "top_terms": ml_pred.top_terms,
                }
                if ml_pred.validation_f1_threshold is not None:
                    kwargs["floor_threshold"] = ml_pred.validation_f1_threshold
                final_result = _combine_hybrid_result(**kwargs)
            else:
                ml_skip_reason = ml_pred.reason
        else:
            ml_skip_reason = "url_mode_rules_only"

        exp_cls = case["expected_classification"]
        pred_cls = final_result["classification"]
        exp_risky = exp_cls in RISKY_CLASSES
        pred_risky = pred_cls in RISKY_CLASSES

        records.append(
            {
                "id": case["id"],
                "category": case["category"],
                "source_type": validated["source_type"],
                "expected_classification": exp_cls,
                "predicted_classification": pred_cls,
                "expected_risky": exp_risky,
                "predicted_risky": pred_risky,
                "binary_match": exp_risky == pred_risky,
                "exact_3class_match": exp_cls == pred_cls,
                "risk_score": int(final_result["risk_score"]),
                "rules_score": int(rules_result["risk_score"]),
                "rules_classification": rules_result["classification"],
                "ml_probability": final_result.get("ml_probability"),
                "ml_score": ml_score,
                "ml_top_terms": ml_top_terms,
                "analysis_engine": final_result.get("analysis_engine", ANALYSIS_ENGINE_RULES),
                "model_version": final_result.get("model_version"),
                "ml_skip_reason": ml_skip_reason,
                "flagged_keywords": [
                    kw["phrase"] for kw in final_result.get("flagged_keywords", [])
                ],
                "warning_titles": [
                    w["title"] for w in final_result.get("warnings", [])
                ],
                "explanation": case["explanation"],
            }
        )

    return records, skipped_invalid


def _group_by_category(
    records: list[dict[str, Any]], ordered_categories: list[str]
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        grouped[rec["category"]].append(rec)

    summaries: list[dict[str, Any]] = []
    for cat in ordered_categories:
        items = grouped.get(cat, [])
        if not items:
            continue
        binary = _compute_binary_metrics(items)
        exact = sum(1 for r in items if r["exact_3class_match"])
        ml_scores = [r["ml_score"] for r in items if r["ml_score"] is not None]
        engine_counts = dict(Counter(r["analysis_engine"] for r in items))
        misclassified_binary = [r["id"] for r in items if not r["binary_match"]]
        misclassified_3class = [r["id"] for r in items if not r["exact_3class_match"]]
        summaries.append(
            {
                "category": cat,
                "total": len(items),
                "expected_genuine": sum(1 for r in items if not r["expected_risky"]),
                "expected_suspicious": sum(
                    1 for r in items if r["expected_classification"] == CLASSIFICATION_SUSPICIOUS
                ),
                "expected_high_risk": sum(
                    1 for r in items if r["expected_classification"] == CLASSIFICATION_HIGH_RISK
                ),
                "binary_tp": binary["tp"],
                "binary_fp": binary["fp"],
                "binary_tn": binary["tn"],
                "binary_fn": binary["fn"],
                "binary_accuracy": binary["accuracy"],
                "exact_3class_matches": exact,
                "exact_3class_accuracy": _safe_div(exact, len(items)),
                "avg_risk_score": round(sum(r["risk_score"] for r in items) / len(items), 1),
                "avg_rules_score": round(sum(r["rules_score"] for r in items) / len(items), 1),
                "avg_ml_score": (
                    round(sum(ml_scores) / len(ml_scores), 1) if ml_scores else None
                ),
                "engine_counts": engine_counts,
                "misclassified_binary": misclassified_binary,
                "misclassified_3class": misclassified_3class,
            }
        )
    return summaries


def _render_markdown(report: dict[str, Any]) -> str:
    b = report["binary_metrics"]
    m = report["multiclass_summary"]
    lines: list[str] = [
        "# JobShield AI — Phase 6B-1 Hybrid Detection Benchmark Baseline",
        "",
        f"> **Generated:** `{report['generated_at']}`  ",
        f"> **Benchmark:** `{report['benchmark_name']} v{report['benchmark_version']}` (`{report['cases_evaluated']}` synthetic cases)  ",
        f"> **Active ML Model:** `{report['ml_config']['model_version']}` (advisory threshold `{report['ml_config']['advisory_threshold']}`, artifact exists: `{report['ml_config']['artifact_present']}`)  ",
        f"> **Notice:** {report['disclaimer']}",
        "",
        "---",
        "",
        "## 1. Binary Risk Detection Metrics (`Genuine` vs. `Suspicious | High Risk`)",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Accuracy | `{b['accuracy']:.4f}` |",
        f"| Precision (risky) | `{b['precision']:.4f}` |",
        f"| Recall (risky) | `{b['recall']:.4f}` |",
        f"| F1-score (risky) | `{b['f1']:.4f}` |",
        f"| True Negatives (TN) | `{b['tn']}` |",
        f"| False Positives (FP) | `{b['fp']}` |",
        f"| False Negatives (FN) | `{b['fn']}` |",
        f"| True Positives (TP) | `{b['tp']}` |",
        "",
        f"**Binary Confusion Matrix (`[[TN, FP], [FN, TP]]`):** `{b['confusion_matrix']}`",
        "",
        "---",
        "",
        "## 2. Three-Class Classification Summary",
        "",
        f"- **Exact 3-class matches:** `{m['exact_3class_matches']} / {b['total']}` (`{m['exact_3class_accuracy']:.4f}`)",
        "",
        "| Expected \\ Predicted | Potentially Genuine | Suspicious | High Risk |",
        "| --- | ---: | ---: | ---: |",
    ]
    for exp_cls in CLASSES:
        row = m["matrix"][exp_cls]
        lines.append(
            f"| {exp_cls} | {row[CLASSIFICATION_GENUINE]} | {row[CLASSIFICATION_SUSPICIOUS]} | {row[CLASSIFICATION_HIGH_RISK]} |"
        )

    lines.extend(
        [
            "",
            "### Tier Detection Breakdown",
            "",
            "| Tier | Expected | Predicted | Exact Match | Extra Notes |",
            "| --- | ---: | ---: | ---: | --- |",
        ]
    )
    for cls in CLASSES:
        ts = m["tier_stats"][cls]
        note = "—"
        if cls == CLASSIFICATION_HIGH_RISK:
            note = (
                f"Caught as Suspicious+: `{ts['caught_as_suspicious_or_higher']}/{ts['expected_count']}`; "
                f"missed as Genuine: `{ts['missed_as_genuine']}`"
            )
        elif cls == CLASSIFICATION_SUSPICIOUS:
            note = (
                f"Over-escalated to High Risk: `{ts['over_escalated_to_high_risk']}`; "
                f"missed as Genuine: `{ts['missed_as_genuine']}`"
            )
        lines.append(
            f"| {cls} | {ts['expected_count']} | {ts['predicted_count']} | "
            f"`{ts['exact_match_count']}/{ts['expected_count']}` ({ts['exact_match_rate']:.2f}) | {note} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Results by Scenario Category",
            "",
            "| Category | Total | Bin Acc | FP | FN | Exact 3-Class | Avg Risk | Avg Rules | Avg ML | 3-Class Mismatches |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for cat in report["category_summaries"]:
        ml_str = f"{cat['avg_ml_score']:.1f}" if cat["avg_ml_score"] is not None else "n/a"
        mm = ", ".join(cat["misclassified_3class"]) if cat["misclassified_3class"] else "none"
        lines.append(
            f"| `{cat['category']}` | {cat['total']} | {cat['binary_accuracy']:.2f} | "
            f"{cat['binary_fp']} | {cat['binary_fn']} | "
            f"{cat['exact_3class_matches']}/{cat['total']} | "
            f"{cat['avg_risk_score']:.1f} | {cat['avg_rules_score']:.1f} | {ml_str} | {mm} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Per-Case Diagnostic Details",
            "",
            "| ID | Category | Mode | Engine | Expected | Predicted | Risk | Rules | ML | Keywords |",
            "| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | --- |",
        ]
    )
    for r in report["case_results"]:
        ml_cell = str(r["ml_score"]) if r["ml_score"] is not None else f"n/a ({r['ml_skip_reason']})"
        kw_cell = ", ".join(r["flagged_keywords"]) if r["flagged_keywords"] else "—"
        marker = "OK" if r["exact_3class_match"] else ("BIN-OK" if r["binary_match"] else "MISS")
        lines.append(
            f"| `{r['id']}` ({marker}) | `{r['category']}` | `{r['source_type']}` | "
            f"`{r['analysis_engine']}` | {r['expected_classification']} | "
            f"{r['predicted_classification']} | {r['risk_score']} | {r['rules_score']} | "
            f"{ml_cell} | {kw_cell} |"
        )

    if report["unsupported_limitations"]:
        lines.extend(["", "---", "", "## 5. Unsupported or Untestable Scenarios", ""])
        for item in report["unsupported_limitations"]:
            lines.append(f"- {item}")

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the Phase 6B-1 offline hybrid detection benchmark."
    )
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD_OUT)
    args = parser.parse_args()

    payload = json.loads(args.cases.read_text(encoding="utf-8"))
    cases = payload["cases"]
    ordered_categories = list(payload.get("categories", []))

    reset_ml_cache()
    app = _build_eval_app()

    records, skipped_invalid = _evaluate_cases(cases, app)
    binary_metrics = _compute_binary_metrics(records)
    multiclass_summary = _compute_multiclass_summary(records)
    category_summaries = _group_by_category(records, ordered_categories)

    model_versions = sorted(
        {r["model_version"] for r in records if r.get("model_version")}
    )
    engine_counts = dict(Counter(r["analysis_engine"] for r in records))
    artifact_present = Path(app.config["ML_MODEL_PATH"]).is_file()

    unsupported_limitations = [
        "External webpage content fetching / redirect chain resolution is not implemented in URL mode (`source_type == 'url'` inspects submitted URL metadata only and stays rules-only).",
        "ML inference (`serving_aligned_pipeline.joblib`) only receives `title`, `salary_range`, and `description`; it does not inspect `company_name`, `website`, `contact_email`, `application_link`, or `job_url`.",
        "Live DNS / WHOIS domain age, SSL certificate validation, and email-server reputation (SPF/DKIM/DMARC) are not supported by the current backend.",
        "Short text inputs (< 25 cleaned characters) intentionally bypass the ML model (`insufficient_text`) and return rules-only scores.",
        "Synthetic cases are diagnostic only and do not measure real-world class imbalance, scam evolution, or user submission noise.",
    ]

    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "benchmark_name": payload.get("benchmark_name", "jobshield_hybrid_synthetic_benchmark"),
        "benchmark_version": payload.get("benchmark_version", "1.0.0"),
        "disclaimer": payload.get("disclaimer", ""),
        "cases_total": len(cases),
        "cases_evaluated": len(records),
        "cases_skipped_invalid": skipped_invalid,
        "engine_counts": engine_counts,
        "ml_config": {
            "artifact_path": Path(app.config["ML_MODEL_PATH"]).name,
            "artifact_present": artifact_present,
            "model_version": model_versions[0] if model_versions else None,
            "advisory_threshold": float(app.config["ML_THRESHOLD"]),
        },
        "binary_metrics": binary_metrics,
        "multiclass_summary": multiclass_summary,
        "category_summaries": category_summaries,
        "unsupported_limitations": unsupported_limitations,
        "case_results": records,
    }

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    args.md_out.write_text(_render_markdown(report), encoding="utf-8")

    print(f"Benchmark evaluated: {len(records)}/{len(cases)} cases (skipped invalid: {len(skipped_invalid)})")
    print(f"Engines: {engine_counts} | ML model: {report['ml_config']['model_version']}")
    print(
        "Binary (Genuine vs Risky): "
        f"Acc={binary_metrics['accuracy']:.4f} "
        f"Prec={binary_metrics['precision']:.4f} "
        f"Rec={binary_metrics['recall']:.4f} "
        f"F1={binary_metrics['f1']:.4f} "
        f"TN={binary_metrics['tn']} FP={binary_metrics['fp']} "
        f"FN={binary_metrics['fn']} TP={binary_metrics['tp']}"
    )
    print(
        "3-Class Exact: "
        f"{multiclass_summary['exact_3class_matches']}/{len(records)} "
        f"({multiclass_summary['exact_3class_accuracy']:.4f})"
    )
    print(f"Saved JSON: {args.json_out}")
    print(f"Saved MD:   {args.md_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
