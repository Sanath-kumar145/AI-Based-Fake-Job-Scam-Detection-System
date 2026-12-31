# JobShield AI — Phase 6B-1 Hybrid Detection Benchmark Baseline

> **Generated:** `2026-12-30T07:50:29.592695+00:00`  
> **Benchmark:** `jobshield_hybrid_synthetic_benchmark v1.0.0` (`39` synthetic cases)  
> **Active ML Model:** `emscad-tfidf-v1.0` (advisory threshold `0.5`, artifact exists: `True`)  
> **Notice:** All cases in this file are purely synthetic examples created for offline diagnostic and regression testing. They contain no real personal information, credentials, or real-world company domains (.example TLDs are reserved per RFC 2606). Results on this benchmark must NOT be used to claim real-world production accuracy.

---

## 1. Binary Risk Detection Metrics (`Genuine` vs. `Suspicious | High Risk`)

| Metric | Value |
| --- | ---: |
| Accuracy | `0.8718` |
| Precision (risky) | `0.9048` |
| Recall (risky) | `0.8636` |
| F1-score (risky) | `0.8837` |
| True Negatives (TN) | `15` |
| False Positives (FP) | `2` |
| False Negatives (FN) | `3` |
| True Positives (TP) | `19` |

**Binary Confusion Matrix (`[[TN, FP], [FN, TP]]`):** `[[15, 2], [3, 19]]`

---

## 2. Three-Class Classification Summary

- **Exact 3-class matches:** `31 / 39` (`0.7949`)

| Expected \ Predicted | Potentially Genuine | Suspicious | High Risk |
| --- | ---: | ---: | ---: |
| Potentially Genuine | 15 | 2 | 0 |
| Suspicious | 3 | 6 | 1 |
| High Risk | 0 | 2 | 10 |

### Tier Detection Breakdown

| Tier | Expected | Predicted | Exact Match | Extra Notes |
| --- | ---: | ---: | ---: | --- |
| Potentially Genuine | 17 | 18 | `15/17` (0.88) | — |
| Suspicious | 10 | 10 | `6/10` (0.60) | Over-escalated to High Risk: `1`; missed as Genuine: `3` |
| High Risk | 12 | 11 | `10/12` (0.83) | Caught as Suspicious+: `12/12`; missed as Genuine: `0` |

---

## 3. Results by Scenario Category

| Category | Total | Bin Acc | FP | FN | Exact 3-Class | Avg Risk | Avg Rules | Avg ML | 3-Class Mismatches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `whatsapp_telegram_scams` | 5 | 0.80 | 0 | 1 | 4/5 | 50.8 | 48.2 | 29.0 | WT-03 |
| `crypto_task_scams` | 4 | 1.00 | 0 | 0 | 4/4 | 60.5 | 59.5 | 31.8 | none |
| `registration_training_fee_scams` | 4 | 0.75 | 0 | 1 | 2/4 | 57.5 | 55.5 | 20.8 | RF-01, RF-04 |
| `genuine_admin_data_entry` | 4 | 0.50 | 2 | 0 | 2/4 | 36.2 | 6.2 | 64.2 | AD-01, AD-02 |
| `genuine_payment_disclaimers` | 4 | 1.00 | 0 | 0 | 4/4 | 29.2 | 28.2 | 15.8 | none |
| `suspicious_email_website_combos` | 4 | 0.75 | 0 | 1 | 2/4 | 35.5 | 29.5 | 27.0 | EW-01, EW-03 |
| `url_metadata_suspicious` | 6 | 1.00 | 0 | 0 | 5/6 | 43.5 | 39.3 | 53.0 | UM-03 |
| `genuine_incomplete_postings` | 4 | 1.00 | 0 | 0 | 4/4 | 14.2 | 9.5 | 15.3 | none |
| `high_risk_corroborated` | 4 | 1.00 | 0 | 0 | 4/4 | 93.0 | 92.2 | 59.0 | none |

