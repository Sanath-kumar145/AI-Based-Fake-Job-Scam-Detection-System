# JobShield AI — Phase 6I-2: Independent Modern Benchmark Design & Quality-Control Framework

> **Generated:** `2026-12-30`  
> **Scope:** Benchmark schema and quality-control tooling ONLY. **No real-world benchmark records were invented or added**, no datasets were downloaded, no models were trained/activated, and no production backend/frontend files or V1/V2 artifacts were modified.

---

## 1. Existing Infrastructure Reused

Reviewed Phase 6B, 6F, 6G, 6H, and 6I-1 components and reused directly (zero duplication):
- `ml.training.preprocess.text_group_hash`
- `ml.evaluation.evaluate_group_cv._alnum_norm`, `_word_set`, `_word_jaccard`

---

## 2. Versioned Benchmark Record Schema (`independent_benchmark_schema.py`, `v1.0.0`)

Every record requires explicit non-empty strings (using `"UNKNOWN"` whenever unverified — never guessing missing facts):
- **Identity & provenance:** `case_id`, `source_name`, `source_url`, `source_type`, `collection_date`, `publication_date`, `provenance_status`
- **Content & taxonomy:** `category`, `job_text`
- **Labeling & review:** `label` (`fraudulent` | `genuine` | `uncertain`), `label_evidence`, `label_confidence` (`high` | `medium` | `low` | `UNKNOWN`), `review_status` (`verified_dual_review` | `single_review_pending` | `disagreement_needs_adjudication` | `unreviewed`), `reviewer_notes`
- **Compliance & splitting:** `license_status`, `pii_review_status`, `duplicate_group_id`, `split`

**Hard validation guards:**
- Rejects `provenance_status="emscad_derived"` from entering any independent benchmark.
- Rejects synthetic records (`source_type="synthetic"` or `provenance_status="synthetic_diagnostic"`) unless caller explicitly enables `allow_synthetic=True` for separate diagnostic pools.
- Rejects `restricted_not_permitted` licensing and `failed_contains_pii` review status.

---

## 3. Label-Verification Standards & Disagreement Handling

| Label | Qualification Standard |
| --- | --- |
| **Verified `fraudulent`** | Requires documented external/corroborated evidence (e.g., confirmed payment demand, verified brand impersonation, official advisory match, or dual-reviewed user confirmation). **Model predictions, keywords, or suspicious wording alone are rejected.** High confidence requires `verified_dual_review`, cleared licensing, passed PII review, and `verified_independent` provenance. |
| **Verified `genuine`** | Requires verified employer identity (matching official domain/ATS portal, verifiable posting, zero deceptive fee/harvesting demands). High confidence carries the same dual-review, license, PII, and provenance requirements. |
| **`uncertain` / insufficient evidence** | Assigned whenever evidence is incomplete or reviewers disagree (`review_status="disagreement_needs_adjudication"`). Cannot carry `label_confidence="high"`. **Always excluded from ordinary binary metrics** via `filter_scorable_binary_records()`. |

**Disagreement resolution:** When two reviewers assign different labels or a `duplicate_group_id` contains conflicting labels, mark `review_status="disagreement_needs_adjudication"`, keep `label="uncertain"`, escalate for tie-break review with documented rationale in `reviewer_notes`, and never silently overwrite or delete either review.

---

## 4. Quality-Control Capabilities (`independent_benchmark_qc.py`)

- Required-field, enum, and label-evidence validation (via `validate_benchmark_record()`).
- License & PII status checks (`UNKNOWN` / `pending_review` trigger warnings; `restricted_not_permitted` / `failed_contains_pii` fail QC).
- Automated regex PII scanner (`email_address`, `phone_number`, `crypto_wallet_address`) — **fails QC** if unredacted patterns appear in a record marked `redacted_verified` / `no_pii_verified`.
- Duplicate `case_id` detection and exact normalized text duplicate detection (`alnum_norm`).
- Near-duplicate overlap detection against existing project datasets (e.g., EMSCAD `11,005` rows) via `token_cosine >= 0.95 AND word_jaccard >= 0.75`.
- Conflicting-label detection within exact duplicates and declared `duplicate_group_id`s.
- Train/validation/test split leakage detection across `duplicate_group_id` and exact text.
- Strict separation of `synthetic` vs. `independent` counts and exclusion of `uncertain` cases from binary-scorable pools.

---

## 5. Recommended Category Composition *(Target Design — `0` Real Records Added)*

No real-world records were added in Phase 6I-2; coverage is tracked dynamically against these `8` categories once cleared records are ingested:
1. `remote_work_and_task_scams`
2. `company_impersonation`
3. `upfront_payment_requests`
4. `fake_interviews_and_offer_letters`
5. `messaging_app_recruitment`
6. `personal_information_collection`
7. `salary_and_job_claim_deception`
8. `genuine_suspicious_looking_language` *(essential hard negatives)*

---

## 6. Safe Onboarding Workflow for Future Verified Cases

1. **Clear rights first:** Verify explicit dataset/source license or user opt-in consent (`license_status` must be `cleared` or `research_only_approved`; never scrape ToS-prohibited sources like BBB).
2. **Redact PII before storage:** Replace emails, phones, handles, wallets, names, and query tokens; record `pii_review_status="redacted_verified"`.
3. **Dual independent review:** Document concrete `label_evidence` (never model scores alone); route disagreements to `uncertain`.
4. **Run QC gate against EMSCAD & prior benchmarks:** Execute `run_independent_benchmark_qc(batch, reference_texts=emscad_texts)` — block ingestion if `qc_passed` is `False`.
5. **Version & freeze:** Store in a dedicated folder outside training datasets with SHA-256 manifest, keeping `synthetic`, `independent`, and `uncertain` pools strictly separated.

---

## 7. Files Created, Limitations & Verification

- **Created:**
  - [independent_benchmark_schema.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/independent_benchmark_schema.py)
  - [independent_benchmark_qc.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/evaluation/independent_benchmark_qc.py)
  - [test_independent_benchmark_qc.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/tests/test_independent_benchmark_qc.py)
  - [phase6i2_benchmark_design_report.md](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/reports/phase6i2_benchmark_design_report.md)
  - [phase6i2_benchmark_design_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/reports/phase6i2_benchmark_design_report.json)
- **Limitations:**
  - Framework holds **zero** real-world benchmark records yet — category coverage has **not** been achieved.
  - PII regex scanning (`email`, `phone`, `crypto_wallet`) is advisory and cannot replace human review for personal names, street addresses, or subtle identifiers.
  - Phrase-based weak-evidence detection catches explicit markers (`"model prediction only"`, etc.) and complements, rather than replaces, human adjudication.
- **Preservation:** Zero production backend/frontend files, V1/V2 artifacts, original CSV, or existing benchmarks modified; zero external datasets downloaded; zero Git commits/pushes.
