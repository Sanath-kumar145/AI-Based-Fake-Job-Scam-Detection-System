"""Interoperability, security, and QC regression tests for Phase 6I-1 through 6I-6.

All records below are purely synthetic test fixtures — zero real-world cases,
user reports, real reviewer identities, or PII are included.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from typing import Any

import pytest

from ml.evaluation.first_party_feedback_schema import (
    FORBIDDEN_PII_FIELDS,
    check_benchmark_admission,
    to_independent_benchmark_payload,
    validate_feedback_record,
)
from ml.evaluation.independent_benchmark_qc import (
    ShortTextDupConfig,
    run_independent_benchmark_qc,
    scan_pii_patterns,
)
from ml.evaluation.independent_benchmark_schema import (
    HUMAN_PRIVACY_REVIEW_CHECKLIST,
    UNKNOWN_VALUE,
    validate_benchmark_record,
)

# Purely synthetic SHA-256-shaped hex digests (not real user/reviewer IDs)
_REV_A = "a" * 64
_REV_B = "b" * 64
_REV_C = "c" * 64


def _review_entries(
    decision_a: str,
    decision_b: str | None = None,
    *,
    hash_a: str = _REV_A,
    hash_b: str = _REV_B,
    completed_a: bool = True,
    completed_b: bool = True,
) -> list[dict[str, Any]]:
    return [
        {
            "reviewer_id_hash": hash_a,
            "decision": decision_a,
            "completed": completed_a,
            "reviewed_at": "2026-12-30T10:15:00Z",
        },
        {
            "reviewer_id_hash": hash_b,
            "decision": decision_a if decision_b is None else decision_b,
            "completed": completed_b,
            "reviewed_at": "2026-12-30T10:45:00Z",
        },
    ]


def _valid_feedback(**overrides: Any) -> dict[str, Any]:
    label = overrides.get("verification_label", "verified_fraudulent")
    base: dict[str, Any] = {
        "feedback_id": "123e4567-e89b-12d3-a456-426614174111",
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
        "minimal_text": (
            "Synthetic redacted recruitment message demanding a refundable device deposit "
            "before confirming an online interview slot."
        ),
        "opaque_analysis_ref": "anon_ref_6i5_0001",
        "privacy_review_status": "redacted_verified",
        "evidence_status": "corroborated",
        "evidence_category": "documented_payment_demand_or_impersonation",
        "reviewer_status": "dual_review_complete",
        "verification_label": "verified_fraudulent",
        "retention_status": "active",
        "review_entries": _review_entries(label),
    }
    base.update(overrides)
    return base


def _valid_benchmark(**overrides: Any) -> dict[str, Any]:
    label = overrides.get("label", "fraudulent")
    base: dict[str, Any] = {
        "case_id": "IOP-001",
        "source_name": "synthetic_interop_fixture",
        "source_url": "https://fixture.example/iop-001",
        "source_type": "independent_public_posting",
        "collection_date": "2026-12-30",
        "publication_date": "2026-12-21",
        "category": "upfront_payment_requests",
        "job_text": (
            "Synthetic posting asking applicants to pay an upfront software activation fee "
            "via gift voucher before onboarding."
        ),
        "label": "fraudulent",
        "label_evidence": "Corroborated independent review documenting payment demand.",
        "label_confidence": "high",
        "review_status": "verified_dual_review",
        "reviewer_notes": "Synthetic dual-reviewed interop fixture.",
        "license_status": "cleared",
        "pii_review_status": "redacted_verified",
        "provenance_status": "verified_independent",
        "duplicate_group_id": "grp_iop_001",
        "split": "benchmark_holdout",
        "review_entries": _review_entries(label if label in {"fraudulent", "genuine", "uncertain"} else "fraudulent"),
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Phase 6I-5 Interoperability tests (updated with synthetic review_entries)
# ---------------------------------------------------------------------------

def test_end_to_end_synthetic_feedback_to_benchmark_qc_workflow() -> None:
    fraud_fb, errs1 = validate_feedback_record(_valid_feedback())
    assert fraud_fb is not None and errs1 == []

    genuine_fb, errs2 = validate_feedback_record(
        _valid_feedback(
            feedback_id="223e4567-e89b-12d3-a456-426614174222",
            minimal_text=(
                "Synthetic legitimate software engineering role offering salaried employment "
                "with biweekly direct deposit payroll and structured technical interviews."
            ),
            opaque_analysis_ref="anon_ref_6i5_0002",
            evidence_category="official_company_confirmation",
            verification_label="verified_genuine",
        )
    )
    assert genuine_fb is not None and errs2 == []

    p_fraud = to_independent_benchmark_payload(
        fraud_fb,
        category="upfront_payment_requests",
        collection_date="2026-12-30",
        duplicate_group_id="grp_fp_1",
        provenance_documented=True,
        dedup_overlap_passed=True,
        license_retention_satisfied=True,
    )
    p_genuine = to_independent_benchmark_payload(
        genuine_fb,
        category="genuine_suspicious_looking_language",
        collection_date="2026-12-30",
        duplicate_group_id="grp_fp_2",
        provenance_documented=True,
        dedup_overlap_passed=True,
        license_retention_satisfied=True,
    )

    assert p_fraud["label"] == "fraudulent"
    assert p_genuine["label"] == "genuine"
    assert p_fraud["source_type"] == "verified_first_party_opt_in"
    assert len(p_fraud["review_entries"]) == 2
    assert {e["decision"] for e in p_fraud["review_entries"]} == {"fraudulent"}
    assert {e["decision"] for e in p_genuine["review_entries"]} == {"genuine"}
    assert not (set(p_fraud.keys()) & FORBIDDEN_PII_FIELDS)
    assert not (set(p_genuine.keys()) & FORBIDDEN_PII_FIELDS)

    rec, rec_errs = validate_benchmark_record(p_fraud)
    assert rec is not None and rec_errs == []

    qc = run_independent_benchmark_qc([p_fraud, p_genuine])
    assert qc["qc_passed"] is True
    assert qc["valid_records"] == 2
    assert qc["binary_scorable_count"] == 2
    assert qc["independent_count"] == 2
    assert qc["synthetic_count"] == 0
    assert qc["excluded_uncertain_case_ids"] == []
    assert qc["pii_scan_advisory_only"] is True


def test_missing_source_provenance_and_medium_confidence_compliance_rejected() -> None:
    missing_prov = _valid_benchmark()
    del missing_prov["provenance_status"]
    rec, errs = validate_benchmark_record(missing_prov)
    assert rec is None
    assert any("provenance_status" in e for e in errs)

    for conf in ("medium", "low"):
        bad_lic = _valid_benchmark(
            label_confidence=conf,
            review_status="single_review_pending",
            license_status=UNKNOWN_VALUE,
        )
        r_lic, e_lic = validate_benchmark_record(bad_lic)
        assert r_lic is None
        assert any("license_status" in e for e in e_lic)

        bad_pii = _valid_benchmark(
            label_confidence=conf,
            review_status="single_review_pending",
            pii_review_status="pending_review",
        )
        r_pii, e_pii = validate_benchmark_record(bad_pii)
        assert r_pii is None
        assert any("pii_review_status" in e for e in e_pii)


def test_unknown_and_restricted_license_blocked_on_scorable_records() -> None:
    for lic in (UNKNOWN_VALUE, "restricted_not_permitted"):
        rec, errs = validate_benchmark_record(
            _valid_benchmark(
                label="genuine",
                label_confidence="low",
                review_status="single_review_pending",
                license_status=lic,
            )
        )
        assert rec is None
        assert any("license_status" in e for e in errs)

    qc = run_independent_benchmark_qc(
        [
            _valid_benchmark(
                case_id="UNC-LIC",
                label="uncertain",
                label_confidence="low",
                review_status="unreviewed",
                label_evidence=UNKNOWN_VALUE,
                license_status=UNKNOWN_VALUE,
                pii_review_status="pending_review",
                review_entries=None,
            )
        ]
    )
    assert qc["qc_passed"] is True
    assert qc["binary_scorable_count"] == 0
    assert qc["excluded_uncertain_case_ids"] == ["UNC-LIC"]
    assert any("UNKNOWN" in w for w in qc["warnings"])


def test_unredacted_pii_in_feedback_and_benchmark_blocked() -> None:
    pii_samples = [
        ("email_address", "Email recruiter@example.org for urgent onboarding."),
        ("phone_number", "Call +1 555-867-5309 right away for the job slot."),
        ("crypto_wallet_address", "Send deposit to 0x1234567890abcdef1234567890abcdef12345678."),
    ]
    for expected_kind, text in pii_samples:
        assert expected_kind in scan_pii_patterns(text)

        fb, fb_errs = validate_feedback_record(_valid_feedback(minimal_text=text))
        assert fb is None
        assert any("PII patterns" in e for e in fb_errs)

        qc = run_independent_benchmark_qc([_valid_benchmark(job_text=text)])
        assert qc["qc_passed"] is False
        assert any("unredacted PII" in e for e in qc["errors"])


def test_uncertain_and_inconclusive_excluded_and_refused_by_bridge() -> None:
    inc_fb, errs = validate_feedback_record(
        _valid_feedback(
            verification_label="inconclusive",
            evidence_status="insufficient",
            evidence_category="none",
            reviewer_status="disagreement_needs_adjudication",
            review_entries=_review_entries("verified_fraudulent", "verified_genuine"),
        )
    )
    assert inc_fb is not None and errs == []
    with pytest.raises(ValueError, match="not eligible for benchmark admission"):
        to_independent_benchmark_payload(
            inc_fb,
            category="remote_work_and_task_scams",
            collection_date="2026-12-30",
            duplicate_group_id="grp_inc",
            provenance_documented=True,
            dedup_overlap_passed=True,
            license_retention_satisfied=True,
        )

    qc = run_independent_benchmark_qc(
        [
            _valid_benchmark(case_id="BIN-1", duplicate_group_id="g1"),
            _valid_benchmark(
                case_id="UNC-1",
                duplicate_group_id="g2",
                label="uncertain",
                label_confidence="low",
                review_status="disagreement_needs_adjudication",
                label_evidence=UNKNOWN_VALUE,
                job_text="Synthetic ambiguous short contractor message needing employer verification.",
                review_entries=_review_entries("fraudulent", "genuine"),
            ),
        ]
    )
    assert qc["qc_passed"] is True
    assert qc["valid_records"] == 2
    assert qc["binary_scorable_count"] == 1
    assert qc["excluded_uncertain_case_ids"] == ["UNC-1"]


def test_withdrawn_consent_blocks_benchmark_admission_and_bridge() -> None:
    payload = _valid_feedback(retention_status="withdrawal_requested")
    payload["consent"] = copy.deepcopy(payload["consent"])
    payload["consent"]["evaluation_use_permitted"] = False
    rec, errs = validate_feedback_record(payload)
    assert rec is not None and errs == []

    admitted, reasons = check_benchmark_admission(
        rec,
        provenance_documented=True,
        dedup_overlap_passed=True,
        license_retention_satisfied=True,
    )
    assert admitted is False
    assert any("Retention status" in r for r in reasons)
    assert any("evaluation/benchmark use" in r for r in reasons)

    with pytest.raises(ValueError, match="not eligible for benchmark admission"):
        to_independent_benchmark_payload(
            rec,
            category="upfront_payment_requests",
            collection_date="2026-12-30",
            duplicate_group_id="grp_w",
            provenance_documented=True,
            dedup_overlap_passed=True,
            license_retention_satisfied=True,
        )


def test_conflicting_reviewers_and_corroborated_none_evidence_rejected() -> None:
    disagreed, d_errs = validate_feedback_record(
        _valid_feedback(reviewer_status="disagreement_needs_adjudication")
    )
    assert disagreed is None
    assert any("dual_review_complete" in e for e in d_errs)

    bad_ev, ev_errs = validate_feedback_record(
        _valid_feedback(
            verification_label="inconclusive",
            evidence_status="corroborated",
            evidence_category="none",
            reviewer_status="single_review_pending",
            review_entries=None,
        )
    )
    assert bad_ev is None
    assert any("non-'none' evidence_category" in e for e in ev_errs)


def test_exact_and_internal_near_duplicates_caught() -> None:
    base_text = (
        "remote warehouse inventory coordinator manage supplier schedules freight manifests "
        "regional hubs daily full benefits payroll insurance vacation training onboarding "
        "support equipment provided laptop headset tracking compliance audits safety briefings "
        "dispatch logs quality inspections reporting templates team standups"
    )
    near_text = (
        "remote warehouse inventory coordinator manage supplier schedules freight manifests "
        "regional hubs weekly full benefits payroll insurance vacation training onboarding "
        "support equipment provided laptop headset tracking compliance audits safety briefings "
        "dispatch logs quality inspections reporting templates team standups"
    )
    qc = run_independent_benchmark_qc(
        [
            _valid_benchmark(case_id="ND-1", duplicate_group_id="g1", job_text=base_text),
            _valid_benchmark(case_id="ND-2", duplicate_group_id="g2", job_text=base_text),
            _valid_benchmark(
                case_id="ND-3",
                duplicate_group_id="g3",
                job_text=near_text,
                label="genuine",
            ),
        ]
    )
    assert qc["qc_passed"] is False
    assert len(qc["exact_duplicate_groups"]) == 1
    assert len(qc["internal_near_duplicates"]) == 2
    assert len(qc["conflicting_label_groups"]) >= 1
    assert any("Internal near-duplicate" in e for e in qc["errors"])


def test_cross_split_leakage_exact_group_id_and_near_duplicate() -> None:
    shared_text = (
        "regional logistics analyst coordinate carrier dispatch records daily shipment "
        "reconciliation reports eastern hubs invoicing metrics route optimization customs "
        "documentation vendor communication billing verification warehouse capacity "
        "planning freight budgeting safety compliance audits quarterly performance reviews"
    )
    edited_text = (
        "regional logistics analyst coordinate carrier dispatch records weekly shipment "
        "reconciliation reports eastern hubs invoicing metrics route optimization customs "
        "documentation vendor communication billing verification warehouse capacity "
        "planning freight budgeting safety compliance audits quarterly performance reviews"
    )
    qc = run_independent_benchmark_qc(
        [
            _valid_benchmark(
                case_id="SL-1",
                duplicate_group_id="grp_leak",
                split="train",
                job_text=shared_text,
            ),
            _valid_benchmark(
                case_id="SL-2",
                duplicate_group_id="grp_leak",
                split="test",
                job_text="Completely separate synthetic role text for group id leakage test.",
            ),
            _valid_benchmark(
                case_id="SL-3",
                duplicate_group_id=UNKNOWN_VALUE,
                split="test",
                job_text=shared_text,
            ),
            _valid_benchmark(
                case_id="SL-4",
                duplicate_group_id="grp_near",
                split="validation",
                job_text=edited_text,
            ),
        ]
    )
    assert qc["qc_passed"] is False
    assert len(qc["split_leakage_groups"]) >= 2
    assert any("Split leakage in duplicate_group_id" in e for e in qc["errors"])
    assert any("Exact-text split leakage" in e for e in qc["errors"])
    assert any("Near-duplicate split leakage" in e for e in qc["errors"])


def test_emscad_derived_and_synthetic_rejected_from_independent_pool() -> None:
    rec_e, errs_e = validate_benchmark_record(
        _valid_benchmark(provenance_status="emscad_derived")
    )
    assert rec_e is None
    assert any("emscad_derived" in e for e in errs_e)

    rec_e2, errs_e2 = validate_benchmark_record(
        _valid_benchmark(provenance_status="emscad_derived"),
        allow_synthetic=True,
    )
    assert rec_e2 is None
    assert any("emscad_derived" in e for e in errs_e2)

    rec_s, errs_s = validate_benchmark_record(
        _valid_benchmark(source_type="synthetic", provenance_status="synthetic_diagnostic")
    )
    assert rec_s is None
    assert any("synthetic record rejected" in e for e in errs_s)


# ---------------------------------------------------------------------------
# Phase 6I-6 Remediation tests: F-04 (reviewer independence)
# ---------------------------------------------------------------------------

def test_f04_missing_duplicate_identical_and_incomplete_reviewers_rejected() -> None:
    # Missing review_entries
    b_miss = _valid_benchmark()
    del b_miss["review_entries"]
    assert validate_benchmark_record(b_miss)[0] is None

    fb_miss = _valid_feedback()
    del fb_miss["review_entries"]
    assert validate_feedback_record(fb_miss)[0] is None

    # Identical reviewer hashes / duplicate reviewer entry (even with different timestamp)
    b_dup, e_dup = validate_benchmark_record(
        _valid_benchmark(review_entries=_review_entries("fraudulent", hash_a=_REV_A, hash_b=_REV_A))
    )
    assert b_dup is None and any("duplicate reviewer entry" in e for e in e_dup)

    fb_dup, fbe_dup = validate_feedback_record(
        _valid_feedback(
            review_entries=_review_entries("verified_fraudulent", hash_a=_REV_B, hash_b=_REV_B)
        )
    )
    assert fb_dup is None and any("duplicate reviewer entry" in e for e in fbe_dup)

    # Incomplete second reviewer
    b_inc, e_inc = validate_benchmark_record(
        _valid_benchmark(review_entries=_review_entries("fraudulent", completed_b=False))
    )
    assert b_inc is None and any("at least 2 distinct completed" in e for e in e_inc)

    # Invalid hash format & raw reviewer PII keys rejected
    b_raw, e_raw = validate_benchmark_record(
        _valid_benchmark(
            review_entries=[
                {
                    "reviewer_id_hash": "alice@example.org",
                    "decision": "fraudulent",
                    "completed": True,
                    "reviewed_at": "2026-12-30T10:15:00Z",
                },
                {
                    "reviewer_id_hash": _REV_B,
                    "reviewer_name": "Synthetic Reviewer",
                    "decision": "fraudulent",
                    "completed": True,
                    "reviewed_at": "2026-12-30T10:45:00Z",
                },
            ]
        )
    )
    assert b_raw is None
    assert any("64-char hex SHA-256" in e for e in e_raw)
    assert any("forbidden raw identity" in e for e in e_raw)

    # Top-level raw reviewer identity key rejected
    b_top, e_top = validate_benchmark_record(_valid_benchmark(reviewer_email="rev@example.org"))
    assert b_top is None and any("reviewer_email" in e for e in e_top)


def test_f04_conflicting_decisions_require_uncertain_or_inconclusive() -> None:
    b_conf, e_conf = validate_benchmark_record(
        _valid_benchmark(review_entries=_review_entries("fraudulent", "genuine"))
    )
    assert b_conf is None and any("conflicting reviewer decisions" in e for e in e_conf)

    # Same conflict IS valid when escalated as uncertain + disagreement_needs_adjudication
    b_esc, e_esc = validate_benchmark_record(
        _valid_benchmark(
            label="uncertain",
            label_confidence="low",
            review_status="disagreement_needs_adjudication",
            label_evidence=UNKNOWN_VALUE,
            review_entries=_review_entries("fraudulent", "genuine"),
        )
    )
    assert b_esc is not None and e_esc == []

    # Direct FirstPartyFeedbackRecord without 2 distinct reviewers fails Gate 6
    valid_fb, _ = validate_feedback_record(_valid_feedback())
    assert valid_fb is not None
    tampered = replace(valid_fb, review_entries=valid_fb.review_entries[:1])
    admitted, reasons = check_benchmark_admission(
        tampered,
        provenance_documented=True,
        dedup_overlap_passed=True,
        license_retention_satisfied=True,
    )
    assert admitted is False
    assert any("2 distinct completed reviewer_id_hash" in r for r in reasons)


# ---------------------------------------------------------------------------
# Phase 6I-6 Remediation tests: F-06 (short-message duplicate detection)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("name", "text_a", "text_b", "expected_gate"),
    [
        (
            "spelling_edit",
            "Pay 50 USD registration fee on WhatsApp before your remote interview starts.",
            "Pay 50 USD registraton fee on WhatApp before your remot interview starts.",
            "spelling_edit",
        ),
        (
            "word_reorder",
            "Remote data entry task pays weekly send deposit before onboarding starts.",
            "Send deposit before onboarding starts remote data entry task pays weekly.",
            "word_reorder",
        ),
        (
            "small_wording_swap",
            "Remote data entry assistant needed urgently contact our manager via Telegram today.",
            "Remote data entry assistant needed immediately contact our manager via Telegram today.",
            "small_wording_swap",
        ),
    ],
)
def test_f06_short_message_true_duplicates_caught(
    name: str, text_a: str, text_b: str, expected_gate: str
) -> None:
    qc = run_independent_benchmark_qc(
        [
            _valid_benchmark(
                case_id=f"{name}-A",
                duplicate_group_id=f"g_{name}_a",
                split="train",
                label="fraudulent",
                job_text=text_a,
            ),
            _valid_benchmark(
                case_id=f"{name}-B",
                duplicate_group_id=f"g_{name}_b",
                split="test",
                label="genuine",
                job_text=text_b,
            ),
        ]
    )
    assert qc["qc_passed"] is False
    assert len(qc["short_text_near_duplicates"]) == 1
    assert qc["short_text_near_duplicates"][0]["matched_gate"] == expected_gate
    assert len(qc["conflicting_label_groups"]) == 1
    assert len(qc["split_leakage_groups"]) == 1


@pytest.mark.parametrize(
    ("name", "text_a", "text_b"),
    [
        (
            "negation_flip",
            "We never charge a registration fee before scheduling your job interview.",
            "We always charge a registration fee before scheduling your job interview.",
        ),
        (
            "no_vs_a_flip",
            "There is no registration fee required before starting this remote role.",
            "There is a registration fee required before starting this remote role.",
        ),
        (
            "amount_flip",
            "Pay a 50 USD refundable deposit before starting your remote task.",
            "Pay a 500 USD refundable deposit before starting your remote task.",
        ),
        (
            "refundable_vs_nonrefundable",
            "The 50 USD onboarding fee is refundable after your first shift.",
            "The 50 USD onboarding fee is nonrefundable after your first shift.",
        ),
        (
            "fake_vs_real",
            "This offer letter is fake according to the official HR team.",
            "This offer letter is real according to the official HR team.",
        ),
        (
            "diff_meaning_similar_vocab",
            "You will receive a 500 USD equipment stipend via company payroll.",
            "You must send a 500 USD equipment deposit via wire transfer.",
        ),
        (
            "legit_vs_scam_resemble",
            "Remote support role 25 USD per hour apply on our careers page no fees.",
            "Remote support task 25 USD per hour message Telegram now pay starter fee.",
        ),
        (
            "similar_vocab_diff_job",
            "Remote marketing assistant flexible hours weekly pay apply online today.",
            "Remote warehouse associate flexible hours weekly pay apply online today.",
        ),
    ],
)
def test_f06_short_message_non_duplicates_do_not_trigger(
    name: str, text_a: str, text_b: str
) -> None:
    qc = run_independent_benchmark_qc(
        [
            _valid_benchmark(
                case_id=f"{name}-A",
                duplicate_group_id=f"g_{name}_a",
                label="genuine",
                job_text=text_a,
            ),
            _valid_benchmark(
                case_id=f"{name}-B",
                duplicate_group_id=f"g_{name}_b",
                label="fraudulent",
                job_text=text_b,
            ),
        ]
    )
    assert qc["qc_passed"] is True, f"{name} falsely flagged: {qc['errors']}"
    assert qc["short_text_near_duplicates"] == []
    assert qc["conflicting_label_groups"] == []


def test_f06_short_text_config_is_configurable() -> None:
    text_a = "Pay 50 USD registration fee on WhatsApp before your remote interview starts."
    text_b = "Pay 50 USD registraton fee on WhatApp before your remot interview starts."
    qc_disabled = run_independent_benchmark_qc(
        [
            _valid_benchmark(case_id="CFG-1", duplicate_group_id="g1", job_text=text_a),
            _valid_benchmark(case_id="CFG-2", duplicate_group_id="g2", job_text=text_b),
        ],
        short_text_config=ShortTextDupConfig(enabled=False),
    )
    assert qc_disabled["qc_passed"] is True
    assert qc_disabled["short_text_dup_config"]["enabled"] is False


# ---------------------------------------------------------------------------
# Phase 6I-6 Remediation tests: F-07 (privacy-review safeguards)
# ---------------------------------------------------------------------------

def test_f07_privacy_checklist_advisory_disclaimer_and_sensitive_doc_rejection() -> None:
    qc = run_independent_benchmark_qc([_valid_benchmark()])
    assert qc["qc_passed"] is True
    assert qc["pii_scan_advisory_only"] is True
    assert "does NOT guarantee complete PII removal" in qc["pii_scan_limitations"]
    assert set(qc["human_privacy_review_checklist"]) == set(HUMAN_PRIVACY_REVIEW_CHECKLIST)
    checklist_joined = " ".join(HUMAN_PRIVACY_REVIEW_CHECKLIST)
    for required_topic in ("names", "addresses", "social_handles", "indirect_identifiers"):
        assert required_topic in checklist_joined

    # Automated scan flag cannot substitute for human privacy review in either schema
    b_auto, e_auto = validate_benchmark_record(_valid_benchmark(automated_pii_scan_passed=True))
    assert b_auto is None and any("cannot substitute" in e for e in e_auto)

    fb_auto, fbe_auto = validate_feedback_record(_valid_feedback(automated_pii_scan_passed=True))
    assert fb_auto is None and any("cannot substitute" in e for e in fbe_auto)

    # Sensitive evidence documents rejected by both schemas
    for doc_key in (
        "evidence_document",
        "evidence_file",
        "screenshot",
        "attachment",
        "passport",
        "bank_statement",
        "payment_receipt",
        "tax_form",
    ):
        assert validate_benchmark_record(_valid_benchmark(**{doc_key: "synthetic.pdf"}))[0] is None
        assert validate_feedback_record(_valid_feedback(**{doc_key: "synthetic.pdf"}))[0] is None

    # Failed privacy review blocks both schemas & admission
    assert validate_benchmark_record(_valid_benchmark(pii_review_status="failed_contains_pii"))[0] is None
    fb_rej, _ = validate_feedback_record(
        _valid_feedback(
            privacy_review_status="rejected_sensitive_content",
            verification_label="inconclusive",
            evidence_status="insufficient",
            evidence_category="none",
            reviewer_status="single_review_pending",
            review_entries=_review_entries("inconclusive", hash_a=_REV_C, completed_b=False),
        )
    )
    assert fb_rej is not None
    adm, reasons = check_benchmark_admission(
        fb_rej,
        provenance_documented=True,
        dedup_overlap_passed=True,
        license_retention_satisfied=True,
    )
    assert adm is False
    assert any("Privacy review incomplete" in r for r in reasons)
