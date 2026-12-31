"""Focused unit tests for Phase 6I-2 independent benchmark schema & QC.

All fixtures below are purely synthetic test records — zero real-world cases
or user reports are included.
"""

from typing import Any

from ml.evaluation.independent_benchmark_qc import (
    filter_scorable_binary_records,
    run_independent_benchmark_qc,
    scan_pii_patterns,
)
from ml.evaluation.independent_benchmark_schema import (
    UNKNOWN_VALUE,
    validate_benchmark_record,
)


_REV_HASH_1 = "a" * 64
_REV_HASH_2 = "b" * 64


def _valid_fixture(**overrides: Any) -> dict[str, Any]:
    label = overrides.get("label", "fraudulent")
    base: dict[str, Any] = {
        "case_id": "FIX-001",
        "source_name": "synthetic_test_fixture",
        "source_url": "https://fixture.example/case-001",
        "source_type": "independent_public_posting",
        "collection_date": "2026-12-30",
        "publication_date": "2026-12-20",
        "category": "upfront_payment_requests",
        "job_text": "Synthetic fixture posting requesting an upfront verification deposit before interview.",
        "label": "fraudulent",
        "label_evidence": "Confirmed independent investigation report documenting payment demand.",
        "label_confidence": "high",
        "review_status": "verified_dual_review",
        "reviewer_notes": "Dual-reviewed synthetic test fixture.",
        "license_status": "cleared",
        "pii_review_status": "redacted_verified",
        "provenance_status": "verified_independent",
        "duplicate_group_id": "grp_fix_001",
        "split": "benchmark_holdout",
        "review_entries": [
            {
                "reviewer_id_hash": _REV_HASH_1,
                "decision": label if label in {"fraudulent", "genuine", "uncertain"} else "fraudulent",
                "completed": True,
                "reviewed_at": "2026-12-30T09:00:00Z",
            },
            {
                "reviewer_id_hash": _REV_HASH_2,
                "decision": label if label in {"fraudulent", "genuine", "uncertain"} else "fraudulent",
                "completed": True,
                "reviewed_at": "2026-12-30T09:30:00Z",
            },
        ],
    }
    base.update(overrides)
    return base


def test_valid_fraudulent_genuine_and_uncertain_fixtures_pass() -> None:
    batch = [
        _valid_fixture(case_id="FIX-1", duplicate_group_id="g1", label="fraudulent"),
        _valid_fixture(
            case_id="FIX-2",
            duplicate_group_id="g2",
            label="genuine",
            category="genuine_suspicious_looking_language",
            job_text="Synthetic genuine engineering job with biweekly direct deposit payroll.",
            label_evidence="Verified employer career portal with corporate domain confirmation.",
        ),
        _valid_fixture(
            case_id="FIX-3",
            duplicate_group_id="g3",
            label="uncertain",
            label_confidence="low",
            review_status="disagreement_needs_adjudication",
            job_text="Synthetic ambiguous short contract post lacking domain verification.",
            label_evidence=UNKNOWN_VALUE,
            license_status=UNKNOWN_VALUE,
            pii_review_status="pending_review",
        ),
    ]
    res = run_independent_benchmark_qc(batch)
    assert res["qc_passed"] is True
    assert res["valid_records"] == 3
    assert res["binary_scorable_count"] == 2
    assert res["excluded_uncertain_case_ids"] == ["FIX-3"]
    assert res["warnings"]  # UNKNOWN license & pending PII flagged as warnings


def test_schema_rejects_invalid_label_missing_evidence_and_weak_evidence() -> None:
    _, err_lbl = validate_benchmark_record(_valid_fixture(label="spam"))
    assert any("invalid label" in e for e in err_lbl)

    _, err_ev = validate_benchmark_record(_valid_fixture(label_evidence=UNKNOWN_VALUE))
    assert any("label_evidence" in e for e in err_ev)

    _, err_weak = validate_benchmark_record(
        _valid_fixture(label_evidence="Flagged by model prediction only")
    )
    assert any("solely on model predictions" in e for e in err_weak)

    _, err_unc = validate_benchmark_record(
        _valid_fixture(label="uncertain", label_confidence="high")
    )
    assert any("cannot have label_confidence='high'" in e for e in err_unc)


