# Phase 6I-6 — Benchmark QC Gap Remediation Report

- **Generated:** `2026-12-30`
- **Previous Milestone:** Phase 6I-5 (`READY_WITH_REMEDIATION`)
- **Mode:** Isolated prototype remediation only (no production code changes, no Flask/MongoDB/Firebase wiring, no real feedback, no downloads, no model training)
- **Overall Status:** All three targeted QC gaps remediated at the schema/QC/policy level with synthetic verification (`388 passed in 63.14s`).

---

## 1. Finding Status Summary

| ID | Severity | Status | Component(s) | Summary |
|---|---|---|---|---|
| **F-04** | MEDIUM | **`PATCHED`** | `independent_benchmark_schema.py`, `first_party_feedback_schema.py` | Shared `ReviewerEntry` + `validate_reviewer_entries()` enforce 2 distinct completed 64-char hex SHA-256 `reviewer_id_hash` entries for verified labels (`verified_dual_review`, high-confidence binary benchmark labels, `dual_review_complete`, `verified_fraudulent`/`verified_genuine`). Duplicate reviewer entries, incomplete reviews, conflicting binary decisions, and raw reviewer PII keys (`reviewer_name`, `reviewer_email`, `reviewer_phone`, `reviewer_user_id`) are rejected. Conflicting decisions require `uncertain`/`inconclusive` + `disagreement_needs_adjudication`. Gate 6 in `check_benchmark_admission()` enforces structural independence even on directly constructed records, and `to_independent_benchmark_payload()` propagates mapped `review_entries`. |
| **F-06** | LOW | **`PATCHED`** | `independent_benchmark_qc.py` | Added configurable `ShortTextDupConfig` and `_detect_short_text_near_duplicate()` implementing 3 conservative gates (`spelling_edit`, `word_reorder`, `small_wording_swap`) guarded by exact matching of polarity/negation tokens (`_SHORT_TEXT_POLARITY_TOKENS`) and extracted numeric tokens (`_NUMBERS_RE`). Also discovered and fixed a stopword-blind false match inside `internal_near_duplicates`: scikit-learn's `stop_words="english"` stripped `"no"`, `"never"`, and `"always"`, causing `"negation_flip"` and `"no_vs_a_flip"` to score `cos=1.000`. Applying the same polarity/numeric guard to short pairs inside `internal_near_duplicates` eliminates those false positives while leaving longer-text duplicate checks completely untouched. |
| **F-07** | LOW | **`PARTIALLY_PATCHED`** | `independent_benchmark_schema.py`, `independent_benchmark_qc.py`, `first_party_feedback_schema.py`, `first_party_feedback_policy.md` | Schema, QC metadata, and policy safeguards are patched: `automated_pii_scan_passed` is rejected as a substitute for human review; QC returns `pii_scan_advisory_only=True`, `pii_scan_limitations`, and `human_privacy_review_checklist` (covering names, street addresses, emails, phones, crypto wallets, social handles/chat links, indirect identifiers, and no sensitive docs); shared `FORBIDDEN_SENSITIVE_FIELDS` blocks sensitive evidence documents (`evidence_document`, `evidence_file`, `screenshot`, `attachment`, `passport`, `national_id`, `drivers_license`, `government_id`, `bank_statement`, `payment_receipt`, `tax_form`, etc.) in both schemas. Marked `PARTIALLY_PATCHED` because regex scanning inherently cannot guarantee complete PII removal and actual human privacy-review operations are not yet deployed. |

---

## 2. Short-Message Duplicate Strategy & Empirical Trade-Offs (F-06)

### Default Configurable Thresholds (`ShortTextDupConfig`)
- Token window: `min_tokens=5`, `max_tokens=40` (on `_alnum_norm` tokens)
- **Gate A — `spelling_edit`:** `char_wb(3,5)` cosine `>= 0.80` **AND** `SequenceMatcher` ratio `>= 0.94` **AND** unigram TF cosine `>= 0.70`
- **Gate B — `word_reorder`:** `char_wb(3,5)` cosine `>= 0.92` **AND** unigram TF cosine `>= 0.95` **AND** `word_jaccard >= 0.90`
- **Gate C — `small_wording_swap`:** `char_wb(3,5)` cosine `>= 0.85` **AND** `SequenceMatcher` ratio `>= 0.90` **AND** unigram TF cosine `>= 0.88` **AND** `word_jaccard >= 0.80`
- **Conservative Guards:** `require_matching_polarity_tokens=True`, `require_matching_numbers=True`

### Synthetic Evaluation Pairs

