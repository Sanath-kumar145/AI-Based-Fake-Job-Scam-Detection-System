# JobShield AI — Phase 6I-4: Privacy-Safe First-Party Feedback Design Report

> **Generated:** `2026-12-30`  
> **Mode:** Design and isolated prototype only. **No real user feedback was collected**, **no existing user reports were accessed**, **no production backend/frontend/DB/Firebase workflow was modified**, and **V1/V2 artifacts remain unchanged.**

---

## 1. Design Location & Architectural Fit

Placed strictly inside the established isolated ML evaluation & test directories:
- Schema validator: [first_party_feedback_schema.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/first_party_feedback_schema.py) (zero Flask/MongoDB/Firebase/frontend imports; reuses `scan_pii_patterns` from `independent_benchmark_qc.py`).
- Policy document: [first_party_feedback_policy.md](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/first_party_feedback_policy.md).
- Unit tests: [test_first_party_feedback_schema.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/tests/test_first_party_feedback_schema.py).
- Reports: `phase6i4_feedback_design_report.md` and `phase6i4_feedback_design_report.json`.

---

## 2. Core Workflow, Consent & Privacy Summary

- **10-stage workflow:** Voluntary initiation → clear disclosure → explicit standalone opt-in consent → minimal submission (no PII/docs) → automated PII scan + redaction → quarantined queue → authorized reviewer assessment → 3-way label (`verified_fraudulent` / `verified_genuine` / `inconclusive`) → benchmark admission gate → separate approval for any future training.
- **Explicit consent separation:** `separate_from_app_terms=True` and `explicit_opt_in=True` enforced; `evaluation_use_permitted` and `training_use_permitted` are independent strict booleans.
- **Forbidden PII/secret rejection:** Hard-blocks 25 PII/credential keys (`name`, `full_name`, `email`, `reporter_email`, `phone`, `address`, `password`, `token`, `jwt`, `firebase_uid`, `passport`, `ssn`, `aadhaar`, `pan_number`, `bank_account`, `credit_card`, `ip_address`, etc.) plus UUID-only `feedback_id` and opaque `opaque_analysis_ref`.
- **Automated PII check vs. human review:** Regex screening catches common emails, phone numbers, and crypto wallets — **human privacy review remains mandatory** because automated patterns cannot detect personal names, street addresses, or subtle identifiers.
- **Benchmark admission (`check_benchmark_admission()`):** Blocks any record missing standalone consent, evaluation permission, `active` retention, completed privacy review, corroborated evidence, dual independent review, binary verified label (`inconclusive` blocked), provenance, dedup/overlap check, or license/retention clearance.

---

## 3. Limitations & Preservation Confirmation

- **Limitations:** Standalone prototype only — no production UI, API endpoint, encryption-at-rest storage, consent withdrawal workflow, or reviewer dashboard has been implemented yet. Automated PII regex checks are advisory only and require human sign-off.
- **Preservation:** Zero real feedback collected, zero real user reports read, zero external datasets downloaded, zero production/frontend/DB/Firebase modifications, zero V1/V2 artifact or benchmark changes, and zero Git commits/pushes.
