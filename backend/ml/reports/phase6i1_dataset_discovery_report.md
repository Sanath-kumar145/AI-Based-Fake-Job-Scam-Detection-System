# JobShield AI — Phase 6I-1: Modern Scam Dataset Discovery & Provenance Audit

> **Generated:** `2026-12-30`  
> **Mode:** Read-only research and provenance audit.  
> **Constraints honored:** No datasets were downloaded, no websites were scraped, no user-submitted reports or PII were accessed, no models were trained/calibrated/activated, and no production code, artifacts, datasets, thresholds, weights, or existing benchmarks were modified.  
> **Factuality policy:** Any attribute that could not be directly verified from public documentation is marked **`UNKNOWN`** — never guessed. Repository or paper licenses are **not** assumed to cover underlying third-party data records.

---

## 1. Existing Project Data & Gap Summary

Reviewed project datasets, scripts, benchmarks, and Phase 6E–6H-3 reports:

| Asset | Source & Period | Records | Notes & Overlap |
| --- | --- | ---: | --- |
| `backend/ml/dataset/job_postings_train.csv` | **EMSCAD** subset (`2012–2014`) | `12,000` raw / `11,005` dedup (`500` fraud = `4.54%`) | Active V1 training source; SHA-256 `BFF4A764...8375`. Missing `~5,880` rows of the full `17,880`-row EMSCAD release locally. Lacks `company_name`, URLs, emails, and modern scam rails. |
| `backend/ml/dataset/job_postings_v2_candidate_v1.0.0.csv` | Derived from local `12,000` EMSCAD CSV | `11,005` rows (`9,393` dual-gate groups) | Gitignored Phase 6H-1 shadow candidate; `3` conflicting-label groups (`14` rows) flagged; `0` overlap with synthetic benchmarks. Still `2012–2014` EMSCAD era. |
| `hybrid_benchmark_cases.json` (Phase 6B) | Purely synthetic (RFC 2606/5737) | `39` scored (`22` scam, `17` genuine) | Rule-engine & hybrid diagnostics only — **never** real-world evidence or training data. |
| `modern_scam_benchmark_v2_cases.json` (Phase 6F) | Purely synthetic (RFC 2606/5737) | `27` scored + `3` quarantined | Independent zero-overlap diagnostic suite (`max_cos_vs_emscad=0.5026`). Diagnostics only — **never** real-world evidence or training data. |

**Confirmed modern scam gaps in EMSCAD (`11,005` dedup rows):** `telegram` (`0` fraud / `0` genuine), `whatsapp` (`0` / `21`), `crypto` (`0` / `7`), `bitcoin` (`0` / `8`), `usdt` (`0` / `0`), `gift card` (`0` / `2`), `zelle` (`0` / `0`), `cashier check` (`0` / `0`), `wire transfer` (`0` / `26`), `registration fee` (`1` / `0`), `training fee` (`0` / `0`), `upi` (`1` / `24`, substring noise). Clerical/admin postings suffer EMSCAD role-bias false positives (`AD-01`, `AD-02`).

---

## 2. Candidate External Datasets & Provenance Comparison

