# Phase 6I-5 — Independent Benchmark Integration Readiness Audit

- **Generated:** `2026-12-30`
- **Scope:** Compatibility, security, correctness, and integration-readiness audit of Phase 6I-1 through Phase 6I-4
- **Mode:** Isolated prototype audit and remediation only (no production integration, no downloads, no training, no real PII/user reports)
- **Overall Readiness Decision:** **`READY_WITH_REMEDIATION`**

> Isolated schema/QC code defects discovered during the audit and interoperability testing have been patched and verified by tests. Non-code prerequisites (opt-in consent UI/policy, encrypted quarantined storage & RBAC review dashboard, structural dual-reviewer independence, and cleared real-world independent records) remain required before any production integration.

---

## 1. Components Audited

| Phase | Component | Status |
|---|---|---|
| 6I-1 | `backend/ml/reports/phase6i1_dataset_discovery_report.{md,json}` | Consistent (`9` sources audited; EMSCAD derivatives rejected as independent) |
| 6I-2 | `backend/ml/evaluation/independent_benchmark_schema.py` | **Patched** (HIGH finding resolved) |
| 6I-2 | `backend/ml/evaluation/independent_benchmark_qc.py` | **Patched** (LOW findings resolved: internal near-dup + `use_idf=False`) |
| 6I-3 | `backend/ml/reports/phase6i3_access_verification_report.{md,json}` & gitignored `independent_dataset_acquisition_manifest_template.json` | Consistent (no ready public dataset; *Anansi* & BBB require permission; FTC restricted; Kaggle synthetic rejected) |
| 6I-4 | `backend/ml/evaluation/first_party_feedback_schema.py` & `first_party_feedback_policy.md` | **Patched** (MEDIUM findings resolved) |
| 6I-5 | `backend/tests/test_phase6i_interoperability.py` | **Added** (`10` synthetic end-to-end/security/QC scenarios) |

---

## 2. Audit Findings & Severities

| ID | Severity | Status | Component | Finding & Resolution |
|---|---|---|---|---|
| F-01 | **HIGH** | **PATCHED** | `independent_benchmark_schema.py` | `license_status` and `pii_review_status` compliance checks previously ran only when `label_confidence == "high"`, allowing `medium`/`low`-confidence scorable binary (`fraudulent`/`genuine`) records with `license_status="UNKNOWN"` or `pii_review_status="pending_review"` to pass validation and `qc_passed=True`. **Fix:** moved both checks outside the `high`-confidence branch so all scorable binary records require `license_status in {"cleared", "research_only_approved"}` and `pii_review_status in {"redacted_verified", "no_pii_verified"}`. `uncertain` records continue to allow `UNKNOWN`/`pending_review` with warnings only. |
| F-02 | **MEDIUM** | **PATCHED** | `first_party_feedback_schema.py` | Label vocabulary mismatch between Phase 6I-4 (`verified_fraudulent`/`verified_genuine`/`inconclusive`) and Phase 6I-2 (`fraudulent`/`genuine`/`uncertain`) with no enforced conversion bridge. **Fix:** added `to_independent_benchmark_payload()`, which refuses conversion unless all 10 `check_benchmark_admission()` gates pass, maps binary labels cleanly, exports zero PII/forbidden fields, and sets `source_type="verified_first_party_opt_in"`. |
| F-03 | **MEDIUM** | **PATCHED** | `first_party_feedback_schema.py` | `evidence_status="corroborated"` could previously pass alongside `evidence_category="none"`. **Fix:** rejected `evidence_category == "none"` whenever `evidence_status == "corroborated"` or `verification_label in {"verified_fraudulent", "verified_genuine"}`. |
| F-04 | **MEDIUM** | **OPEN** | `independent_benchmark_schema.py` / `first_party_feedback_schema.py` | Dual-review independence (`reviewer_1_id_hash != reviewer_2_id_hash`) is not yet structurally enforced — `verified_dual_review` and `dual_review_complete` are currently status strings asserted by callers. Acceptable for the isolated prototype; **must** be enforced with immutable audit logs and distinct reviewer identifiers before production integration. |
| F-05 | **LOW** | **PATCHED** | `independent_benchmark_qc.py` | Near-duplicate checks previously ran only against `reference_texts`, missing near-duplicate edits inside the same incoming batch. **Fix:** added `internal_near_duplicates` checking (plus label-conflict and split-leakage escalation for near-duplicate pairs). |
| F-06 | **LOW** | **PATCHED** | `independent_benchmark_qc.py` | Caught by Phase 6I-5 interoperability testing: the initial internal near-duplicate TF-IDF vectorizer used `use_idf=True`, which severely suppressed cosine similarity on small incoming batches (`N=2..10`). Changing 1 word (`daily` → `weekly`) in a 28-token posting dropped cosine to `0.885` with `use_idf=True` vs. `0.9455` with `use_idf=False` (and `0.7657` vs. `0.8800` on a 13-token snippet). **Fix:** switched `int_vec` to `use_idf=False` so internal similarity is independent of batch size. **Residual note:** on very short snippets (< ~32 non-stopword tokens), a 1-word swap with `ngram_range=(1, 2)` TF cosine can still fall slightly below the default `0.95` threshold; callers auditing short messages may explicitly pass a tighter `near_dup_cosine` value or inspect `word_jaccard`. |
| F-07 | **LOW** | **OPEN** | `independent_benchmark_qc.py` | `scan_pii_patterns()` is a regex advisory check covering email addresses, phone numbers, and crypto wallet addresses only. It cannot reliably detect personal names, street addresses, government IDs, or social handles (`@user`, `t.me/...`, `wa.me/...`). Mandatory human privacy review must remain required. |

