r"""Standalone privacy-safe first-party feedback schema & validator (Phase 6I-4).

ISOLATED PROTOTYPE ONLY:
  - Not connected to Flask routes, MongoDB, Firebase, frontend, or ml_service.
  - Zero real user feedback is collected or stored.
  - Reuses `scan_pii_patterns` from `ml.evaluation.independent_benchmark_qc`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ml.evaluation.independent_benchmark_qc import scan_pii_patterns
from ml.evaluation.independent_benchmark_schema import (
    FORBIDDEN_SENSITIVE_FIELDS,
    ISO_DATE_RE,
    ReviewerEntry,
    validate_reviewer_entries,
)

SCHEMA_VERSION = "1.0.0"

ALLOWED_VERIFICATION_LABELS = (
    "verified_fraudulent",
    "verified_genuine",
    "inconclusive",
)
ALLOWED_PRIVACY_STATUS = (
    "pending_privacy_review",
    "redacted_verified",
    "no_pii_verified",
    "rejected_sensitive_content",
)
ALLOWED_EVIDENCE_STATUS = (
    "none_supplied",
    "pending_verification",
    "corroborated",
    "insufficient",
)
ALLOWED_EVIDENCE_CATEGORIES = (
    "none",
    "verified_company_communication",
    "official_company_confirmation",
    "independently_verified_recruitment_info",
    "documented_payment_demand_or_impersonation",
)
ALLOWED_REVIEWER_STATUS = (
    "unassigned",
    "single_review_pending",
    "disagreement_needs_adjudication",
    "dual_review_complete",
    "re_review_requested",
)
ALLOWED_RETENTION_STATUS = (
    "active",
    "withdrawal_requested",
    "deleted",
    "anonymized_stats_only",
)

# Forbidden PII, credential, raw reviewer identity, and sensitive evidence keys
# (reused from independent_benchmark_schema to avoid duplication).
FORBIDDEN_PII_FIELDS = FORBIDDEN_SENSITIVE_FIELDS

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)
_OPAQUE_REF_RE = re.compile(r"^[a-zA-Z0-9_\-]{8,64}$")
_ISO_DATE_RE = ISO_DATE_RE


@dataclass(frozen=True)
class ConsentRecord:
    """Explicit opt-in consent record — strictly separate from app Terms of Use."""

    explicit_opt_in: bool
    separate_from_app_terms: bool
    consent_version: str
    consented_at: str
    purpose: str
    collected_fields: tuple[str, ...]
    evaluation_use_permitted: bool
    training_use_permitted: bool
    retention_policy_id: str
    withdrawal_process_ref: str
    retain_anonymized_stats_after_withdrawal: bool


@dataclass(frozen=True)
class FirstPartyFeedbackRecord:
    """Minimal, PII-free representation of a quarantined feedback submission."""

    schema_version: str
    feedback_id: str
    consent: ConsentRecord
    minimal_text: str
    opaque_analysis_ref: str | None
    privacy_review_status: str
    evidence_status: str
    evidence_category: str
    reviewer_status: str
    verification_label: str
    retention_status: str
    quarantine_reason: str | None
    review_entries: tuple[ReviewerEntry, ...] = ()


def validate_feedback_record(
    raw: dict[str, Any],
) -> tuple[FirstPartyFeedbackRecord | None, list[str]]:
    """Validate a hypothetical feedback record without modifying or storing it."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        return None, ["Feedback record must be a dict/JSON object."]

    # 1. Hard rejection of forbidden PII, credentials, raw reviewer IDs, or sensitive docs
    forbidden_present = sorted(set(raw.keys()) & FORBIDDEN_PII_FIELDS)
    if forbidden_present:
        return None, [
            f"Forbidden PII/credential fields rejected: {forbidden_present}."
        ]
    if "automated_pii_scan_passed" in raw:
        return None, [
            "automated_pii_scan_passed cannot substitute for explicit human privacy_review_status."
        ]

    # 2. Required top-level fields
    required = (
        "feedback_id",
        "consent",
        "minimal_text",
        "privacy_review_status",
        "evidence_status",
        "evidence_category",
        "reviewer_status",
        "verification_label",
        "retention_status",
    )
    for field in required:
        if field not in raw:
            errors.append(f"Missing required field '{field}'.")
    if errors:
        return None, errors

    fid = raw["feedback_id"]
    if not isinstance(fid, str) or not _UUID_RE.match(fid.strip()):
        errors.append("feedback_id must be a random UUID string.")

    opaque_ref = raw.get("opaque_analysis_ref")
    if opaque_ref is not None:
        if not isinstance(opaque_ref, str) or not _OPAQUE_REF_RE.match(opaque_ref.strip()):
            errors.append(
                "opaque_analysis_ref must be an opaque 8-64 char token (no emails, URLs, or secrets)."
            )

    text = raw["minimal_text"]
    if not isinstance(text, str) or not text.strip():
        errors.append("minimal_text must be a non-empty string.")
    elif len(text) > 10_000:
        errors.append("minimal_text exceeds 10,000-character minimization limit.")

    # 3. Validate explicit consent object
    c_raw = raw["consent"]
    consent: ConsentRecord | None = None
    if not isinstance(c_raw, dict):
        errors.append("consent must be a dict/JSON object.")
    else:
        c_forbidden = sorted(set(c_raw.keys()) & FORBIDDEN_PII_FIELDS)
        if c_forbidden:
            errors.append(f"Forbidden PII fields inside consent rejected: {c_forbidden}.")
        if c_raw.get("explicit_opt_in") is not True:
            errors.append("consent.explicit_opt_in must be True.")
        if c_raw.get("separate_from_app_terms") is not True:
            errors.append(
                "consent.separate_from_app_terms must be True (app terms are not feedback consent)."
            )
        consented_at = c_raw.get("consented_at")
        if not isinstance(consented_at, str) or not _ISO_DATE_RE.match(consented_at.strip()):
            errors.append("consent.consented_at must be an ISO-8601 date/timestamp.")
        for str_key in ("consent_version", "purpose", "retention_policy_id", "withdrawal_process_ref"):
            val = c_raw.get(str_key)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"consent.{str_key} must be a non-empty string.")
        fields_val = c_raw.get("collected_fields")
        if not isinstance(fields_val, list) or not fields_val or not all(
            isinstance(x, str) and x.strip() for x in fields_val
        ):
            errors.append("consent.collected_fields must be a non-empty list of strings.")
        elif set(fields_val) & FORBIDDEN_PII_FIELDS:
            errors.append(
                f"consent.collected_fields cannot include forbidden PII fields: "
                f"{sorted(set(fields_val) & FORBIDDEN_PII_FIELDS)}."
            )
        for bool_key in (
            "evaluation_use_permitted",
            "training_use_permitted",
            "retain_anonymized_stats_after_withdrawal",
        ):
            if not isinstance(c_raw.get(bool_key), bool):
                errors.append(f"consent.{bool_key} must be a strict boolean.")

        if not errors:
            consent = ConsentRecord(
                explicit_opt_in=True,
                separate_from_app_terms=True,
                consent_version=c_raw["consent_version"].strip(),
                consented_at=consented_at.strip(),
                purpose=c_raw["purpose"].strip(),
                collected_fields=tuple(x.strip() for x in fields_val),
                evaluation_use_permitted=c_raw["evaluation_use_permitted"],
                training_use_permitted=c_raw["training_use_permitted"],
                retention_policy_id=c_raw["retention_policy_id"].strip(),
                withdrawal_process_ref=c_raw["withdrawal_process_ref"].strip(),
                retain_anonymized_stats_after_withdrawal=c_raw[
                    "retain_anonymized_stats_after_withdrawal"
                ],
            )

    # 4. Validate controlled status enums
    priv_status = raw["privacy_review_status"]
    ev_status = raw["evidence_status"]
    ev_cat = raw["evidence_category"]
    rev_status = raw["reviewer_status"]
    label = raw["verification_label"]
    ret_status = raw["retention_status"]

    if priv_status not in ALLOWED_PRIVACY_STATUS:
        errors.append(f"Invalid privacy_review_status: {priv_status!r}.")
    if ev_status not in ALLOWED_EVIDENCE_STATUS:
        errors.append(f"Invalid evidence_status: {ev_status!r}.")
    if ev_cat not in ALLOWED_EVIDENCE_CATEGORIES:
        errors.append(f"Invalid evidence_category: {ev_cat!r}.")
    if rev_status not in ALLOWED_REVIEWER_STATUS:
        errors.append(f"Invalid reviewer_status: {rev_status!r}.")
    if label not in ALLOWED_VERIFICATION_LABELS:
        errors.append(f"Invalid verification_label: {label!r}.")
    if ret_status not in ALLOWED_RETENTION_STATUS:
        errors.append(f"Invalid retention_status: {ret_status!r}.")

    # 5. Automated PII pattern cross-check (advisory complement to human review)
    if isinstance(text, str) and text.strip() and priv_status in {"redacted_verified", "no_pii_verified"}:
        pii_hits = scan_pii_patterns(text)
        if pii_hits:
            errors.append(
                f"minimal_text marked '{priv_status}' still contains detected PII patterns: {pii_hits}."
            )

    # Never allow verified fraud/genuine labels without dual review & corroborated evidence
    if label in {"verified_fraudulent", "verified_genuine"}:
        if ev_status != "corroborated":
            errors.append(
                f"verification_label '{label}' requires evidence_status='corroborated'."
            )
        if ev_cat == "none":
            errors.append(
                f"verification_label '{label}' requires a non-'none' evidence_category."
            )
        if rev_status != "dual_review_complete":
            errors.append(
                f"verification_label '{label}' requires reviewer_status='dual_review_complete'."
            )
    if ev_status == "corroborated" and ev_cat == "none":
        errors.append("evidence_status='corroborated' requires a non-'none' evidence_category.")

    # Structural dual-reviewer independence validation (F-04)
    require_dual = (label in {"verified_fraudulent", "verified_genuine"}) or (
        rev_status == "dual_review_complete"
    )
    validated_entries, rev_errors = validate_reviewer_entries(
        raw.get("review_entries"),
        allowed_decisions=ALLOWED_VERIFICATION_LABELS,
        expected_label=label if label in {"verified_fraudulent", "verified_genuine"} else None,
        require_dual_independent=require_dual,
        reject_conflicts_for_label=label in {"verified_fraudulent", "verified_genuine"},
        context_label=fid.strip() if isinstance(fid, str) and fid.strip() else "feedback",
    )
    errors.extend(rev_errors)

    if errors or consent is None:
        return None, errors

    return (
        FirstPartyFeedbackRecord(
            schema_version=SCHEMA_VERSION,
            feedback_id=fid.strip(),
            consent=consent,
            minimal_text=text.strip(),
            opaque_analysis_ref=opaque_ref.strip() if isinstance(opaque_ref, str) else None,
            privacy_review_status=priv_status,
            evidence_status=ev_status,
            evidence_category=ev_cat,
            reviewer_status=rev_status,
            verification_label=label,
            retention_status=ret_status,
            quarantine_reason=(
                raw["quarantine_reason"].strip()
                if isinstance(raw.get("quarantine_reason"), str) and raw["quarantine_reason"].strip()
                else None
            ),
            review_entries=validated_entries,
        ),
        [],
    )


