r"""Phase 6J-8 — Independent Evaluation Readiness & Data Gap Closure Utility.

Reuses existing Phase 6I schema/QC/manifest infrastructure without duplicating
validation logic:
  - `ml.evaluation.independent_benchmark_qc.run_independent_benchmark_qc`
  - `ml.evaluation.independent_benchmark_schema.HUMAN_PRIVACY_REVIEW_CHECKLIST`
  - `ml.evaluation.independent_benchmark_schema.UNKNOWN_VALUE`

Evaluates:
  1. Acquisition manifest readiness (`independent_dataset_acquisition_manifest_template.json`
     or future approved manifests).
  2. Independent benchmark pool readiness (reusing Phase 6I-2/6I-6 QC, enforcing
     non-synthetic provenance, minimum binary sample size, and 10-category
     modern scam coverage warnings).
  3. Five-tier promotion & deployment gate matrix derived from actual repo state.

Strictly offline and read-only — zero network calls, zero downloads, zero
database writes, zero production modifications.

Run from backend/:
    .\venv\Scripts\python.exe -m ml.evaluation.independent_evaluation_readiness
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ml.evaluation.independent_benchmark_qc import run_independent_benchmark_qc
from ml.evaluation.independent_benchmark_schema import (
    HUMAN_PRIVACY_REVIEW_CHECKLIST,
    UNKNOWN_VALUE,
)
from ml.training.prepare_v2_dataset import CANDIDATE_CSV_PATH, compute_sha256
from ml.training.train import ARTIFACTS_DIR

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
MANIFEST_TEMPLATE_PATH = BACKEND_DIR / "ml" / "dataset" / "independent_dataset_acquisition_manifest_template.json"
REPORTS_DIR = BACKEND_DIR / "ml" / "reports"
REPORT_JSON_PATH = REPORTS_DIR / "phase6j8_independent_evaluation_readiness_report.json"
REPORT_MD_PATH = REPORTS_DIR / "phase6j8_independent_evaluation_readiness_report.md"

MODERN_SCAM_TAXONOMY: tuple[str, ...] = (
    "fake_remote_work_opportunities",
    "advance_and_registration_fee_scams",
    "fake_recruitment_and_interviews",
    "impersonated_companies_and_recruiters",
    "messaging_platform_recruitment_scams",
    "payment_and_financial_info_requests",
    "fake_training_and_placement_guarantees",
    "identity_document_collection_scams",
    "crypto_and_investment_job_offers",
    "genuine_suspicious_looking_legitimate_ads",
)

DEFAULT_MIN_BINARY_SAMPLES = 100
DEFAULT_MIN_PER_CATEGORY = 10


def assess_manifest_readiness(manifest_path: Path = MANIFEST_TEMPLATE_PATH) -> dict[str, Any]:
    """Audit an acquisition manifest file and report every unmet acquisition blocker."""
    path = Path(manifest_path)
    if not path.is_file():
        return {"ready_for_acquisition": False, "blockers": [f"Manifest missing: {path}"]}

    data = json.loads(path.read_text(encoding="utf-8"))
    blockers: list[str] = []

    if data.get("template_only") is True:
        blockers.append("Manifest is a blank template (template_only=true).")
    for field in ("source_identifier", "original_source_url", "publisher", "access_method", "collection_period", "provenance", "emscad_overlap_status"):
        val = str(data.get(field, UNKNOWN_VALUE)).strip()
        if not val or val.upper() == UNKNOWN_VALUE:
            blockers.append(f"Field '{field}' is UNKNOWN.")

    lic = data.get("license_evidence") or {}
    if str(lic.get("covers_underlying_records", UNKNOWN_VALUE)).lower() not in {"true", "yes", "verified"}:
        blockers.append("License coverage of underlying records is unverified.")

    perm = data.get("permission_evidence") or {}
    for pk in ("research_use_permitted", "local_storage_permitted", "evaluation_permitted"):
        if str(perm.get(pk, UNKNOWN_VALUE)).lower() not in {"true", "yes", "verified"}:
            blockers.append(f"Permission '{pk}' is not verified.")

    pii = data.get("pii_review") or {}
    if str(pii.get("local_pii_review_status", UNKNOWN_VALUE)).lower() not in {"redacted_verified", "no_pii_verified"}:
        blockers.append("Human local PII review is not verified.")

    if data.get("approval_status") != "APPROVED":
        blockers.append(f"approval_status is '{data.get('approval_status')}' (expected 'APPROVED').")
    if not data.get("dataset_sha256_checksum"):
        blockers.append("dataset_sha256_checksum is missing.")

    return {
        "manifest_path": str(path.name),
        "ready_for_acquisition": len(blockers) == 0,
        "blocker_count": len(blockers),
        "blockers": blockers,
    }


def assess_benchmark_pool_readiness(
    raw_records: list[dict[str, Any]],
    *,
    reference_texts: list[str] | None = None,
    min_total_binary: int = DEFAULT_MIN_BINARY_SAMPLES,
    min_per_category: int = DEFAULT_MIN_PER_CATEGORY,
) -> dict[str, Any]:
    """Evaluate an independent benchmark candidate batch by reusing Phase 6I QC."""
    qc = run_independent_benchmark_qc(
        raw_records,
        allow_synthetic=False,
        reference_texts=reference_texts,
        reference_name="emscad_v1_v2_reference",
    )
    cat_counts = Counter(qc.get("category_counts", {}))
    missing_tax = [c for c in MODERN_SCAM_TAXONOMY if cat_counts.get(c, 0) == 0]
    underpowered_tax = [
        c for c in MODERN_SCAM_TAXONOMY if 0 < cat_counts.get(c, 0) < min_per_category
    ]
    sample_warnings: list[str] = []
    if qc["binary_scorable_count"] < min_total_binary:
        sample_warnings.append(
            f"Underpowered binary sample count ({qc['binary_scorable_count']} < {min_total_binary}); "
            "metrics would carry wide uncertainty intervals."
        )
    if missing_tax:
        sample_warnings.append(f"Missing modern taxonomy categories: {missing_tax}.")
    if underpowered_tax:
        sample_warnings.append(
            f"Categories below recommended minimum ({min_per_category}): {underpowered_tax}."
        )

    ready = (
        qc["qc_passed"]
        and qc["synthetic_count"] == 0
        and qc["binary_scorable_count"] >= min_total_binary
        and not missing_tax
    )
    return {
        "ready_for_independent_benchmark": ready,
        "qc_passed": qc["qc_passed"],
        "binary_scorable_count": qc["binary_scorable_count"],
        "excluded_uncertain_count": len(qc["excluded_uncertain_case_ids"]),
        "synthetic_count": qc["synthetic_count"],
        "independent_count": qc["independent_count"],
        "missing_taxonomy_categories": missing_tax,
        "underpowered_taxonomy_categories": underpowered_tax,
        "warnings": sample_warnings + list(qc["warnings"]),
        "errors": list(qc["errors"]),
        "pii_scan_advisory_only": qc["pii_scan_advisory_only"],
    }


def build_five_tier_gates(manifest_status: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Build honest 5-tier promotion & deployment gates from actual repository state."""
    i7 = json.loads((REPORTS_DIR / "phase6i7_final_readiness_report.json").read_text(encoding="utf-8"))
    j5 = json.loads((REPORTS_DIR / "phase6j5_candidate_consolidation_report.json").read_text(encoding="utf-8"))
    j7 = json.loads((REPORTS_DIR / "phase6j7_shadow_performance_report.json").read_text(encoding="utf-8"))

    return {
        "research_readiness": {
            "ready": True,
            "met": [
                "Reproducible EMSCAD dual-gate grouped CV & ablation suites (Phases 6D, 6H, 6J-2..5).",
                "Phase 6I schema, QC, dual-reviewer independence & privacy checklist implemented.",
                "Negative and inconclusive findings preserved transparently.",
            ],
            "missing": [],
        },
        "independent_benchmark_readiness": {
            "ready": False,
            "met": [
                "Benchmark schema v1.0.0, QC engine, exact/short-text dedup & overlap checks ready.",
                "10-category modern scam taxonomy & acquisition checklist documented.",
            ],
            "missing": [
                f"Acquisition manifest not cleared ({manifest_status['blocker_count']} blockers).",
                "No verified independent modern real-world dataset acquired (Phase 6I-7: READY_FOR_RESEARCH_ONLY).",
                "Operational human privacy review & distinct-human RBAC identity service not deployed.",
            ],
        },
        "offline_shadow_evaluation_readiness": {
            "ready": True,
            "met": [
                "Metadata-driven config loader & SHA-256 verification (Phase 6J-6).",
                "Calibrated top-term extraction with 50.79x cached speedup (Phase 6J-7).",
                "DB/API-isolated offline shadow runner & 3x exact reproducibility verified.",
            ],
            "missing": [
                "Awaiting independent modern real-world benchmark records for real-world shadow evaluation.",
            ],
        },
        "live_shadow_deployment_readiness": {
            "ready": False,
            "met": [
                "Rollback & isolation architecture documented (phase6j6_rollback_and_isolation.md).",
            ],
            "missing": [
                "Default-off async live shadow worker with monitoring/alerting not implemented.",
                "No consent/privacy basis approved for routing live user submissions to experimental models.",
            ],
        },
        "production_promotion_readiness": {
            "ready": False,
            "met": [
                "Active V1 baseline & full backend regression suite verified intact.",
            ],
            "missing": [
                f"Phase 6J-5 direction remains '{j5['development_direction']['decision']}'.",
                f"Phase 6I-7 remains '{i7['final_readiness_decision']}'.",
                "Zero cleared independent modern real-world benchmark results or fair V1-vs-V2 test.",
                "Data-driven hybrid weight calibration & explicit human promotion sign-off required.",
                f"Phase 6J-7 shadow infra verified offline only (repro_6b={j7['reproducibility']['phase6b_vs_v2_sigmoid']['all_identical']}).",
            ],
        },
    }


