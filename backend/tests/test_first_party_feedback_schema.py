"""Focused synthetic unit tests for Phase 6I-4 first-party feedback schema."""

import copy
from typing import Any

from ml.evaluation.first_party_feedback_schema import (
    check_benchmark_admission,
    validate_feedback_record,
)


_REV_HASH_1 = "1" * 64
_REV_HASH_2 = "2" * 64


def _valid_feedback(**overrides: Any) -> dict[str, Any]:
    label = overrides.get("verification_label", "verified_fraudulent")
    base: dict[str, Any] = {
        "feedback_id": "123e4567-e89b-12d3-a456-426614174000",
        "consent": {
            "explicit_opt_in": True,
            "separate_from_app_terms": True,
            "consent_version": "feedback-consent-v1.0",
            "consented_at": "2026-12-30T10:00:00Z",
            "purpose": "Anonymous evaluation of recruitment scam detection accuracy.",
            "collected_fields": ["minimal_text", "opaque_analysis_ref"],
            "evaluation_use_permitted": True,
            "training_use_permitted": False,
            "retention_policy_id": "ret-180d-v1",
            "withdrawal_process_ref": "settings/privacy/withdraw",
            "retain_anonymized_stats_after_withdrawal": True,
        },
        "minimal_text": "Synthetic redacted posting mentioning an upfront activation fee.",
        "opaque_analysis_ref": "anon_ref_00012345",
        "privacy_review_status": "redacted_verified",
        "evidence_status": "corroborated",
        "evidence_category": "documented_payment_demand_or_impersonation",
        "reviewer_status": "dual_review_complete",
        "verification_label": "verified_fraudulent",
        "retention_status": "active",
        "review_entries": [
            {
                "reviewer_id_hash": _REV_HASH_1,
                "decision": label,
                "completed": True,
                "reviewed_at": "2026-12-30T10:15:00Z",
            },
            {
                "reviewer_id_hash": _REV_HASH_2,
                "decision": label,
                "completed": True,
                "reviewed_at": "2026-12-30T10:45:00Z",
            },
        ],
    }
    base.update(overrides)
    return base


def test_valid_feedback_passes_validation_and_benchmark_admission() -> None:
    rec, errs = validate_feedback_record(_valid_feedback())
    assert rec is not None and errs == []
    assert rec.consent.training_use_permitted is False

    admitted, reasons = check_benchmark_admission(
        rec,
        provenance_documented=True,
        dedup_overlap_passed=True,
        license_retention_satisfied=True,
    )
    assert admitted is True and reasons == []


def test_forbidden_pii_and_credential_fields_rejected() -> None:
    for key in ("email", "reporter_email", "phone_number", "password", "token", "ssn", "bank_account"):
        payload = _valid_feedback()
        payload[key] = "redacted_placeholder"
        rec, errs = validate_feedback_record(payload)
        assert rec is None
        assert any("Forbidden PII" in e for e in errs)


def test_consent_rejects_app_terms_bundle_and_missing_opt_in() -> None:
    bad_bundle = _valid_feedback()
    bad_bundle["consent"]["separate_from_app_terms"] = False
    rec, errs = validate_feedback_record(bad_bundle)
    assert rec is None and any("separate_from_app_terms" in e for e in errs)

    bad_opt = _valid_feedback()
    bad_opt["consent"]["explicit_opt_in"] = False
    rec2, errs2 = validate_feedback_record(bad_opt)
    assert rec2 is None and any("explicit_opt_in" in e for e in errs2)


def test_unredacted_pii_in_text_blocks_redacted_verified_status() -> None:
    payload = _valid_feedback(
        minimal_text="Reach out to scammer@example.org or +1 555-234-5678 for payment."
    )
    rec, errs = validate_feedback_record(payload)
    assert rec is None and any("PII patterns" in e for e in errs)


def test_verified_label_requires_corroborated_evidence_and_dual_review() -> None:
    payload = _valid_feedback(
        evidence_status="pending_verification",
        reviewer_status="single_review_pending",
    )
    rec, errs = validate_feedback_record(payload)
    assert rec is None
    assert any("corroborated" in e for e in errs)
    assert any("dual_review_complete" in e for e in errs)


def test_inconclusive_withdrawn_and_failed_gates_block_benchmark_admission() -> None:
    inc_payload = _valid_feedback(
        verification_label="inconclusive",
        evidence_status="insufficient",
        reviewer_status="disagreement_needs_adjudication",
    )
    inc_rec, errs = validate_feedback_record(inc_payload)
    assert inc_rec is not None and errs == []
    admitted, reasons = check_benchmark_admission(
        inc_rec,
        provenance_documented=True,
        dedup_overlap_passed=True,
        license_retention_satisfied=True,
    )
    assert admitted is False
    assert len(reasons) >= 3

    w_payload = _valid_feedback(retention_status="withdrawal_requested")
    w_payload["consent"] = copy.deepcopy(w_payload["consent"])
    w_payload["consent"]["evaluation_use_permitted"] = False
    w_rec, errs2 = validate_feedback_record(w_payload)
    assert w_rec is not None and errs2 == []
    adm2, r2 = check_benchmark_admission(
        w_rec,
        provenance_documented=False,
        dedup_overlap_passed=False,
        license_retention_satisfied=False,
    )
    assert adm2 is False
    assert len(r2) == 5


def test_invalid_uuid_and_opaque_ref_rejected() -> None:
    rec, errs = validate_feedback_record(
        _valid_feedback(feedback_id="not-a-uuid", opaque_analysis_ref="user@example.org")
    )
    assert rec is None
    assert any("UUID" in e for e in errs)
    assert any("opaque_analysis_ref" in e for e in errs)