---

## 3. Target Data Lifecycle & Approval Gates

```text
Source discovery (6I-1)
  → Permission & license verification (6I-3)
  → Acquisition recorded in manifest (6I-3)
  → Provenance validation (non-EMSCAD, independent vs. synthetic separated)
  → Human PII review + regex advisory scan (6I-2 / 6I-4)
  → Label verification (evidence-backed, dual review)
  → Duplicate & overlap checks (exact + internal near-dup + reference EMSCAD)
  → 10-gate benchmark admission (6I-4 bridge for first-party opt-in only)
  → Offline evaluation (binary metrics exclude `uncertain` / `inconclusive`)
```

First-party feedback enters only after explicit opt-in consent separate from app Terms of Use, remains quarantined until privacy review, corroborated evidence, dual review, and active retention checks pass, and never automatically authorizes model training (`training_use_permitted` is independent of `evaluation_use_permitted`).

---

## 4. Verification Summary

- **Focused Phase 6I tests:** `23 passed in 3.92s`
  - `tests/test_phase6i_interoperability.py` — `10` passed
  - `tests/test_independent_benchmark_qc.py` — `6` passed
  - `tests/test_first_party_feedback_schema.py` — `7` passed
- **Full backend regression suite:** `373 passed in 68.61s (0:01:08)` (up from `356` baseline + `7` Phase 6I-4 + `10` Phase 6I-5)
- **Production & artifact preservation check:** Verified unchanged sizes and UTC timestamps for:
  - `serving_aligned_pipeline.joblib` (`1,532,733` B, `2026-12-29 08:36:07 UTC`)
  - `job_scam_pipeline.joblib` (`2,489,338` B, `2026-12-29 08:36:07 UTC`)
  - `metadata.json` (`3,002` B, `2026-12-29 08:36:07 UTC`)
  - `job_postings_train.csv` (`33,718,215` B, `2026-12-29 08:21:11 UTC`)
  - `v2_shadow_raw_lr_v1.0.0.joblib` (`1,534,509` B, `2026-12-30 09:26:14 UTC`)
  - `v2_shadow_sigmoid_lr_v1.0.0.joblib` (`6,392,432` B, `2026-12-30 09:26:15 UTC`)
  - `hybrid_benchmark_cases.json` (`36,338` B, `2026-12-30 07:49:55 UTC`)
  - `modern_scam_benchmark_v2_cases.json` (`33,559` B, `2026-12-30 09:04:38 UTC`)

---

## 5. Readiness Decision & Required Prerequisites

**Decision:** **`READY_WITH_REMEDIATION`**

All isolated Phase 6I code defects affecting schema compliance, bridge safety, evidence consistency, and internal near-duplicate detection are patched and covered by automated tests. Before any controlled production integration (future Phase 6I-6+), the following non-code/architectural prerequisites must be completed and approved:

1. **Consent & privacy UX/policy:** Standalone opt-in consent UI, privacy notice, separate evaluation vs. training toggles, and self-service withdrawal workflow.
2. **Encrypted quarantined storage & RBAC:** Separate encrypted quarantine store (no direct writes to benchmark/training pools), role-restricted reviewer dashboard, retention TTL/deletion job, and audit logging.
3. **Structural reviewer independence (F-04):** Persist distinct opaque reviewer ID hashes and adjudication records; enforce `reviewer_1_id_hash != reviewer_2_id_hash` in code.
4. **Cleared independent real-world data:** Obtain written permission/licensing for *Anansi*, BBB, or another independent source (or accumulate consented, corroborated first-party records). Until then, `ready_independent_dataset_available` remains `false`.
5. **Short-text near-dup calibration (F-06 note):** When ingesting very short messages (e.g., WhatsApp/Telegram snippets), evaluate a dedicated short-text near-duplicate threshold or Jaccard-first rule alongside the default `0.95` TF cosine gate.
6. **Mandatory human PII review (F-07):** Keep human redaction review mandatory since regex checks do not catch names, addresses, or social handles.

---

## 6. Files Changed in Phase 6I-5

- Modified (isolated evaluation prototypes only):
  - `backend/ml/evaluation/independent_benchmark_schema.py`
  - `backend/ml/evaluation/independent_benchmark_qc.py`
  - `backend/ml/evaluation/first_party_feedback_schema.py`
- Created:
  - `backend/tests/test_phase6i_interoperability.py`
  - `backend/ml/reports/phase6i5_integration_readiness_report.md`
  - `backend/ml/reports/phase6i5_integration_readiness_report.json`

No production frontend/backend code, Flask routes, MongoDB collections, Firebase config, `.env` files, V1/V2 artifacts, or existing benchmark records were modified.