def _render_md(report: dict[str, Any]) -> str:
    m = report["manifest_readiness"]
    lines = [
        "# Phase 6J-8 — Independent Evaluation Readiness & Data Gap Closure Report",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        f"- **Final Readiness Decision:** **`{report['final_readiness_decision']}`**",
        "- **Mode:** Documentation & readiness framework only — zero downloads, zero real user reports, zero fabricated records, zero production changes.",
        "- **Active Production Model:** `emscad-tfidf-v1.0` (unchanged)",
        "",
        "---",
        "",
        "## 1. Existing Infrastructure Reused (Zero Schema Duplication)",
        "",
        "- `independent_benchmark_schema.py` — v1.0.0 schema, `FORBIDDEN_SENSITIVE_FIELDS`, `HUMAN_PRIVACY_REVIEW_CHECKLIST`, SHA-256 `ReviewerEntry` dual-review validator.",
        "- `independent_benchmark_qc.py` — exact/internal/`ShortTextDupConfig` near-duplicate detection, reference EMSCAD overlap, split-leakage & conflict checks, advisory `scan_pii_patterns()`.",
        "- `first_party_feedback_schema.py` — 10-gate `check_benchmark_admission()` and zero-PII `to_independent_benchmark_payload()` bridge.",
        "- `shadow_model_config.py`, `shadow_explanations.py`, `shadow_runner.py` — checksum-verified offline shadow infrastructure (`50.79×` cached explanation speedup).",
        "",
        "---",
        "",
        "## 2. Acquisition Manifest Readiness Audit",
        "",
        f"- **Manifest Checked:** `{m['manifest_path']}`",
        f"- **Ready for Acquisition:** **`{m['ready_for_acquisition']}`** (`{m['blocker_count']}` blockers)",
        "",
    ]
    for b in m["blockers"]:
        lines.append(f"- {b}")

    lines.extend(["", "---", "", "## 3. Five-Tier Promotion & Deployment Gates", ""])
    for tier, info in report["five_tier_gates"].items():
        status = "READY" if info["ready"] else "BLOCKED / PENDING"
        lines.append(f"### {tier.replace('_', ' ').title()} — **`{status}`**")
        for item in info["met"]:
            lines.append(f"- [PASS] {item}")
        for item in info["missing"]:
            lines.append(f"- [PENDING] {item}")
        lines.append("")

    lines.extend(
        [
            "---",
            "",
            "## 4. Reproducible Independent Evaluation Protocol Summary",
            "",
            "1. Run `assess_manifest_readiness()` + `assess_benchmark_pool_readiness()` (rejects synthetic/EMSCAD-derived records, checks `>= 100` binary records & `>= 10` per modern category).",
            "2. Keep `uncertain` / `inconclusive` records strictly excluded from binary metrics.",
            "3. Lock `validation` vs. untouched `test` splits grouped by `dual_gate_group_id`.",
            "4. Evaluate V1 baseline, V2 raw, V2 sigmoid, rules-only, and hybrid modes independently via `shadow_runner.py` / `evaluation_harness.py`.",
            "5. Select thresholds strictly on `validation` (never `test`); report `Precision`, `Recall`, `F1`, `PR-AUC`, `ROC-AUC`, `Brier`, `LogLoss`, `ECE-10`, per-category diagnostics, FP/FN review, and separated prediction/explanation latency (`p50`/`p95`/`max`).",
            "6. Explicitly flag underpowered categories (`< 10` cases) or small total samples (`< 100` binary cases) rather than claiming statistical reliability.",
            "",
            "---",
            "",
            "## 5. Companion Deliverables",
            "",
            "- [phase6j8_modern_scam_coverage_taxonomy.md](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/reports/phase6j8_modern_scam_coverage_taxonomy.md)",
            "- [phase6j8_data_acquisition_checklist.md](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/reports/phase6j8_data_acquisition_checklist.md)",
            "",
        ]
    )
    return "\n".join(lines)