| # | Dataset / Source | Original Publisher & Direct URL | Period | Records & Split | Fraud / Genuine Definitions & Labeling | Explicit License / Permitted Use | Original vs. EMSCAD Derivative | PII / Sensitive Risk | Quality Classification |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | **EMSCAD (Full Release)** | Univ. of Aegean (Vidros et al., *MDPI Future Internet*, 2017); Kaggle mirror: `https://www.kaggle.com/datasets/shivamb/real-or-fake-fake-jobposting-prediction` | `2012–2014` | `17,880` (`17,014` genuine, `866` fraud = `4.84%`) | `fraudulent ∈ {0, 1}`; manually annotated real-life job ads | Displayed on Kaggle as **`CC0: Public Domain`** *(underlying scraped ad rights: **UNKNOWN** — verify before commercial redistribution)* | **Original** (`100%` superset of our local `12,000` rows; `~5,880` rows not yet local) | Masked `#URL_...#`, `#EMAIL_...#`, `#PHONE_...#` placeholders; residual names/addresses: **`UNKNOWN`** | **Suitable for further investigation** *(variance reduction only; does NOT solve modern scams)* |
| 2 | **DIFrauD (`job_scams` subset)** | Hugging Face (`difraud/difraud`): `https://huggingface.co/datasets/difraud/difraud` | `UNKNOWN` (cleaned EMSCAD derivative) | `14,295` cleaned (`13,696` non-deceptive, `599` deceptive = `4.19%`) | `is_deceptive ∈ {0, 1}`; derived from EMSCAD/GDD *(corrected inverted labels from early GDD)* | Displayed as **`MIT`** *(wrapper license; inherits EMSCAD provenance & underlying ad rights: **UNKNOWN**)* | **Derived / repackaging of EMSCAD** | Inherited from EMSCAD; unmasked residual PII: **`UNKNOWN`** | **Unsuitable** *(for training expansion — redundant with EMSCAD; reference only)* |
| 3 | **Generalized Deception Dataset (`job_scams.jsonl`, Zenodo)** | Zenodo (academic companion release); exact DOI/URL: **`UNKNOWN`** *(verify current revision directly on Zenodo)* | `UNKNOWN` | `UNKNOWN` *(~14k per DIFrauD lineage)* | `is_deceptive` — **Warning:** early Zenodo release contained **inverted/flipped labels** (`~13.5k` flagged deceptive, `~600` non-deceptive); fixed in later revisions | Open academic dataset; exact license string: **`UNKNOWN`** | **Derived / repackaging of EMSCAD** | Inherited from EMSCAD: **`UNKNOWN`** | **Unsuitable** *(redundant with EMSCAD + historical inverted-label hazard)* |
| 4 | **gplsi/fake_job_postings_balanced_va** | Hugging Face: `https://huggingface.co/datasets/gplsi/fake_job_postings_balanced_va` | `UNKNOWN` | Balanced (`50%/50%`); exact row count: **`UNKNOWN`** | Manual Valencian/Catalan translation of standard fake-job postings | Displayed as **`CC0`** *(underlying EMSCAD ad rights: **UNKNOWN**)* | **Derived / translated EMSCAD** | Inherited from EMSCAD: **`UNKNOWN`** | **Unsuitable** *(non-English & derived from EMSCAD)* |
| 5 | **agnialf/Internship-Job-Scam-Dataset** | Hugging Face: `https://huggingface.co/datasets/agnialf/Internship-Job-Scam-Dataset` *(file: `internship_job_scam_dataset.csv`)* | `UNKNOWN` | `<= 1,000` records *(exact count reported inconsistently: `< 1,000` vs `1,000` — **UNKNOWN** until inspected)* | `is_fraudulent ∈ {0, 1}` (internship/VA/pay-to-work focus); labeling verification process: **`UNKNOWN`** | Displayed as **`Apache 2.0`** *(verify provenance & whether records are scraped or synthetic — **UNKNOWN**)* | **Originality: UNKNOWN** (public summary does not verify real vs. synthetic or EMSCAD independence) | Real recruiter phone/email/name exposure: **`UNKNOWN`** | **Insufficient information** *(hold until provenance, real-vs-synthetic nature, license, and PII are audited)* |
| 6 | **Kaggle *Fake vs Real Job Postings (Synthetic NLP)*** | Kaggle *(exact canonical owner/URL slug: **`UNKNOWN`** — verify exact dataset URL before access)* | `UNKNOWN` (`~2024–2025` listing) | `3,000` rows, `25` columns; class balance: **`UNKNOWN`** | `is_fake` binary label; **synthetically generated** | Displayed as **`MIT`** *(verify exact Kaggle card)* | **Original synthetic** (no EMSCAD overlap) | Low expected (synthetic), accidental real domains/emails: **`UNKNOWN`** | **Suitable only for independent evaluation (diagnostic)** *(high circularity risk if evaluated against rules; never real-world evidence or training ground truth)* |
| 7 | **Anansi: Scalable Characterization of Message-Based Job Scams** | Abisheka Pitumpe & Amir Rahmati (Stony Brook Univ.), `https://arxiv.org/abs/2602.24223` (`DOI: 10.48550/arXiv.2602.24223`) | Published `Feb 2026` *(collection window: **UNKNOWN**)* | Paper reports `> 29,000` scam messages and `> 1,900` scammers *(public downloadable dataset count: **UNKNOWN** — no public dataset link verified)* | Scammer chat interactions via SMS/WhatsApp/Telegram + BBB reports; genuine-class pairing: **`UNKNOWN`** | Paper license: **`CC BY 4.0`** *(raw chat-log dataset license & release availability: **`UNKNOWN`** — do NOT assume manuscript license covers dataset)* | **Original modern** (message-based task scams, not traditional job-board ads) | **High potential risk** (real scammer/victim phone numbers, handles, crypto wallets, URLs if unredacted) | **Suitable for further investigation** *(best verified academic lead for modern WhatsApp/Telegram task scams; requires formal author inquiry & ethics/license review)* |
| 8 | **BBB Scam Tracker (Employment Scams)** | BBB Institute for Marketplace Trust: `https://www.bbb.org/scamtracker` (`Institute@iabbb.org`) | Ongoing | Public searchable tool; bulk count: **`UNKNOWN`** | Self-reported consumer scam submissions; verification status varies | **No open bulk download/data license.** Website Terms of Use **prohibit automated scraping/data mining**. Custom research access requires formal inquiry. | **Original modern** (includes text-message & task/video-boosting scams) | **High** (free-text reports may contain real names, emails, phones, handles) | **Insufficient information** *(no self-serve licensed dataset; requires institutional partnership only)* |
| 9 | **FTC Consumer Sentinel Network** | U.S. Federal Trade Commission *(exact researcher access portal URL: **`UNKNOWN`**)* | Ongoing | Aggregated government fraud reports; job-scam subset: **`UNKNOWN`** | Self-reported complaints; not paired with verified genuine job postings | Restricted application process for approved researchers; commercial ML training rights: **`UNKNOWN`** | **Original modern** | **High** (restricted PII-sensitive complaint data) | **Insufficient information** *(useful for macro trend citations, not an open ML training dataset)* |