def check_benchmark_admission(
    record: FirstPartyFeedbackRecord,
    *,
    provenance_documented: bool,
    dedup_overlap_passed: bool,
    license_retention_satisfied: bool,
) -> tuple[bool, list[str]]:
    """Enforce Phase 6I-4 admission gate for future independent benchmark inclusion.

    Note: `training_use_permitted` is evaluated separately — benchmark admission
    NEVER authorizes model training.
    """
    reasons: list[str] = []
    if not (record.consent.explicit_opt_in and record.consent.separate_from_app_terms):
        reasons.append("Explicit standalone consent is required.")
    if not record.consent.evaluation_use_permitted:
        reasons.append("Consent does not authorize evaluation/benchmark use.")
    if record.retention_status != "active":
        reasons.append(f"Retention status '{record.retention_status}' blocks admission.")
    if record.privacy_review_status not in {"redacted_verified", "no_pii_verified"}:
        reasons.append(f"Privacy review incomplete ('{record.privacy_review_status}').")
    if record.evidence_status != "corroborated":
        reasons.append(f"Evidence is not corroborated ('{record.evidence_status}').")
    completed_reviewers = [e for e in record.review_entries if e.completed]
    unique_hashes = {e.reviewer_id_hash for e in completed_reviewers}
    completed_decisions = {e.decision for e in completed_reviewers}
    if record.reviewer_status != "dual_review_complete":
        reasons.append(f"Reviewer workflow incomplete ('{record.reviewer_status}').")
    elif len(unique_hashes) < 2:
        reasons.append("Dual-review independence requires 2 distinct completed reviewer_id_hash entries.")
    elif len(completed_decisions) > 1 or (
        record.verification_label in {"verified_fraudulent", "verified_genuine"}
        and completed_decisions != {record.verification_label}
    ):
        reasons.append(
            f"Reviewer decisions {sorted(completed_decisions)} conflict or do not match '{record.verification_label}'."
        )
    if record.verification_label not in {"verified_fraudulent", "verified_genuine"}:
        reasons.append(f"Label '{record.verification_label}' cannot enter scored benchmark.")
    if not provenance_documented:
        reasons.append("Provenance documentation is missing.")
    if not dedup_overlap_passed:
        reasons.append("Duplicate / near-duplicate overlap check has not passed.")
    if not license_retention_satisfied:
        reasons.append("License / retention requirements are not satisfied.")
    return (len(reasons) == 0), reasons