def test_schema_rejects_emscad_derived_synthetic_and_unverified_compliance() -> None:
    _, err_emscad = validate_benchmark_record(
        _valid_fixture(provenance_status="emscad_derived")
    )
    assert any("emscad_derived" in e for e in err_emscad)

    _, err_synth = validate_benchmark_record(
        _valid_fixture(source_type="synthetic", provenance_status="synthetic_diagnostic")
    )
    assert any("synthetic record rejected" in e for e in err_synth)

    # Allowed only when caller explicitly evaluates a synthetic pool
    rec, err_ok = validate_benchmark_record(
        _valid_fixture(source_type="synthetic", provenance_status="synthetic_diagnostic"),
        allow_synthetic=True,
    )
    assert rec is not None and err_ok == []

    _, err_lic = validate_benchmark_record(_valid_fixture(license_status=UNKNOWN_VALUE))
    assert any("license_status" in e for e in err_lic)

    _, err_pii = validate_benchmark_record(_valid_fixture(pii_review_status="failed_contains_pii"))
    assert any("failed_contains_pii" in e for e in err_pii)


def test_qc_catches_duplicates_conflicts_split_leakage_and_pii_leaks() -> None:
    batch = [
        _valid_fixture(case_id="D-1", duplicate_group_id="g_dup", split="train"),
        _valid_fixture(
            case_id="D-2",
            duplicate_group_id="g_dup",
            split="test",
            label="genuine",
        ),
        _valid_fixture(
            case_id="PII-1",
            duplicate_group_id="g_pii",
            job_text="Contact recruiter@example.org or call +1 555-234-5678 immediately.",
            pii_review_status="redacted_verified",
        ),
    ]
    res = run_independent_benchmark_qc(batch)
    assert res["qc_passed"] is False
    assert len(res["exact_duplicate_groups"]) == 1
    assert len(res["conflicting_label_groups"]) >= 1
    assert len(res["split_leakage_groups"]) == 1
    assert any("unredacted PII" in e for e in res["errors"])
    assert scan_pii_patterns("send 0x1234567890abcdef1234567890abcdef12345678") == [
        "crypto_wallet_address"
    ]


def test_qc_catches_near_duplicate_overlap_with_reference_dataset() -> None:
    ref = [
        "remote warehouse inventory coordinator manage supplier schedules and freight manifests across regional hubs daily"
    ]
    cand = [
        _valid_fixture(
            case_id="REF-1",
            job_text=(
                "remote warehouse inventory coordinator manage supplier schedules and "
                "freight manifests across regional hubs weekly"
            ),
        )
    ]
    res = run_independent_benchmark_qc(cand, reference_texts=ref, reference_name="mock_emscad")
    assert res["qc_passed"] is False
    assert len(res["reference_near_overlaps"]) == 1


def test_filter_scorable_binary_records_excludes_uncertain() -> None:
    r1, _ = validate_benchmark_record(_valid_fixture(case_id="B-1", label="fraudulent"))
    r2, _ = validate_benchmark_record(
        _valid_fixture(
            case_id="B-2",
            label="genuine",
            job_text="Legitimate software engineer role with transparent hiring.",
        )
    )
    r3, _ = validate_benchmark_record(
        _valid_fixture(
            case_id="B-3",
            label="uncertain",
            label_confidence="low",
            review_status="unreviewed",
            license_status=UNKNOWN_VALUE,
            pii_review_status="pending_review",
            job_text="Ambiguous incomplete listing needing more evidence.",
        )
    )
    assert r1 and r2 and r3
    scorable, excluded = filter_scorable_binary_records([r1, r2, r3])
    assert [r.case_id for r in scorable] == ["B-1", "B-2"]
    assert excluded == ["B-3"]