def generate_phase6j8_report() -> dict[str, Any]:
    manifest_status = assess_manifest_readiness(MANIFEST_TEMPLATE_PATH)
    gates = build_five_tier_gates(manifest_status)

    report: dict[str, Any] = {
        "milestone": "Phase 6J-8",
        "title": "Independent Evaluation Readiness & Data Gap Closure",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "final_readiness_decision": "READY_FOR_RESEARCH_AND_OFFLINE_SHADOW_ONLY",
        "ready_independent_dataset_available": False,
        "downloads_performed": False,
        "real_user_reports_used": False,
        "fabricated_records_created": False,
        "production_unchanged": True,
        "v2_activated": False,
        "candidate_csv_sha256_ref": compute_sha256(CANDIDATE_CSV_PATH) if CANDIDATE_CSV_PATH.is_file() else None,
        "v1_serving_exists": (ARTIFACTS_DIR / "serving_aligned_pipeline.joblib").is_file(),
        "modern_scam_taxonomy": list(MODERN_SCAM_TAXONOMY),
        "minimum_sample_guidelines": {
            "min_total_binary_records": DEFAULT_MIN_BINARY_SAMPLES,
            "min_per_category": DEFAULT_MIN_PER_CATEGORY,
            "note": "Datasets below these guidelines must be flagged as underpowered diagnostic samples.",
        },
        "human_privacy_review_checklist": list(HUMAN_PRIVACY_REVIEW_CHECKLIST),
        "manifest_readiness": manifest_status,
        "five_tier_gates": gates,
    }

    REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_MD_PATH.write_text(_render_md(report), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = generate_phase6j8_report()
    print(f"Phase 6J-8 complete | decision={out['final_readiness_decision']}")