---

## 3. Classification Rationale Summary

- **Suitable for further investigation (`2`):**
  - **Full EMSCAD (`17,880`):** Only established real-world, manually annotated, `CC0`-listed job-board benchmark; remaining `~5,880` rows could lower CV variance once deduplicated, *but* cannot solve modern scam coverage.
  - **Anansi (`arXiv:2602.24223`, `2026`):** Directly targets modern SMS/WhatsApp/Telegram task scams; requires contacting authors to verify whether a redacted, appropriately licensed dataset is available for research.
- **Suitable only for independent evaluation (`1`):**
  - **Kaggle Synthetic NLP (`3,000`):** Useful strictly for stress-testing metadata/phrasing edge cases — never as real-world evidence or training data.
- **Unsuitable (`3`):**
  - **DIFrauD (`job_scams`):** Derived from EMSCAD (adds zero modern signal and risks duplicate leakage).
  - **GDD (`job_scams.jsonl`):** EMSCAD-derived + documented early **inverted-label** bug.
  - **`gplsi/fake_job_postings_balanced_va`:** Non-English translation of EMSCAD.
- **Insufficient information (`3`):**
  - **`agnialf/Internship-Job-Scam-Dataset`:** Public documentation does not verify real vs. synthetic provenance, annotation rubric, exact license scope, or PII scrubbing.
  - **BBB Scam Tracker** & **FTC Consumer Sentinel:** Prohibitive scraping restrictions / no public bulk license for ML training.

---

## 4. Modern Recruitment Scam Coverage Gaps (Research Taxonomy)

> These are **research categories**, not claims that every posting exhibiting a trait is fraudulent. Single keywords or unusual conditions are never standalone proof of fraud.