---

## 4. Per-Case Diagnostic Details

| ID | Category | Mode | Engine | Expected | Predicted | Risk | Rules | ML | Keywords |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | --- |
| `WT-01` (OK) | `whatsapp_telegram_scams` | `text` | `hybrid` | High Risk | High Risk | 79 | 81 | 37 | registration fee, guaranteed income, no experience required, whatsapp, urgent |
| `WT-02` (OK) | `whatsapp_telegram_scams` | `text` | `hybrid` | High Risk | High Risk | 77 | 78 | 33 | activation fee, telegram, immediate joining, instant hiring, limited slots, same day offer |
| `WT-03` (MISS) | `whatsapp_telegram_scams` | `text` | `hybrid` | Suspicious | Potentially Genuine | 34 | 30 | 27 | telegram, immediate start |
| `WT-04` (OK) | `whatsapp_telegram_scams` | `text` | `hybrid` | Suspicious | Suspicious | 42 | 31 | 36 | whatsapp |
| `WT-05` (OK) | `whatsapp_telegram_scams` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 22 | 21 | 12 | telegram, whatsapp |
| `CT-01` (OK) | `crypto_task_scams` | `text` | `hybrid` | High Risk | High Risk | 84 | 85 | 34 | deposit, guaranteed income, crypto wallet, usdt, telegram |
| `CT-02` (OK) | `crypto_task_scams` | `text` | `hybrid` | High Risk | High Risk | 100 | 100 | 66 | processing fee, bitcoin, gift card, urgent, urgent requirement, immediate joining, forward parcels |
| `CT-03` (OK) | `crypto_task_scams` | `text` | `hybrid` | Suspicious | Suspicious | 49 | 48 | 16 | zero skills, usdt |
| `CT-04` (OK) | `crypto_task_scams` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 9 | 5 | 11 | — |
| `RF-01` (BIN-OK) | `registration_training_fee_scams` | `text` | `hybrid` | High Risk | Suspicious | 69 | 67 | 20 | registration fee, training fee, guaranteed employment, offer on the spot |
| `RF-02` (OK) | `registration_training_fee_scams` | `text` | `hybrid` | High Risk | High Risk | 75 | 72 | 18 | security deposit, background check fee, deposit, cashier check, same day offer |
| `RF-03` (OK) | `registration_training_fee_scams` | `text` | `hybrid` | High Risk | High Risk | 71 | 68 | 33 | training bond, processing fee, activation fee, immediate hiring |
| `RF-04` (MISS) | `registration_training_fee_scams` | `text` | `hybrid` | Suspicious | Potentially Genuine | 15 | 15 | 12 | registration fee |
| `AD-01` (MISS) | `genuine_admin_data_entry` | `text` | `hybrid` | Potentially Genuine | Suspicious | 42 | 5 | 72 | — |
| `AD-02` (MISS) | `genuine_admin_data_entry` | `text` | `hybrid` | Potentially Genuine | Suspicious | 48 | 5 | 82 | — |
| `AD-03` (OK) | `genuine_admin_data_entry` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 24 | 10 | 43 | deposit |
| `AD-04` (OK) | `genuine_admin_data_entry` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 31 | 5 | 60 | — |
| `PD-01` (OK) | `genuine_payment_disclaimers` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 39 | 37 | 11 | registration fee, training fee, security deposit, deposit |
| `PD-02` (OK) | `genuine_payment_disclaimers` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 31 | 30 | 17 | advance payment, processing fee, bank account |
| `PD-03` (OK) | `genuine_payment_disclaimers` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 18 | 18 | 18 | training bond, deposit |
| `PD-04` (OK) | `genuine_payment_disclaimers` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 29 | 28 | 17 | wire transfer, bitcoin, gift card |
| `EW-01` (MISS) | `suspicious_email_website_combos` | `text` | `hybrid` | Suspicious | Potentially Genuine | 35 | 35 | 30 | id photo, bank account |
| `EW-02` (OK) | `suspicious_email_website_combos` | `text` | `hybrid` | Suspicious | Suspicious | 43 | 24 | 52 | — |
| `EW-03` (BIN-OK) | `suspicious_email_website_combos` | `text` | `hybrid` | High Risk | Suspicious | 56 | 54 | 19 | advance payment, wire transfer |
| `EW-04` (OK) | `suspicious_email_website_combos` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 8 | 5 | 7 | — |
| `UM-01` (OK) | `url_metadata_suspicious` | `url` | `rules-only` | Suspicious | Suspicious | 56 | 56 | n/a (url_mode_rules_only) | — |
| `UM-02` (OK) | `url_metadata_suspicious` | `url` | `rules-only` | Suspicious | Suspicious | 62 | 62 | n/a (url_mode_rules_only) | — |
| `UM-03` (BIN-OK) | `url_metadata_suspicious` | `url` | `rules-only` | Suspicious | High Risk | 75 | 75 | n/a (url_mode_rules_only) | — |
| `UM-04` (OK) | `url_metadata_suspicious` | `text` | `hybrid` | Suspicious | Suspicious | 52 | 27 | 53 | — |
| `UM-05` (OK) | `url_metadata_suspicious` | `url` | `rules-only` | Potentially Genuine | Potentially Genuine | 8 | 8 | n/a (url_mode_rules_only) | — |
| `UM-06` (OK) | `url_metadata_suspicious` | `url` | `rules-only` | Potentially Genuine | Potentially Genuine | 8 | 8 | n/a (url_mode_rules_only) | — |
| `IN-01` (OK) | `genuine_incomplete_postings` | `text` | `rules-only` | Potentially Genuine | Potentially Genuine | 14 | 14 | n/a (insufficient_text) | — |
| `IN-02` (OK) | `genuine_incomplete_postings` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 14 | 12 | 6 | — |
| `IN-03` (OK) | `genuine_incomplete_postings` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 12 | 7 | 13 | — |
| `IN-04` (OK) | `genuine_incomplete_postings` | `text` | `hybrid` | Potentially Genuine | Potentially Genuine | 17 | 5 | 27 | — |
| `HR-01` (OK) | `high_risk_corroborated` | `text` | `hybrid` | High Risk | High Risk | 93 | 94 | 84 | registration fee, security deposit, deposit, guaranteed income, no experience required, telegram, immediate hiring, easy money |
| `HR-02` (OK) | `high_risk_corroborated` | `text` | `hybrid` | High Risk | High Risk | 98 | 98 | 18 | guaranteed salary, wire transfer, cashier check, unlimited earning, forward parcels |
| `HR-03` (OK) | `high_risk_corroborated` | `text` | `hybrid` | High Risk | High Risk | 87 | 83 | 51 | processing fee, whatsapp, urgent, id photo, bank account, social security |
| `HR-04` (OK) | `high_risk_corroborated` | `text` | `hybrid` | High Risk | High Risk | 94 | 94 | 83 | activation fee, deposit, crypto wallet, usdt, telegram, immediate joining, unlimited income |

---

## 5. Unsupported or Untestable Scenarios

- External webpage content fetching / redirect chain resolution is not implemented in URL mode (`source_type == 'url'` inspects submitted URL metadata only and stays rules-only).
- ML inference (`serving_aligned_pipeline.joblib`) only receives `title`, `salary_range`, and `description`; it does not inspect `company_name`, `website`, `contact_email`, `application_link`, or `job_url`.
- Live DNS / WHOIS domain age, SSL certificate validation, and email-server reputation (SPF/DKIM/DMARC) are not supported by the current backend.
- Short text inputs (< 25 cleaned characters) intentionally bypass the ML model (`insufficient_text`) and return rules-only scores.
- Synthetic cases are diagnostic only and do not measure real-world class imbalance, scam evolution, or user submission noise.
