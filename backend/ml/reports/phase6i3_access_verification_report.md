# JobShield AI — Phase 6I-3: Independent Dataset Access & Verification Report

> **Generated:** `2026-12-30`  
> **Status:** Read-only access & verification audit. **Zero datasets were downloaded, zero websites were scraped, zero authors were contacted automatically, zero user reports or PII were accessed, and zero production files or V1/V2 artifacts were modified.**

---

## 1. Primary Lead Verification — *Anansi* (`arXiv:2602.24223`)

| Attribute | Verified Detail | Status / Caveat |
| --- | --- | --- |
| **Title** | *Anansi: Scalable Characterization of Message-Based Job Scams* | Verified |
| **Authors & Affiliation** | Abisheka Pitumpe & Amir Rahmati (Stony Brook University) | Verified |
| **Publication Details** | arXiv preprint `arXiv:2602.24223 [cs.CR]`, `DOI: 10.48550/arXiv.2602.24223`, February `2026` | Verified |
| **Official URL** | `https://arxiv.org/abs/2602.24223` | Verified |
| **Official Dataset / Code Repo** | **UNKNOWN** — no verified public dataset download URL or GitHub repo in core arXiv metadata | Do **not** assume public release |
| **Public Download vs. Request** | **UNKNOWN** (not publicly downloadable via verified link; academic abuse-measurement data commonly requires author request) | Do **not** infer access from paper |
| **Manuscript License** | `CC BY 4.0` *(covers paper text only)* | Does **NOT** cover raw scam logs |
| **Dataset License & Reuse Terms** | **UNKNOWN** | Must be explicitly confirmed in writing |
| **Content (Text vs. Metadata)** | Paper describes `> 29,000` scam messages and `> 1,900` scammer interactions (SMS/WhatsApp/Telegram) + infrastructure indicators; exact released fields: **UNKNOWN** | Message-based chats differ from job-board postings |
| **PII Redaction Status** | **UNKNOWN** (active scammer phones/handles/crypto wallets carry high risk if unredacted) | Requires verified redaction before storage |
| **Label & Category Docs** | Paper focuses on task-scam workflows; genuine-class pairing and released label schema: **UNKNOWN** | Scams-only data lacks paired genuine ads |
| **Suitability for Job-Posting Eval** | Partial (strong for modern messaging-app task scams, **not** standalone full job-posting benchmark without genuine counterparts) | Requires schema mapping & genuine pairing |
| **Acquisition Decision** | **`REQUEST_PERMISSION`** | Contact authors manually only after review |

---

## 2. Alternative Independent Sources (Non-EMSCAD Only)

*(Previously rejected EMSCAD derivatives — `DIFrauD`, `GDD`, and `gplsi/fake_job_postings_balanced_va` — are not repeated here; no new evidence exists.)*

| Candidate Source | Publisher & Provenance | Collection Period | Access & License Verification | Label Quality / PII / EMSCAD Overlap | Acquisition Decision |
| --- | --- | --- | --- | --- | --- |
| **`agnialf/Internship-Job-Scam-Dataset`** (`internship_job_scam_dataset.csv`, ~`2.34 MB`) | Hugging Face user `agnialf` (Agnia Lastika Fauziyah); real-vs-synthetic origin: **UNKNOWN** | **UNKNOWN** | Publicly listed file; displayed license `Apache 2.0` *(underlying record rights: **UNKNOWN**)* | Annotation rubric: **UNKNOWN**; PII status: **UNKNOWN**; EMSCAD overlap/derivation: **UNKNOWN** | **`UNKNOWN`** *(cannot treat as verified independent evidence until provenance, EMSCAD overlap & PII are audited)* |
| **BBB Scam Tracker (Employment Scams)** | BBB Institute for Marketplace Trust (`https://www.bbb.org/scamtracker`) | Ongoing | **No open bulk download.** Website Terms of Use **prohibit automated scraping/data mining.** Institutional inquiries: `Institute@iabbb.org` | Self-reported consumer complaints; high PII risk; zero EMSCAD overlap | **`REQUEST_PERMISSION`** *(institutional partnership only; scraping strictly forbidden)* |
| **FTC Consumer Sentinel Network** | U.S. Federal Trade Commission (`ftc.gov/exploredata` for public aggregates only) | Ongoing | **Raw database restricted exclusively to law enforcement** (academic/non-government researchers do **not** qualify) | Individual complaints protected/PII-sensitive; no paired genuine postings; zero EMSCAD overlap | **`RESTRICTED`** *(public Data Book usable only for macro citations, never ML eval records)* |
| **Kaggle *Fake vs Real Job Postings (Synthetic NLP)*** (`3,000` rows) | Kaggle *(canonical owner URL: **UNKNOWN**)* | **UNKNOWN** | Listed `MIT` *(synthetic generation; verify exact card)* | Synthetic labels (circularity risk); low PII expected; zero EMSCAD overlap | **`REJECTED`** *(as independently sourced real-world evidence; diagnostic only)* |

