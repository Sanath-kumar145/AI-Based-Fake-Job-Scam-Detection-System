# JobShield AI — Privacy-Safe First-Party Feedback Policy (Design Only)

> **Status:** Design document only (Phase 6I-4). Feedback collection is **NOT** enabled in production, and no real user feedback or reports have been accessed.

---

## 1. Ten-Stage Feedback Workflow

1. **Voluntary initiation:** User explicitly chooses to share feedback (never forced or pre-checked).
2. **Clear disclosure:** UI displays collection purpose, exact minimal fields, evaluation vs. training separation, retention period, and withdrawal instructions.
3. **Explicit opt-in consent:** Standalone checkbox/action stored with `consent_version` and ISO-8601 timestamp (`separate_from_app_terms=true`). Acceptance of general Terms of Use **never** counts as feedback consent.
4. **Minimal submission:** Only minimal posting text and an optional opaque analysis reference token are accepted — **no** names, emails, phones, addresses, passwords, tokens, bank/card info, or identity documents.
5. **Automated PII scan & redaction gate:** Regex screening (`email`, `phone`, `crypto_wallet`) flags unredacted patterns for redaction or rejection into manual review. *(Note: automated scanning reduces risk but is **NOT** a guarantee of complete privacy assurance — human privacy review is mandatory.)*
6. **Quarantined review queue:** All submissions enter a restricted queue isolated from production training datasets and benchmarks (`privacy_review_status="pending_privacy_review"`, `verification_label="inconclusive"`).
7. **Authorized reviewer assessment:** Trained reviewers evaluate corroborating evidence independently without access to unnecessary reporter identities.
8. **Three-way classification:** Case receives exactly one of:
   - `verified_fraudulent`
   - `verified_genuine`
   - `inconclusive` (default when evidence is missing, conflicting, or ambiguous)
9. **Benchmark admission gate:** Only cases passing consent, provenance, privacy review, corroborated evidence, dual independent review, dedup/overlap checks, and retention clearance may enter a future independent benchmark.
10. **Separate training approval:** Model training is **never** automatically triggered by feedback or benchmark admission; it requires a separate `training_use_permitted=true` consent check plus formal milestone approval.

---

## 2. Explicit Consent Fields

Every consent record captures:
- `explicit_opt_in` (`bool`, must be `true`)
- `separate_from_app_terms` (`bool`, must be `true`)
- `consent_version` (immutable policy version ID)
- `consented_at` (UTC ISO-8601 timestamp)
- `purpose` (plain-language collection purpose)
- `collected_fields` (exact allow-listed fields; forbidden PII rejected)
- `evaluation_use_permitted` (`bool`)
- `training_use_permitted` (`bool`, separate from evaluation!)
- `retention_policy_id` (explicit retention schedule)
- `withdrawal_process_ref` (self-service or documented deletion path)
- `retain_anonymized_stats_after_withdrawal` (`bool`, clearly disclosed)

---

## 3. Privacy & Security Safeguards

- **Data minimization:** Max `10,000` chars `minimal_text`, zero reporter identity fields, forbidden-key rejection list covering credentials, IDs, and financial fields.
- **PII detection & human review:** Automated regex screening catches common emails, phone numbers, and crypto wallets — **human review remains mandatory** because regexes miss personal names, street addresses, social handles (`@user`, `t.me/...`, `wa.me/...`), regional IDs, and indirect identifiers (unique job IDs, rare role+city+date combinations, internal ticket/employee IDs). Automated scanning can **never** replace explicit human privacy sign-off.
- **Human privacy-review checklist (Phase 6I-6):**
  1. Personal names redacted
  2. Street addresses and postal codes redacted
  3. Email addresses redacted
  4. Phone numbers redacted
  5. Crypto wallet addresses redacted
  6. Social handles and messaging links (`@user`, `t.me/...`, `wa.me/...`) redacted
  7. Indirect identifiers reviewed and generalized
  8. No sensitive evidence documents attached (`evidence_document`, `evidence_file`, `screenshot`, `passport`, `bank_statement`, `payment_receipt`, etc. rejected by schema)
- **Access control:** Role-restricted reviewer queue (least privilege); no public export or cross-user visibility.
- **Encryption:** TLS in transit; encryption at rest for any future quarantined storage and backups.
- **Retention & deletion:** Fixed retention TTL for quarantined/withdrawn records; withdrawal flips `retention_status="withdrawal_requested"` (blocking benchmark admission immediately) followed by deletion/purging of raw text while honoring the user's `retain_anonymized_stats_after_withdrawal` preference.
- **Audit logging:** Log only opaque `feedback_id`, timestamps, reviewer ID hash, and status transitions — **never** log raw `minimal_text` or PII.
- **Secure evidence handling:** Reviewers record structured category notes only; **never ask users to upload passports, driver's licenses, SSNs, bank statements, or payment cards.**
- **Abuse protection:** Rate limiting, payload-size limits, duplicate suppression, and anti-brigading checks prevent malicious poisoning of the review queue.

---

## 4. Evidence & Reviewer Standards

- **Acceptable evidence categories:**
  1. `verified_company_communication` (official domain email/letter header verification recorded by reviewer)
  2. `official_company_confirmation` (employer publicly confirms/disavows the posting)
  3. `independently_verified_recruitment_info` (official ATS/career page cross-check)
  4. `documented_payment_demand_or_impersonation` (corroborated fee/impersonation evidence without storing sensitive victim documents)
- **Reviewer independence:** Dual reviewers assess `verified_fraudulent` / `verified_genuine` cases independently (`reviewer_status="dual_review_complete"`). Verified records must include at least two distinct completed `review_entries` containing SHA-256 `reviewer_id_hash` digests, `decision`, `completed=true`, and ISO-8601 `reviewed_at` timestamps — raw reviewer names, emails, or user IDs are rejected. One reviewer cannot approve the same case twice. Reviewers must not rely solely on JobShield AI model scores or single keywords.
- **Disagreements & `inconclusive`:** Any conflict sets `reviewer_status="disagreement_needs_adjudication"` and `verification_label="inconclusive"` until resolved by lead review.
- **Re-review & correction:** Any newly surfaced evidence triggers `reviewer_status="re_review_requested"`, logs an audit event, and immediately freezes benchmark eligibility until re-verified.

---

## 5. Benchmark Admission Rules

`check_benchmark_admission()` enforces **all 10 gates**:
1. Explicit standalone opt-in consent.
2. `evaluation_use_permitted == True`.
3. `retention_status == "active"`.
4. `privacy_review_status ∈ {"redacted_verified", "no_pii_verified"}`.
5. `evidence_status == "corroborated"`.
6. `reviewer_status == "dual_review_complete"`.
7. `verification_label ∈ {"verified_fraudulent", "verified_genuine"}` (`inconclusive` blocked).
8. Provenance documented.
9. Exact/near-duplicate overlap check passed (via Phase 6I-2 `independent_benchmark_qc.py`).
10. License/retention requirements satisfied.