_FEEDBACK_TO_BENCHMARK_LABEL: dict[str, str] = {
    "verified_fraudulent": "fraudulent",
    "verified_genuine": "genuine",
}
_FEEDBACK_TO_BENCHMARK_DECISION: dict[str, str] = {
    "verified_fraudulent": "fraudulent",
    "verified_genuine": "genuine",
    "inconclusive": "uncertain",
}


def to_independent_benchmark_payload(
    record: FirstPartyFeedbackRecord,
    *,
    category: str,
    collection_date: str,
    duplicate_group_id: str,
    split: str = "benchmark_holdout",
    provenance_documented: bool,
    dedup_overlap_passed: bool,
    license_retention_satisfied: bool,
) -> dict[str, Any]:
    """Convert an admitted feedback record into a Phase 6I-2 benchmark dict.

    Refuses conversion unless ALL 10 Phase 6I-4 admission gates pass. Zero
    reporter PII is included in the returned dictionary.
    """
    admitted, reasons = check_benchmark_admission(
        record,
        provenance_documented=provenance_documented,
        dedup_overlap_passed=dedup_overlap_passed,
        license_retention_satisfied=license_retention_satisfied,
    )
    if not admitted:
        raise ValueError(
            f"Feedback record '{record.feedback_id}' is not eligible for benchmark admission: {reasons}"
        )

    return {
        "case_id": f"FP-{record.feedback_id[:8]}",
        "source_name": "first_party_verified_opt_in",
        "source_url": "UNKNOWN",
        "source_type": "verified_first_party_opt_in",
        "collection_date": collection_date,
        "publication_date": "UNKNOWN",
        "category": category,
        "job_text": record.minimal_text,
        "label": _FEEDBACK_TO_BENCHMARK_LABEL[record.verification_label],
        "label_evidence": f"Corroborated category: {record.evidence_category}",
        "label_confidence": "high",
        "review_status": "verified_dual_review",
        "reviewer_notes": "Admitted via Phase 6I-4 10-gate check (no PII exported).",
        "license_status": "cleared",
        "pii_review_status": record.privacy_review_status,
        "provenance_status": "verified_independent",
        "duplicate_group_id": duplicate_group_id,
        "split": split,
        "review_entries": [
            {
                "reviewer_id_hash": entry.reviewer_id_hash,
                "decision": _FEEDBACK_TO_BENCHMARK_DECISION[entry.decision],
                "completed": entry.completed,
                "reviewed_at": entry.reviewed_at,
            }
            for entry in record.review_entries
        ],
    }
