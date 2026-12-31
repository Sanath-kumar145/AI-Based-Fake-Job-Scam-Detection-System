"""Focused tests for Phase 6J-8 independent evaluation readiness framework."""

from __future__ import annotations

import json

import pytest

from ml.evaluation.independent_evaluation_readiness import (
    MANIFEST_TEMPLATE_PATH,
    MODERN_SCAM_TAXONOMY,
    REPORT_JSON_PATH,
    REPORT_MD_PATH,
    assess_benchmark_pool_readiness,
    assess_manifest_readiness,
)
from ml.evaluation.independent_benchmark_schema import UNKNOWN_VALUE

_REV_1 = "a" * 64
_REV_2 = "b" * 64


def test_blank_acquisition_manifest_is_blocked() -> None:
    res = assess_manifest_readiness(MANIFEST_TEMPLATE_PATH)
    assert res["ready_for_acquisition"] is False
    assert res["blocker_count"] >= 8
    assert any("template_only" in b for b in res["blockers"])


def test_taxonomy_contains_all_ten_required_modern_categories() -> None:
    assert len(MODERN_SCAM_TAXONOMY) == 10
    assert len(set(MODERN_SCAM_TAXONOMY)) == 10
    assert "genuine_suspicious_looking_legitimate_ads" in MODERN_SCAM_TAXONOMY


def test_pool_readiness_flags_underpowered_and_rejects_synthetic() -> None:
    synthetic_rec = {
        "case_id": "S-1",
        "source_name": "synth_test",
        "source_url": "https://fixture.example/s1",
        "source_type": "synthetic",
        "collection_date": "2026-12-30",
        "publication_date": "2026-12-20",
        "category": MODERN_SCAM_TAXONOMY[0],
        "job_text": "Synthetic remote job asking for upfront fee deposit.",
        "label": "fraudulent",
        "label_evidence": "Confirmed synthetic test fixture.",
        "label_confidence": "high",
        "review_status": "verified_dual_review",
        "reviewer_notes": "Fixture",
        "license_status": "cleared",
        "pii_review_status": "no_pii_verified",
        "provenance_status": "synthetic_diagnostic",
        "duplicate_group_id": "g_s1",
        "split": "benchmark_holdout",
        "review_entries": [
            {"reviewer_id_hash": _REV_1, "decision": "fraudulent", "completed": True, "reviewed_at": "2026-12-30T10:00:00Z"},
            {"reviewer_id_hash": _REV_2, "decision": "fraudulent", "completed": True, "reviewed_at": "2026-12-30T10:05:00Z"},
        ],
    }
    res_syn = assess_benchmark_pool_readiness([synthetic_rec])
    assert res_syn["ready_for_independent_benchmark"] is False
    assert res_syn["qc_passed"] is False

    # Independent but tiny pool passes QC yet is flagged underpowered & NOT ready
    ind_rec = {
        **synthetic_rec,
        "case_id": "I-1",
        "source_type": "independent_public_posting",
        "provenance_status": "verified_independent",
        "duplicate_group_id": "g_i1",
    }
    res_small = assess_benchmark_pool_readiness([ind_rec], min_total_binary=10, min_per_category=2)
    assert res_small["qc_passed"] is True
    assert res_small["ready_for_independent_benchmark"] is False
    assert any("Underpowered" in w for w in res_small["warnings"])
    assert len(res_small["missing_taxonomy_categories"]) == 9


def test_phase6j8_reports_valid_if_generated() -> None:
    if not REPORT_JSON_PATH.is_file():
        pytest.skip("Phase 6J-8 report not yet generated.")
    data = json.loads(REPORT_JSON_PATH.read_text(encoding="utf-8"))
    assert data["milestone"] == "Phase 6J-8"
    assert data["ready_independent_dataset_available"] is False
    assert data["downloads_performed"] is False
    assert data["real_user_reports_used"] is False
    assert data["fabricated_records_created"] is False
    assert data["production_unchanged"] is True
    assert data["v2_activated"] is False
    assert len(data["modern_scam_taxonomy"]) == 10
    assert set(data["five_tier_gates"].keys()) == {
        "research_readiness",
        "independent_benchmark_readiness",
        "offline_shadow_evaluation_readiness",
        "live_shadow_deployment_readiness",
        "production_promotion_readiness",
    }
    assert REPORT_MD_PATH.is_file()
    assert data["manifest_readiness"]["ready_for_acquisition"] is False
    assert UNKNOWN_VALUE == "UNKNOWN"