1. **Fake remote-work opportunities** (task clicking, product/video rating, parcel-reshipping mules).
2. **Impersonation of legitimate companies** (lookalike domains, spoofed subdomains, cloned agency brands).
3. **Upfront payment or fee requests** (registration, activation, background check, equipment/deposit, crypto wallet unlock fees).
4. **Fake interviews and offer letters** (text-only/no-interview instant offers, high-pressure deadlines, forged offer PDFs).
5. **Messaging-app-based recruitment** (unsolicited SMS/WhatsApp/Telegram funnels bypassing corporate ATS).
6. **Identity and personal-information collection** (upfront SSN, passport/ID photos, bank routing numbers, OTPs).
7. **Unrealistic salary or work claims** (guaranteed daily income, extreme entry-level hourly pay for trivial work).
8. **Genuine postings with suspicious-looking wording** *(essential hard negatives)* (legitimate clerical/admin/data-entry jobs, `"direct deposit"`, anti-scam disclaimers, urgent retail shifts, omitted startup salaries, valid IDN/Unicode domains, legitimate third-party ATS subdomains).

---

## 5. Design of a Future Independent Real-World Benchmark *(No Records Created)*

1. **Strict isolation from EMSCAD:** Store separately (`backend/ml/benchmarks/independent_v1/` in a future approved phase); never mix into EMSCAD CV or training splits.
2. **Three-way label separation:** Keep `verified_genuine`, `verified_fraudulent`, and `uncertain_needs_adjudication` strictly separated (never score `uncertain` rows).
3. **Mandatory provenance schema per record:** `case_id`, `source_name`, `source_date`, `ingestion_date`, `taxonomy_category`, `verification_evidence`, `label_confidence` (`high|medium`), `license_reference`, `pii_redacted: true`, `reviewer_id_hash`, `reviewer_notes`.
4. **Duplicate & near-duplicate gate:** Run Phase 6D dual-gate checks (`serving_hash`, `alnum_norm`, `token_cosine >= 0.95 AND word_jaccard >= 0.75`) against **both** local EMSCAD (`11,005`+) and any future training snapshots before freezing benchmark records.
5. **Privacy & licensing:** Strip all emails/phones/handles/wallets/names before storage; never scrape BBB or other ToS-prohibited sources; obtain explicit user opt-in consent before ever repurposing first-party reports.
6. **Synthetic separation:** Synthetic Phase 6B/6F suites remain strictly tagged `synthetic_diagnostic` and **never** count as real-world evidence.

---

## 6. Limitations & Recommended Next Steps

- **Key limitation:** Publicly downloadable, permissively licensed, *modern* (2023–2026) real-world job-scam datasets **paired with verified genuine postings** remain scarce — most public datasets on Kaggle/Hugging Face repackage `2012–2014` EMSCAD or rely on synthetic generation.
- **Recommended next steps (awaiting approval before any download/action):**
  1. **Academic outreach:** Draft an inquiry to the *Anansi* authors (`arXiv:2602.24223`) asking whether an anonymized, research-licensed subset is available.
  2. **First-party governance (highest long-term value):** Design explicit opt-in consent, PII redaction, and `verified_legitimate` vs. `inconclusive` admin triage subtypes so future JobShield AI reports can safely seed a real-world benchmark (and eventually V2/V3 training).
  3. **Optional variance check:** Only if desired, obtain the official full `17,880`-row EMSCAD CSV manually and audit the extra `~5,880` rows offline with dual-gate deduplication (understanding it does **not** fix modern scam coverage).

---

## 7. Safety & Preservation Confirmation

- **No datasets downloaded** and **no websites scraped.**
- **No user reports accessed** and **no PII stored.**
- **No existing datasets, benchmarks, scripts, or production files modified** — only `backend/ml/reports/phase6i1_dataset_discovery_report.md` and `backend/ml/reports/phase6i1_dataset_discovery_report.json` were created.
- **V1 model artifacts & CSV untouched** (verified via `Get-Item` timestamps `2026-12-29`).
- **No Git commits or pushes performed.**
