# Phase 6J-8 — Authorized Independent Data Acquisition Checklist

> **Do NOT download datasets, scrape websites, contact dataset owners automatically, or ingest real user reports until every applicable gate below is signed off.**

---

## 1. Licensing & Written Permission
- [ ] Canonical publisher, source URL, and access method verified (no secondary wrappers masquerading as original data).
- [ ] Underlying record rights verified separately from repository/code license (e.g., paper `CC BY 4.0` ≠ raw dataset license).
- [ ] Written permission obtained when required (*Anansi*, BBB Scam Tracker), explicitly covering:
  - [ ] Research use
  - [ ] Local storage
  - [ ] Evaluation
  - [ ] Derived statistics
  - [ ] Publication/sharing of aggregate results (training permission tracked separately!)

## 2. Provenance & Anti-Leakage
- [ ] Collection period, publication date, and annotation rubric documented.
- [ ] Confirmed **not** EMSCAD-derived (`provenance_status != "emscad_derived"`).
- [ ] Synthetic examples strictly separated (`source_type != "synthetic"` in independent real-world pool).
- [ ] SHA-256 checksum recorded in acquisition manifest (`independent_dataset_acquisition_manifest_template.json` → filled copy).
- [ ] Exact, short-text, and sparse EMSCAD overlap QC executed via `independent_benchmark_qc.py`.

## 3. Privacy, PII Review & Sensitive Documents
- [ ] Source-side redaction verified (if any) and **human local PII review** completed.
- [ ] Advisory regex scan run (`scan_pii_patterns()`), explicitly acknowledging it does **not** guarantee complete PII removal.
- [ ] Human checklist signed off: personal names, street addresses, emails, phones, crypto wallets, social handles (`@user`, `t.me/...`, `wa.me/...`), and indirect identifiers reviewed.
- [ ] Sensitive evidence documents (`passport`, `bank_statement`, `payment_receipt`, `screenshot`, `id_document`, etc.) excluded (`FORBIDDEN_SENSITIVE_FIELDS`).

## 4. Label Verification & Reviewer Independence
- [ ] Every binary (`fraudulent`/`genuine`) label backed by explicit non-`UNKNOWN`, non-model-only `label_evidence`.
- [ ] Two **distinct** trained human reviewers complete independent review (`reviewer_id_hash` SHA-256 only, zero raw reviewer PII).
- [ ] Backend RBAC identity service + immutable audit log confirms two hashes belong to two distinct humans.
- [ ] Conflicting or insufficient-evidence cases assigned `uncertain` / `inconclusive` and excluded from binary scoring.

## 5. Secure Storage, Access Control & Retention (First-Party Opt-In Only)
- [ ] Standalone explicit opt-in consent UI separate from general Terms of Use (`evaluation_use_permitted` separate from `training_use_permitted`).
- [ ] Encrypted quarantined storage with strict RBAC least-privilege access (never mixed into live training/benchmark pools).
- [ ] Automated withdrawal handling (`withdrawal_requested` blocks admission immediately) and retention TTL purge jobs verified.
- [ ] Audit logs record opaque IDs, timestamps, reviewer ID hashes, and transitions only — **never** raw text or PII.
