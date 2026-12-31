r"""Phase 6J-5 — V2 Candidate Consolidation & Promotion Readiness Evaluation.

Consolidates ALL existing accepted Phase 6H, 6I, and 6J JSON reports into a
single reproducible comparison without retraining models, modifying datasets,
touching held-out test labels for tuning, or changing production code.

Stores isolated output strictly under `backend/ml/artifacts/phase6j5/`
(gitignored) and writes final reports under `backend/ml/reports/`.

Run from backend/:
    .\venv\Scripts\python.exe -m ml.evaluation.run_phase6j5_candidate_consolidation
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ml.training.prepare_v2_dataset import compute_sha256
from ml.training.train import ARTIFACTS_DIR

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
REPORTS_DIR = BACKEND_DIR / "ml" / "reports"
EVAL_DIR = BACKEND_DIR / "ml" / "evaluation"

PHASE6J5_ARTIFACTS_DIR = ARTIFACTS_DIR / "phase6j5"
RAW_CONSOLIDATION_PATH = PHASE6J5_ARTIFACTS_DIR / "phase6j5_consolidated_raw.json"
REPORT_JSON_PATH = REPORTS_DIR / "phase6j5_candidate_consolidation_report.json"
REPORT_MD_PATH = REPORTS_DIR / "phase6j5_candidate_consolidation_report.md"

SOURCE_PATHS = {
    "v1_metadata": ARTIFACTS_DIR / "metadata.json",
    "phase6d2_group_cv": EVAL_DIR / "group_cv_calibration_report.json",
    "phase6g_harness": EVAL_DIR / "phase6g_harness_summary.json",
    "phase6h2_shadow": EVAL_DIR / "phase6h2_shadow_training_report.json",
    "phase6h3_compat": EVAL_DIR / "phase6h3_shadow_integration_readiness_report.json",
    "phase6i7_readiness": REPORTS_DIR / "phase6i7_final_readiness_report.json",
    "phase6j2_ablation": REPORTS_DIR / "phase6j2_ablation_report.json",
    "phase6j3_calibration": REPORTS_DIR / "phase6j3_calibration_report.json",
    "phase6j4_hybrid": REPORTS_DIR / "phase6j4_hybrid_scoring_report.json",
}

ARTIFACT_PATHS = {
    "v1_serving": ARTIFACTS_DIR / "serving_aligned_pipeline.joblib",
    "v1_primary_offline": ARTIFACTS_DIR / "job_scam_pipeline.joblib",
    "v2_shadow_raw": ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_raw_lr_v1.0.0.joblib",
    "v2_shadow_sigmoid": ARTIFACTS_DIR / "v2_shadow" / "v2_shadow_sigmoid_lr_v1.0.0.joblib",
    "neg40k_raw": ARTIFACTS_DIR / "phase6j3" / "neg40k_raw_lr_v1.0.0.joblib",
    "neg40k_sigmoid": ARTIFACTS_DIR / "phase6j3" / "neg40k_sigmoid_lr_v1.0.0.joblib",
}

PROMOTION_GATES: dict[str, list[dict[str, Any]]] = {
    "research_readiness": [
        {"gate": "reproducible_scripts_and_seeds", "met": True, "evidence": "Deterministic seed=42, pinned SHA-256 dataset & split manifests."},
        {"gate": "leakage_resistant_grouped_cv", "met": True, "evidence": "dual_gate_grouped StratifiedGroupKFold (Phase 6D-2, 6H-1, 6J-2, 6J-3)."},
        {"gate": "calibration_reliability_documented", "met": True, "evidence": "Platt sigmoid cuts ECE-10 ~10x (0.083->0.008) with reliability bins."},
        {"gate": "negative_and_inconclusive_results_recorded", "met": True, "evidence": "Rejected unigrams, C=0.5/1.0, unweighted, word+char, H4, H6."},
    ],
    "shadow_readiness": [
        {"gate": "metadata_driven_threshold_loading", "met": False, "evidence": "Phase 6H-3 prototype validated; not yet wired into ml_service.py."},
        {"gate": "calibrated_top_term_extraction", "met": False, "evidence": "Phase 6H-3 prototype verified; V1 ml_service.py returns [] on CalibratedClassifierCV."},
        {"gate": "latency_budget_verified", "met": True, "evidence": "Raw 0.54-1.62ms p50; sigmoid 4.36-7.94ms p50 (warm CPU)."},
        {"gate": "full_regression_suite_green", "met": True, "evidence": "401 backend tests passing prior to Phase 6J-5."},
        {"gate": "rollback_and_shadow_isolation", "met": False, "evidence": "No feature-flagged dual-write shadow runner deployed yet."},
    ],
    "production_readiness": [
        {"gate": "independent_modern_real_world_benchmark", "met": False, "evidence": "Phase 6I-7 decision: READY_FOR_RESEARCH_ONLY; zero cleared modern real-world data."},
        {"gate": "fair_head_to_head_v1_vs_v2_comparison", "met": False, "evidence": "1,124 V2 test rows (71.5%) appeared in V1 train (Phase 6H-2)."},
        {"gate": "acceptable_modern_precision_recall_tradeoff", "met": False, "evidence": "EMSCAD lacks Telegram/WhatsApp/crypto/UPI scam examples."},
        {"gate": "fp_fn_review_on_real_modern_postings", "met": False, "evidence": "Only EMSCAD + small synthetic diagnostics available."},
        {"gate": "data_driven_hybrid_weight_calibration", "met": False, "evidence": "Active hybrid weights remain experimental (Phase 6J-4 retained H0)."},
        {"gate": "consent_quarantine_rbac_and_human_pii_review", "met": False, "evidence": "Phase 6I-7: infrastructure not yet deployed."},
    ],
}


def _assert_phase6j5_path(target: Path) -> None:
    resolved = target.resolve()
    if PHASE6J5_ARTIFACTS_DIR.resolve() not in resolved.parents:
        raise RuntimeError(f"Refusing to write outside phase6j5/: {resolved}")


def _artifact_info(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"path": str(path), "exists": False, "bytes": None, "sha256": None}
    return {
        "path": str(path.relative_to(BACKEND_DIR.parent)).replace("\\", "/"),
        "exists": True,
        "bytes": path.stat().st_size,
        "sha256": compute_sha256(path),
    }


def _render_md(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 6J-5 — V2 Candidate Consolidation & Promotion Readiness Report",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        "- **Mode:** Consolidation only — **zero retraining, zero test-set tuning, zero production changes.**",
        f"- **Selected Development Direction:** **`{report['development_direction']['decision']}`**",
        f"- **Active Production Model:** `{report['active_production_model']}` (unchanged)",
        "- **Synthetic Disclaimer:** Phase 6B (`39` cases) and Phase 6F (`27` scored) are **synthetic diagnostic suites** — never combined with EMSCAD or claimed as real-world performance.",
        "",
        "---",
        "",
        "## 1. Consolidated Candidate Inventory",
        "",
        "| Candidate | Status | Dataset / Split | Calibration | Artifact SHA-256 (prefix) |",
        "|---|---|---|---|---|",
    ]
    for c in report["candidate_inventory"]:
        sha = c["artifact"]["sha256"][:12] + "..." if c["artifact"].get("sha256") else "n/a"
        lines.append(
            f"| `{c['id']}` | {c['status']} | `{c['dataset_version']}` / {c['split_scheme']} | {c['calibration']} | `{sha}` |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. Fair Comparison Boundaries",
            "",
            "| Comparison | Comparable? | Reason |",
            "|---|:---:|---|",
        ]
    )
    for b in report["comparison_boundaries"]:
        lines.append(f"| {b['comparison']} | {'**Yes**' if b['comparable'] else '**No**'} | {b['reason']} |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Consolidated ML Metrics *(Strictly Separated by Evaluation Boundary)*",
            "",
            "### A. 5-Fold `dual_gate_grouped` CV (`train ∪ validation`, `n=9,433`)",
            "",
            "| Model | PR-AUC | ROC-AUC | F1@0.50 | Brier | LogLoss | ECE-10 | FP / FN |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, m in report["metrics_by_boundary"]["cv_train_val_5fold"].items():
        lines.append(
            f"| `{name}` | {m['pr_auc_mean']:.4f}±{m['pr_auc_std']:.4f} | {m['roc_auc_mean']:.4f} | "
            f"{m['f1_mean']:.4f} | {m['brier_mean']:.4f} | {m['log_loss_mean']:.4f} | "
            f"{m['ece_10bin_mean']:.4f} | {m['fp_sum']} / {m['fn_sum']} |"
        )

    lines.extend(
        [
            "",
            "### B. Validation Split (`n=1,572`, `emscad-v2-cand-1.0.0`)",
            "",
            "| Model / Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | FP / FN |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, m in report["metrics_by_boundary"]["validation_split"].items():
        lines.append(
            f"| `{name}` (`{m['threshold']:.2f}`) | {m['precision']:.4f} | {m['recall']:.4f} | "
            f"{m['f1']:.4f} | {m['pr_auc']:.4f} | {m['roc_auc']:.4f} | {m['brier']:.4f} | "
            f"{m['log_loss']:.4f} | {m['ece_10bin']:.4f} | {m['fp']} / {m['fn']} |"
        )

    lines.extend(
        [
            "",
            "### C. Untouched Held-Out Test Split (`n=1,572`, Post-Selection Only)",
            "",
            "| Model / Thr | Prec | Rec | F1 | PR-AUC | ROC-AUC | Brier | LogLoss | ECE-10 | FP / FN |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, m in report["metrics_by_boundary"]["held_out_test_split"].items():
        lines.append(
            f"| `{name}` (`{m['threshold']:.2f}`) | {m['precision']:.4f} | {m['recall']:.4f} | "
            f"{m['f1']:.4f} | {m['pr_auc']:.4f} | {m['roc_auc']:.4f} | {m['brier']:.4f} | "
            f"{m['log_loss']:.4f} | {m['ece_10bin']:.4f} | {m['fp']} / {m['fn']} |"
        )

    lines.extend(
        [
            "",
            "### D. Synthetic Diagnostic Benchmarks *(Separate — NOT Real-World Performance)*",
            "",
            "| Suite | Model | Acc/F1 | Prec | Rec | Exact 3-Class | FP / FN |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for suite_name, rows in report["metrics_by_boundary"]["synthetic_diagnostics"].items():
        for model_name, m in rows.items():
            lines.append(
                f"| `{suite_name}` | `{model_name}` | F1={m['f1']:.4f} | {m['precision']:.4f} | "
                f"{m['recall']:.4f} | `{m['exact_3class']}` | {m['fp']} / {m['fn']} |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Hybrid Scoring Consolidation (`H0` vs. `H1` vs. `H5`)",
            "",
            "| Strategy | Phase 6B F1 (FP/FN) | Phase 6F F1 (FP/FN) | EMSCAD Val F1 (FP/FN) | Finding |",
            "|---|---:|---:|---:|---|",
        ]
    )
    for row in report["hybrid_findings"]:
        lines.append(
            f"| `{row['strategy']}` | {row['phase6b_f1']:.4f} (`{row['phase6b_fp']}/{row['phase6b_fn']}`) | "
            f"{row['phase6f_f1']:.4f} (`{row['phase6f_fp']}/{row['phase6f_fn']}`) | "
            f"{row['emscad_val_f1']:.4f} (`{row['emscad_val_fp']}/{row['emscad_val_fn']}`) | {row['summary']} |"
        )

    lines.extend(["", "---", "", "## 5. V2 Promotion Readiness Gates", ""])
    for tier, gates in report["promotion_gates"].items():
        met_cnt = sum(1 for g in gates if g["met"])
        lines.append(f"### {tier.replace('_', ' ').title()} (`{met_cnt}/{len(gates)}` met)")
        lines.append("")
        for g in gates:
            mark = "PASS" if g["met"] else "PENDING"
            lines.append(f"- **[{mark}]** `{g['gate']}` — {g['evidence']}")
        lines.append("")

    dd = report["development_direction"]
    lines.extend(
        [
            "---",
            "",
            "## 6. Selected Development Direction",
            "",
            f"- **Decision:** **`{dd['decision']}`**",
            f"- **Rationale:** {dd['rationale']}",
            "",
            "### Immediate Safe Next Steps",
            "1. Keep V1 active in production with unchanged scoring weights and thresholds.",
            "2. Pursue manual, non-automated licensing outreach for *Anansi* (`arXiv:2602.24223`) and BBB Scam Tracker.",
            "3. Complete Phase 6J shadow-serving engineering specs (metadata-driven thresholds + calibrated top-term extraction) without activating V2.",
            "4. Re-test `v2_shadow_sigmoid_lr`, `neg40k_sigmoid`, `H1`, and `H5` once cleared independent modern real-world data is available.",
            "",
        ]
    )
    return "\n".join(lines)


def run_phase6j5() -> dict[str, Any]:
    sources = {k: json.loads(p.read_text(encoding="utf-8")) for k, p in SOURCE_PATHS.items()}
    v1_meta = sources["v1_metadata"]
    j2 = sources["phase6j2_ablation"]
    j3 = sources["phase6j3_calibration"]
    j4 = sources["phase6j4_hybrid"]
    h2 = sources["phase6h2_shadow"]
    i7 = sources["phase6i7_readiness"]

    j2_by_id = {r["spec"]["exp_id"]: r for r in j2["experiments"]}

    candidate_inventory = [
        {
            "id": "v1_serving_aligned_lr",
            "status": "ACTIVE_PRODUCTION",
            "dataset_version": "emscad-v1.0 (11,005 dedup)",
            "split_scheme": "serving_hash 7860/1573/1572",
            "calibration": "none (raw balanced LR)",
            "provenance": "metadata.json",
            "artifact": _artifact_info(ARTIFACT_PATHS["v1_serving"]),
        },
        {
            "id": "v2_shadow_raw_lr",
            "status": "RETAINED_OFFLINE_SHADOW",
            "dataset_version": j2["dataset"]["version"],
            "split_scheme": "dual_gate_grouped 7861/1572/1572",
            "calibration": "none (raw balanced LR, C=2.0, 30k)",
            "provenance": "Phase 6H-2",
            "artifact": _artifact_info(ARTIFACT_PATHS["v2_shadow_raw"]),
        },
        {
            "id": "v2_shadow_sigmoid_lr",
            "status": "RETAINED_OFFLINE_SHADOW",
            "dataset_version": j2["dataset"]["version"],
            "split_scheme": "dual_gate_grouped 7861/1572/1572",
            "calibration": "Platt sigmoid (4 inner group-disjoint folds)",
            "provenance": "Phase 6H-2 / 6H-3",
            "artifact": _artifact_info(ARTIFACT_PATHS["v2_shadow_sigmoid"]),
        },
        {
            "id": "neg40k_raw_lr",
            "status": "EXPERIMENTAL_OFFLINE_NOT_ACTIVATED",
            "dataset_version": j2["dataset"]["version"],
            "split_scheme": "dual_gate_grouped 7861/1572/1572",
            "calibration": "none (negation-preserving, 40k)",
            "provenance": "Phase 6J-2 / 6J-3",
            "artifact": _artifact_info(ARTIFACT_PATHS["neg40k_raw"]),
        },
        {
            "id": "neg40k_sigmoid_lr",
            "status": "NOT_PROMOTED_BELOW_GATE",
            "dataset_version": j2["dataset"]["version"],
            "split_scheme": "dual_gate_grouped 7861/1572/1572",
            "calibration": "Platt sigmoid (negation-preserving, 40k)",
            "provenance": "Phase 6J-3 (+0.0016 CV PR-AUC vs baseline)",
            "artifact": _artifact_info(ARTIFACT_PATHS["neg40k_sigmoid"]),
        },
        {
            "id": "hybrid_H1_strong_evidence_floor",
            "status": "HYPOTHESIS_FOR_MODERN_DATA",
            "dataset_version": "rules + V1/V2 text",
            "split_scheme": "Phase 6B / 6F / EMSCAD val",
            "calibration": "n/a (scoring rule)",
            "provenance": "Phase 6J-4",
            "artifact": {"path": "backend/ml/evaluation/run_phase6j4_hybrid_ablation.py", "exists": True, "bytes": None, "sha256": None},
        },
        {
            "id": "hybrid_H5_missing_signal_neutral",
            "status": "HYPOTHESIS_FOR_MODERN_DATA",
            "dataset_version": "rules + V1/V2 text",
            "split_scheme": "Phase 6B / 6F / EMSCAD val",
            "calibration": "n/a (scoring rule)",
            "provenance": "Phase 6J-4",
            "artifact": {"path": "backend/ml/evaluation/run_phase6j4_hybrid_ablation.py", "exists": True, "bytes": None, "sha256": None},
        },
    ]

    rejected_or_underperformed = [
        {"id": "exp06/exp09_unigrams_1_1", "reason": "CV PR-AUC dropped ~0.03 vs (1,2) bigrams."},
        {"id": "exp11/exp12/exp13_stronger_L2_C05_C10", "reason": "Lower PR-AUC and worse ECE-10 than C=2.0."},
        {"id": "exp14/exp15_unweighted_lr", "reason": "Recall collapsed to 0.1564 (FN=361) at 0.50."},
        {"id": "exp16/exp17_word_plus_char", "reason": "Lower PR-AUC and 3-10x slower than word-only C=2.0."},
        {"id": "hybrid_H2_dup_suppression", "reason": "Reduced Phase 6F recall (0.8125->0.7500) without re-weighting."},
        {"id": "hybrid_H4_confidence_blend", "reason": "Collapsed EMSCAD validation recall (0.5493->0.3521, F1 0.5155)."},
        {"id": "hybrid_H6_combined", "reason": "Slightly regressed on EMSCAD val (F1 0.6240->0.6190) and test (0.5873->0.5692)."},
    ]

    comparison_boundaries = [
        {"comparison": "V1 single-split test vs. V2 shadow test", "comparable": False, "reason": "1,124 V2 test rows (71.5%) appeared inside V1 train (Phase 6H-2)."},
        {"comparison": "V2 raw vs. V2 sigmoid vs. neg40k raw vs. neg40k sigmoid", "comparable": True, "reason": "Identical emscad-v2-cand-1.0.0 dataset, SHA-256, dual_gate_grouped splits, and seed=42."},
        {"comparison": "EMSCAD metrics vs. Phase 6B/6F synthetic suites", "comparable": False, "reason": "Different origins (2012-2014 vs. synthetic), sizes, and fraud prevalence (4.5% vs. 56-59%)."},
        {"comparison": "Phase 6B (39 cases) vs. Phase 6F (27 scored)", "comparable": False, "reason": "Distinct synthetic diagnostic categories and case designs; reported separately."},
    ]

    h2_6b_raw = h2["candidates"]["candidate_a_raw"]["synthetic_diagnostics"]["phase6b_synthetic"]
    h2_6b_sig = h2["candidates"]["candidate_b_sigmoid"]["synthetic_diagnostics"]["phase6b_synthetic"]
    h2_6f_raw = h2["candidates"]["candidate_a_raw"]["synthetic_diagnostics"]["phase6f_modern_synthetic"]
    h2_6f_sig = h2["candidates"]["candidate_b_sigmoid"]["synthetic_diagnostics"]["phase6f_modern_synthetic"]

    def _syn_row(d: dict[str, Any]) -> dict[str, Any]:
        bm = d["binary_metrics"]
        return {
            "precision": bm["precision"],
            "recall": bm["recall"],
            "f1": bm["f1"],
            "exact_3class": f"{d['multiclass_metrics']['exact_3class_matches']}/{d['multiclass_metrics']['total']}",
            "fp": bm["confusion_matrix"]["fp"],
            "fn": bm["confusion_matrix"]["fn"],
        }

    metrics_by_boundary = {
        "cv_train_val_5fold": {
            "baseline_v2_raw": j2_by_id["exp01_baseline_existing_w12_m2_c2_bal"]["cv_train_val"],
            "baseline_v2_sigmoid": j2_by_id["exp02_baseline_existing_sigmoid"]["cv_train_val"],
            "neg40k_raw": j3["cv_train_val"]["neg40k_raw"],
            "neg40k_sigmoid": j3["cv_train_val"]["neg40k_sigmoid"],
        },
        "validation_split": {
            "baseline_v2_raw_066": j3["validation_evaluations"]["baseline_v2_raw_ref_066"],
            "baseline_v2_sigmoid_038": j3["validation_evaluations"]["baseline_v2_sigmoid_ref_038"],
            "neg40k_raw_048": j3["validation_evaluations"]["neg40k_raw_balanced"],
            "neg40k_sigmoid_020": j3["validation_evaluations"]["neg40k_sigmoid_balanced"],
            "neg40k_sigmoid_038": j3["validation_evaluations"]["neg40k_sigmoid_ref_038"],
        },
        "held_out_test_split": {
            "baseline_v2_raw_066": j3["post_selection_test_evaluations"]["baseline_v2_raw_ref_066"],
            "baseline_v2_sigmoid_038": j3["post_selection_test_evaluations"]["baseline_v2_sigmoid_ref_038"],
            "neg40k_raw_048": j3["post_selection_test_evaluations"]["neg40k_raw_balanced"],
            "neg40k_sigmoid_020": j3["post_selection_test_evaluations"]["neg40k_sigmoid_balanced"],
            "neg40k_sigmoid_038": j3["post_selection_test_evaluations"]["neg40k_sigmoid_ref_038"],
        },
        "v1_historical_non_comparable": v1_meta["serving_aligned_model"]["test_metrics"],
        "synthetic_diagnostics": {
            "phase6b_synthetic": {
                "V1_hybrid_H0": {k: j4["phase6b_synthetic"]["H0_current_v1_baseline"][k] for k in ("precision", "recall", "f1", "exact_3class", "fp", "fn")},
                "V2_raw_shadow": _syn_row(h2_6b_raw),
                "V2_sigmoid_shadow": _syn_row(h2_6b_sig),
            },
            "phase6f_modern_synthetic": {
                "V1_hybrid_H0": {k: j4["phase6f_modern_synthetic"]["H0_current_v1_baseline"][k] for k in ("precision", "recall", "f1", "exact_3class", "fp", "fn")},
                "V2_raw_shadow": _syn_row(h2_6f_raw),
                "V2_sigmoid_shadow": _syn_row(h2_6f_sig),
            },
        },
        "latency_ms_warm_cpu": j3["inference_latency_ms"],
    }

    hybrid_findings = []
    for strat, summary in (
        ("H0_current_v1_baseline", "Retained active baseline."),
        ("H1_strong_evidence_floor", "Strong synthetic lift (6B/6F); minor EMSCAD val FP +1. Re-test on modern real-world data."),
        ("H5_missing_signal_neutral", "Neutral on synthetic; cut EMSCAD val FPs 15->6 (+4 FN). Re-test on modern real-world data."),
    ):
        hybrid_findings.append(
            {
                "strategy": strat,
                "phase6b_f1": j4["phase6b_synthetic"][strat]["f1"],
                "phase6b_fp": j4["phase6b_synthetic"][strat]["fp"],
                "phase6b_fn": j4["phase6b_synthetic"][strat]["fn"],
                "phase6f_f1": j4["phase6f_modern_synthetic"][strat]["f1"],
                "phase6f_fp": j4["phase6f_modern_synthetic"][strat]["fp"],
                "phase6f_fn": j4["phase6f_modern_synthetic"][strat]["fn"],
                "emscad_val_f1": j4["emscad_validation_text_only"][strat]["f1"],
                "emscad_val_fp": j4["emscad_validation_text_only"][strat]["fp"],
                "emscad_val_fn": j4["emscad_validation_text_only"][strat]["fn"],
                "summary": summary,
            }
        )

    report: dict[str, Any] = {
        "milestone": "Phase 6J-5",
        "title": "V2 Candidate Consolidation & Promotion Readiness Evaluation",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "active_production_model": v1_meta["model_version"],
        "models_retrained": False,
        "candidate_activated": False,
        "production_unchanged": True,
        "phase6i_readiness_decision": i7["final_readiness_decision"],
        "candidate_inventory": candidate_inventory,
        "rejected_or_underperformed": rejected_or_underperformed,
        "comparison_boundaries": comparison_boundaries,
        "metrics_by_boundary": metrics_by_boundary,
        "hybrid_findings": hybrid_findings,
        "promotion_gates": PROMOTION_GATES,
        "development_direction": {
            "decision": "RETAIN_V1_AND_CONTINUE_EXPERIMENTS",
            "rationale": (
                "Offline EMSCAD research successfully validated Platt sigmoid calibration (~10x ECE-10 drop), "
                "ruled out weaker variants (unigrams, C=0.5/1.0, unweighted LR, word+char, H4, H6), and confirmed "
                "neg40k_sigmoid did not clear the +0.005 CV PR-AUC gate (+0.0016). Because Phase 6I-7 confirms no "
                "cleared independent modern real-world dataset is available yet (READY_FOR_RESEARCH_ONLY), V1 must "
                "remain active while V2 candidates stay offline until modern real-world validation exists."
            ),
        },
        "artifacts_saved_under": "backend/ml/artifacts/phase6j5/",
    }

    PHASE6J5_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    _assert_phase6j5_path(RAW_CONSOLIDATION_PATH)
    RAW_CONSOLIDATION_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_MD_PATH.write_text(_render_md(report), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = run_phase6j5()
    print(f"Phase 6J-5 complete | direction={out['development_direction']['decision']}")