| Pair | `char` | `seq` | `tok` | `jac` | Polarity= | Numbers= | Result |
|---|---:|---:|---:|---:|:---:|:---:|:---|
| `spelling_edit` | `0.840` | `0.980` | `0.750` | `0.600` | `True` | `True` | **Caught (`spelling_edit`)** |
| `word_reorder` | `1.000` | `0.514` | `1.000` | `1.000` | `True` | `True` | **Caught (`word_reorder`)** |
| `small_wording_swap` | `0.869` | `0.934` | `0.917` | `0.846` | `True` | `True` | **Caught (`small_wording_swap`)** |
| `negation_flip` (`never` vs `always`) | `0.912` | `0.923` | `0.909` | `0.833` | `False` | `True` | **Not flagged (protected)** |
| `no_vs_a_flip` (`no fee` vs `a fee`) | `0.987` | `0.978` | `0.909` | `0.833` | `False` | `True` | **Not flagged (protected)** |
| `amount_flip` (`50` vs `500`) | `0.974` | `0.992` | `0.909` | `0.833` | `True` | `False` | **Not flagged (protected)** |
| `refundable_vs_nonrefundable` | `0.942` | `0.976` | `0.909` | `0.833` | `False` | `True` | **Not flagged (protected)** |
| `fake_vs_real` | `0.927` | `0.949` | `0.909` | `0.833` | `False` | `True` | **Not flagged (protected)** |
| `diff_meaning_similar_vocab` | `0.432` | `0.602` | `0.545` | `0.375` | `True` | `True` | **Not flagged** |
| `legit_vs_scam_resemble` | `0.502` | `0.624` | `0.445` | `0.286` | `False` | `True` | **Not flagged** |
| `similar_vocab_diff_job` | `0.720` | `0.859` | `0.800` | `0.667` | `True` | `True` | **Not flagged** |

### Precision-Oriented Trade-Offs & Limitations
1. **Recall vs. precision:** Polarity and numeric guards intentionally suppress matches if a scammer edits an amount (`50` → `500`) or introduces a typo specifically inside a guarded polarity word.
2. **Scope:** Pairwise short-text gating runs `O(N²)` within the incoming batch; large external reference checks continue using fast sparse TF-IDF matrix multiplication (`reference_near_overlaps`).
3. **Longer-text checks preserved:** Pairs above `max_tokens=40` continue using the exact existing `internal_near_duplicates` (`use_idf=False`, `near_dup_cosine=0.95`, `near_dup_jaccard=0.75`) and `reference_near_overlaps` rules.

---

## 3. Known Limitations (Overall)

- **Reviewer identity provenance (F-04 operational):** Schema validates SHA-256 hash format, distinctness, and completion, but cannot cryptographically prove two distinct hashes belong to two distinct humans without a future backend RBAC identity service and immutable audit log.
- **Regex PII coverage (F-07 inherent):** `scan_pii_patterns()` covers email addresses, phone numbers, and crypto wallet addresses only and **never** guarantees complete PII removal. Names, street addresses, social handles (`@user`, `t.me/...`, `wa.me/...`), and indirect identifiers require mandatory human review.
- **No cleared independent real-world dataset yet:** `ready_independent_dataset_available` remains `false`; all Phase 6I-6 tests use purely synthetic fixtures.

---

## 4. Verification Results

- **Focused Phase 6I & ML evaluation tests:** **`62 passed in 12.87s`**
  - `tests/test_phase6i_interoperability.py` (25 tests incl. parametrized F-04/F-06/F-07 cases)
  - `tests/test_independent_benchmark_qc.py` (6 tests)
  - `tests/test_first_party_feedback_schema.py` (7 tests)
  - `tests/test_evaluation_harness.py` (9 tests)
  - `tests/test_v2_dataset_prep.py` (7 tests)
  - `tests/test_v2_shadow_artifacts.py` (4 tests)
  - `tests/test_shadow_integration_compat.py` (4 tests)
- **Full backend regression suite:** **`388 passed in 63.14s (0:01:03)`** (up from `373` baseline + `15` new Phase 6I-6 test cases)
- **Artifact & benchmark preservation check:** Verified unchanged sizes and UTC timestamps for:
  - `serving_aligned_pipeline.joblib` (`1,532,733` B, `2026-12-29 08:36:07 UTC`)
  - `job_scam_pipeline.joblib` (`2,489,338` B, `2026-12-29 08:36:07 UTC`)
  - `metadata.json` (`3,002` B, `2026-12-29 08:36:07 UTC`)
  - `job_postings_train.csv` (`33,718,215` B, `2026-12-29 08:21:11 UTC`)
  - `v2_shadow_raw_lr_v1.0.0.joblib` (`1,534,509` B, `2026-12-30 09:26:14 UTC`)
  - `v2_shadow_sigmoid_lr_v1.0.0.joblib` (`6,392,432` B, `2026-12-30 09:26:15 UTC`)
  - `hybrid_benchmark_cases.json` (`36,338` B, `2026-12-30 07:49:55 UTC`)
  - `modern_scam_benchmark_v2_cases.json` (`33,559` B, `2026-12-30 09:04:38 UTC`)
- **Zero production integration:** No Flask routes, MongoDB collections, Firebase config, frontend files, `.env` files, real feedback, external downloads, or model training were modified or performed.

---

## 5. Files Changed in Phase 6I-6

- Modified:
  - `backend/ml/evaluation/independent_benchmark_schema.py`
  - `backend/ml/evaluation/independent_benchmark_qc.py`
  - `backend/ml/evaluation/first_party_feedback_schema.py`
  - `backend/ml/evaluation/first_party_feedback_policy.md`
  - `backend/tests/test_independent_benchmark_qc.py`
  - `backend/tests/test_first_party_feedback_schema.py`
  - `backend/tests/test_phase6i_interoperability.py`
- Created:
  - `backend/ml/reports/phase6i6_qc_gap_remediation_report.md`
  - `backend/ml/reports/phase6i6_qc_gap_remediation_report.json`
