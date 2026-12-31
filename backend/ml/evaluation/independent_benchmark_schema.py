r"""Versioned schema and validation rules for JobShield AI's independent benchmark.

Design-only infrastructure (Phase 6I-2). Contains NO real-world benchmark records.
Enforces explicit `UNKNOWN` values rather than guessing missing provenance,
strict separation of synthetic vs. independently sourced examples, rejection of
EMSCAD-derived records as independent data, and evidence-backed labeling rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

SCHEMA_VERSION = "1.0.0"
UNKNOWN_VALUE = "UNKNOWN"

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2}))?$")

# Shared forbidden keys rejected across benchmark records, review entries, and
# first-party feedback (PII, credentials, raw reviewer identity, sensitive docs).
FORBIDDEN_SENSITIVE_FIELDS = frozenset(
    {
        "name",
        "full_name",
        "first_name",
        "last_name",
        "reported_by",
        "reviewer_name",
        "reviewer_email",
        "reviewer_phone",
        "reviewer_user_id",
        "user_id",
        "email",
        "reporter_email",
        "contact_email",
        "phone",
        "phone_number",
        "address",
        "street_address",
        "password",
        "password_hash",
        "token",
        "jwt",
        "firebase_uid",
        "id_document",
        "passport",
        "national_id",
        "drivers_license",
        "government_id",
        "ssn",
        "aadhaar",
        "pan_number",
        "bank_account",
        "bank_statement",
        "payment_receipt",
        "tax_form",
        "credit_card",
        "evidence_document",
        "evidence_file",
        "evidence_attachment",
        "attachment",
        "screenshot",
        "ip_address",
    }
)

# Explicit human privacy-review checklist (automated regex scan is advisory only).
HUMAN_PRIVACY_REVIEW_CHECKLIST = (
    "personal_names_redacted",
    "street_addresses_and_postal_codes_redacted",
    "email_addresses_redacted",
    "phone_numbers_redacted",
    "crypto_wallet_addresses_redacted",
    "social_handles_and_chat_links_redacted",
    "indirect_identifiers_reviewed",
    "no_sensitive_evidence_documents_attached",
)

ALLOWED_LABELS = ("fraudulent", "genuine", "uncertain")
SCORABLE_BINARY_LABELS = frozenset({"fraudulent", "genuine"})

ALLOWED_SOURCE_TYPES = (
    "independent_public_posting",
    "verified_first_party_opt_in",
    "academic_licensed_dataset",
    "official_advisory_reference",
    "synthetic",
)
ALLOWED_LABEL_CONFIDENCE = ("high", "medium", "low", UNKNOWN_VALUE)
ALLOWED_REVIEW_STATUS = (
    "verified_dual_review",
    "single_review_pending",
    "disagreement_needs_adjudication",
    "unreviewed",
)
ALLOWED_LICENSE_STATUS = (
    "cleared",
    "research_only_approved",
    "restricted_not_permitted",
    UNKNOWN_VALUE,
)
ALLOWED_PII_REVIEW_STATUS = (
    "redacted_verified",
    "no_pii_verified",
    "pending_review",
    "failed_contains_pii",
    UNKNOWN_VALUE,
)
ALLOWED_PROVENANCE_STATUS = (
    "verified_independent",
    "synthetic_diagnostic",
    "emscad_derived",
    "unverified",
    UNKNOWN_VALUE,
)
ALLOWED_SPLITS = ("benchmark_holdout", "train", "validation", "test", "unassigned")

RECOMMENDED_CATEGORIES = (
    "remote_work_and_task_scams",
    "company_impersonation",
    "upfront_payment_requests",
    "fake_interviews_and_offer_letters",
    "messaging_app_recruitment",
    "personal_information_collection",
    "salary_and_job_claim_deception",
    "genuine_suspicious_looking_language",
)

REQUIRED_FIELDS = (
    "case_id",
    "source_name",
    "source_url",
    "source_type",
    "collection_date",
    "publication_date",
    "category",
    "job_text",
    "label",
    "label_evidence",
    "label_confidence",
    "review_status",
    "reviewer_notes",
    "license_status",
    "pii_review_status",
    "provenance_status",
    "duplicate_group_id",
    "split",
)

_WEAK_EVIDENCE_MARKERS = (
    "model prediction only",
    "ml score only",
    "suspicious wording only",
    "keyword only",
    "heuristic only",
)


@dataclass(frozen=True)
class ReviewerEntry:
    """Anonymized single-reviewer attestation (SHA-256 hash only, zero raw PII)."""

    reviewer_id_hash: str
    decision: str
    completed: bool
    reviewed_at: str


@dataclass(frozen=True)
class IndependentBenchmarkRecord:
    """Validated record structure for an independent modern benchmark."""

    schema_version: str
    case_id: str
    source_name: str
    source_url: str
    source_type: str
    collection_date: str
    publication_date: str
    category: str
    job_text: str
    label: str
    label_evidence: str
    label_confidence: str
    review_status: str
    reviewer_notes: str
    license_status: str
    pii_review_status: str
    provenance_status: str
    duplicate_group_id: str
    split: str
    review_entries: tuple[ReviewerEntry, ...] = ()


def validate_reviewer_entries(
    raw_entries: Any,
    *,
    allowed_decisions: tuple[str, ...],
    expected_label: str | None,
    require_dual_independent: bool,
    reject_conflicts_for_label: bool = False,
    context_label: str = "record",
) -> tuple[tuple[ReviewerEntry, ...], list[str]]:
    """Validate structural dual-reviewer independence using SHA-256 ID hashes only.

    Guarantees:
      - No raw reviewer names, emails, phones, user IDs, or sensitive fields.
      - Valid 64-char hex SHA-256 `reviewer_id_hash` values.
      - No duplicate reviewer entries (one reviewer cannot approve twice).
      - Distinct completed reviewers required when `require_dual_independent=True`.
      - Conflicting completed decisions rejected for verified binary labels.
    """
    errors: list[str] = []
    if raw_entries is None:
        if require_dual_independent:
            return (), [
                f"{context_label}: two distinct completed reviewer_id_hash entries are required for verified labels."
            ]
        return (), []

    if not isinstance(raw_entries, (list, tuple)):
        return (), [f"{context_label}: review_entries must be a list of reviewer attestation objects."]

    parsed: list[ReviewerEntry] = []
    seen_hashes: set[str] = set()

    for idx, entry in enumerate(raw_entries):
        if not isinstance(entry, dict):
            errors.append(f"{context_label}: review_entries[{idx}] must be a dict.")
            continue

        forbidden = sorted(set(entry.keys()) & FORBIDDEN_SENSITIVE_FIELDS)
        if forbidden:
            errors.append(
                f"{context_label}: review_entries[{idx}] contains forbidden raw identity/PII fields: {forbidden}."
            )
            continue

        r_hash = entry.get("reviewer_id_hash")
        if not isinstance(r_hash, str) or not SHA256_HEX_RE.match(r_hash.strip()):
            errors.append(
                f"{context_label}: review_entries[{idx}].reviewer_id_hash must be a valid 64-char hex SHA-256 digest."
            )
            continue
        r_hash_norm = r_hash.strip().lower()
        if r_hash_norm in seen_hashes:
            errors.append(
                f"{context_label}: duplicate reviewer entry for reviewer_id_hash '{r_hash_norm[:12]}...'; "
                "a single reviewer cannot review or approve the same case twice."
            )
            continue
        seen_hashes.add(r_hash_norm)

        decision = entry.get("decision")
        if not isinstance(decision, str) or decision.strip() not in allowed_decisions:
            errors.append(
                f"{context_label}: review_entries[{idx}].decision must be one of {allowed_decisions}."
            )
            continue

        completed = entry.get("completed")
        if not isinstance(completed, bool):
            errors.append(
                f"{context_label}: review_entries[{idx}].completed must be a strict boolean."
            )
            continue

        reviewed_at = entry.get("reviewed_at")
        if not isinstance(reviewed_at, str) or not ISO_DATE_RE.match(reviewed_at.strip()):
            errors.append(
                f"{context_label}: review_entries[{idx}].reviewed_at must be an ISO-8601 date/timestamp."
            )
            continue

        parsed.append(
            ReviewerEntry(
                reviewer_id_hash=r_hash_norm,
                decision=decision.strip(),
                completed=completed,
                reviewed_at=reviewed_at.strip(),
            )
        )

    completed_entries = [e for e in parsed if e.completed]
    completed_decisions = {e.decision for e in completed_entries}

    if require_dual_independent:
        if len(completed_entries) < 2:
            errors.append(
                f"{context_label}: requires at least 2 distinct completed reviewer entries "
                f"(got {len(completed_entries)})."
            )
        if len(completed_decisions) > 1:
            errors.append(
                f"{context_label}: conflicting reviewer decisions {sorted(completed_decisions)} "
                "cannot produce a verified label; escalate or mark uncertain/inconclusive."
            )
        elif expected_label is not None and completed_decisions and completed_decisions != {expected_label}:
            errors.append(
                f"{context_label}: completed reviewer decisions {sorted(completed_decisions)} "
                f"do not match declared label '{expected_label}'."
            )
    elif reject_conflicts_for_label and len(completed_decisions) > 1:
        errors.append(
            f"{context_label}: conflicting reviewer decisions {sorted(completed_decisions)} "
            "require uncertain/inconclusive status or manual escalation."
        )

    if errors:
        return (), errors
    return tuple(parsed), []


def _is_non_empty_known(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value.strip().upper() != UNKNOWN_VALUE
    )


def validate_benchmark_record(
    raw: dict[str, Any],
    *,
    allow_synthetic: bool = False,
) -> tuple[IndependentBenchmarkRecord | None, list[str]]:
    """Validate one benchmark record against schema & label-verification rules.

    Returns `(record_or_none, list_of_errors)`. Never mutates input or invents
    missing evidence/metadata.
    """
    errors: list[str] = []
    if not isinstance(raw, dict):
        return None, ["Record must be a JSON object/dict."]

    # Hard rejection of raw PII, raw reviewer identity fields, and sensitive evidence docs.
    forbidden_present = sorted(set(raw.keys()) & FORBIDDEN_SENSITIVE_FIELDS)
    if forbidden_present:
        return None, [
            f"Forbidden PII, raw reviewer identity, or sensitive evidence fields rejected: {forbidden_present}."
        ]
    if "automated_pii_scan_passed" in raw:
        return None, [
            "automated_pii_scan_passed cannot substitute for explicit human pii_review_status."
        ]

    for field in REQUIRED_FIELDS:
        if field not in raw:
            errors.append(f"Missing required field '{field}'.")
        elif not isinstance(raw[field], str) or not raw[field].strip():
            errors.append(
                f"Field '{field}' must be a non-empty string (use '{UNKNOWN_VALUE}' if unknown)."
            )

    if errors:
        return None, errors

    cid = raw["case_id"].strip()
    label = raw["label"].strip()
    source_type = raw["source_type"].strip()
    confidence = raw["label_confidence"].strip()
    review_status = raw["review_status"].strip()
    license_status = raw["license_status"].strip()
    pii_status = raw["pii_review_status"].strip()
    provenance = raw["provenance_status"].strip()
    split = raw["split"].strip()
    category = raw["category"].strip()
    evidence = raw["label_evidence"].strip()

    if label not in ALLOWED_LABELS:
        errors.append(f"{cid}: invalid label '{label}' (allowed: {ALLOWED_LABELS}).")
    if source_type not in ALLOWED_SOURCE_TYPES:
        errors.append(
            f"{cid}: invalid source_type '{source_type}' (allowed: {ALLOWED_SOURCE_TYPES})."
        )
    if confidence not in ALLOWED_LABEL_CONFIDENCE:
        errors.append(f"{cid}: invalid label_confidence '{confidence}'.")
    if review_status not in ALLOWED_REVIEW_STATUS:
        errors.append(f"{cid}: invalid review_status '{review_status}'.")
    if license_status not in ALLOWED_LICENSE_STATUS:
        errors.append(f"{cid}: invalid license_status '{license_status}'.")
    if pii_status not in ALLOWED_PII_REVIEW_STATUS:
        errors.append(f"{cid}: invalid pii_review_status '{pii_status}'.")
    if provenance not in ALLOWED_PROVENANCE_STATUS:
        errors.append(f"{cid}: invalid provenance_status '{provenance}'.")
    if split not in ALLOWED_SPLITS:
        errors.append(f"{cid}: invalid split '{split}'.")

    # Reject EMSCAD-derived records inside an independent benchmark pool.
    if provenance == "emscad_derived":
        errors.append(
            f"{cid}: provenance_status='emscad_derived' cannot be admitted as independent data."
        )

    # Keep synthetic records strictly separate from independently sourced records.
    if (source_type == "synthetic" or provenance == "synthetic_diagnostic") and not allow_synthetic:
        errors.append(
            f"{cid}: synthetic record rejected from independent benchmark pool (keep separate)."
        )

    # Label-verification rules
    ev_lower = evidence.lower()
    if label in SCORABLE_BINARY_LABELS:
        if not _is_non_empty_known(evidence):
            errors.append(
                f"{cid}: label '{label}' requires explicit non-UNKNOWN label_evidence."
            )
        elif any(marker in ev_lower for marker in _WEAK_EVIDENCE_MARKERS):
            errors.append(
                f"{cid}: label '{label}' cannot rely solely on model predictions, keywords, or wording."
            )

        if confidence == "high":
            if review_status != "verified_dual_review":
                errors.append(
                    f"{cid}: high-confidence '{label}' label requires review_status='verified_dual_review'."
                )
            if not allow_synthetic and provenance != "verified_independent":
                errors.append(
                    f"{cid}: high-confidence independent label requires provenance_status='verified_independent'."
                )
        # All scorable binary records (high/medium/low) require cleared license & passed PII review.
        if license_status not in {"cleared", "research_only_approved"}:
            errors.append(
                f"{cid}: scorable '{label}' label requires verified license_status (got '{license_status}')."
            )
        if pii_status not in {"redacted_verified", "no_pii_verified"}:
            errors.append(
                f"{cid}: scorable '{label}' label requires passed pii_review_status (got '{pii_status}')."
            )
    elif label == "uncertain":
        if confidence == "high":
            errors.append(f"{cid}: 'uncertain' label cannot have label_confidence='high'.")

    # Blocking compliance checks for any record claiming non-synthetic clearance
    if license_status == "restricted_not_permitted":
        errors.append(f"{cid}: license_status='restricted_not_permitted' is blocked.")
    if pii_status == "failed_contains_pii":
        errors.append(f"{cid}: pii_review_status='failed_contains_pii' is blocked.")

    # Structural dual-reviewer independence validation (F-04)
    require_dual = (review_status == "verified_dual_review") or (
        label in SCORABLE_BINARY_LABELS and confidence == "high"
    )
    validated_entries, rev_errors = validate_reviewer_entries(
        raw.get("review_entries"),
        allowed_decisions=ALLOWED_LABELS,
        expected_label=label if label in SCORABLE_BINARY_LABELS else None,
        require_dual_independent=require_dual,
        reject_conflicts_for_label=label in SCORABLE_BINARY_LABELS,
        context_label=cid,
    )
    errors.extend(rev_errors)

    if errors:
        return None, errors

    return (
        IndependentBenchmarkRecord(
            schema_version=SCHEMA_VERSION,
            case_id=cid,
            source_name=raw["source_name"].strip(),
            source_url=raw["source_url"].strip(),
            source_type=source_type,
            collection_date=raw["collection_date"].strip(),
            publication_date=raw["publication_date"].strip(),
            category=category,
            job_text=raw["job_text"].strip(),
            label=label,
            label_evidence=evidence,
            label_confidence=confidence,
            review_status=review_status,
            reviewer_notes=raw["reviewer_notes"].strip(),
            license_status=license_status,
            pii_review_status=pii_status,
            provenance_status=provenance,
            duplicate_group_id=raw["duplicate_group_id"].strip(),
            split=split,
            review_entries=validated_entries,
        ),
        [],
    )