---

## 3. Permission Scope Required (Before Any `REQUEST_PERMISSION` Acquisition)

When contacting *Anansi* authors or BBB Institute for Marketplace Trust manually (after your approval), written permission must explicitly cover:
1. **Research use:** Academic/product R&D evaluation of recruitment-scam detection models.
2. **Local storage:** Secure, access-restricted offline storage (never committed to Git or redistributed).
3. **Evaluation:** Running automated detectors against the dataset as a held-out benchmark (and stating whether training is permitted or forbidden).
4. **Derived statistics:** Computing and reporting aggregated metrics (`Precision`, `Recall`, `F1`, `PR-AUC`, `ECE`, confusion matrices, category breakdowns).
5. **Publication / sharing:** Whether anonymized findings, aggregate tables, or error summaries may be shared in project reports/presentations without disclosing raw records or PII.

---

## 4. Acquisition Manifest Template

Created [independent_dataset_acquisition_manifest_template.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/dataset/independent_dataset_acquisition_manifest_template.json) with **blank/`UNKNOWN` placeholders only** (zero invented records or fake checksums). *(Note: `backend/ml/dataset/` is gitignored by project rules so future dataset manifests stay local alongside datasets.)*

---

## 5. Verdict & Recommended Next Steps

- **Current independent-dataset status:** **No verified, permission-cleared, independent modern real-world dataset is currently ready for download or evaluation.**
  - Sources requiring permission: **`Anansi` (`REQUEST_PERMISSION`)** and **BBB Scam Tracker (`REQUEST_PERMISSION` / institutional only)**.
  - Restricted: **FTC Consumer Sentinel (`RESTRICTED`)**.
  - Unverified: **`agnialf/Internship-Job-Scam-Dataset` (`UNKNOWN`)**.
  - Rejected as real-world evidence: **Kaggle Synthetic NLP (`REJECTED`)**.
- **Recommended next step (privacy-safe, permission-based first-party strategy — design only, do NOT collect yet):**
  1. **User opt-in consent:** Add an explicit opt-in toggle/disclosure before repurposing any future user-submitted posting or report for anonymized evaluation/ML improvement.
  2. **Triage refinement:** Separate `Dismissed` admin verdicts into `verified_legitimate` vs. `inconclusive` so only verified examples enter future benchmarks.
  3. **Offline redaction + Phase 6I-2 QC gate:** Strip all emails/phones/handles/wallets/names/IDs, require dual review with concrete `label_evidence`, and run `independent_benchmark_qc.py` against EMSCAD before freezing any independent benchmark batch.
  4. *(Optional, manual)* Submit a written academic inquiry to the *Anansi* authors using the 5-point permission scope in Section 3.

---

## 6. Files Created, Validation & Preservation Confirmation

- **Created:**
  - [phase6i3_access_verification_report.md](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/reports/phase6i3_access_verification_report.md)
  - [phase6i3_access_verification_report.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/reports/phase6i3_access_verification_report.json)
  - [independent_dataset_acquisition_manifest_template.json](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/ml/dataset/independent_dataset_acquisition_manifest_template.json)
- **Preservation confirmed:** Zero downloads, zero scraping, zero automated outreach, zero real user report/PII access, zero edits to production code, V1/V2 artifacts, original CSV, or existing benchmarks, and zero Git commits/pushes.
