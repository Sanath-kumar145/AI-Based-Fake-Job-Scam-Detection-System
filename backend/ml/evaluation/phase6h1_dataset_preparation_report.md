# JobShield AI — Phase 6H-1: V2 Training Dataset Preparation Report

> **Generated:** `2026-12-30T09:21:13.202870+00:00`  
> **Candidate Dataset Version:** `emscad-v2-cand-1.0.0`  
> **Source CSV SHA-256 (verified unchanged):** `BFF4A764D6817A1051A3C46F38DE6AB4050CC41DDAFA6D6EE08022392A8D8375`  
> **Scope:** Isolated dataset preparation, validation, and split generation only. **No model was trained**, and **no V1 production files, artifacts, thresholds, or weights were modified.**

---

## 1. Available vs. Unavailable Data

- **Available locally:** `backend/ml/dataset/job_postings_train.csv` (`12000` raw rows, `18` columns, `11005` retained after exact `full_hash` deduplication).
- **Excluded/Unavailable:**
  - Remaining `~5,880` EMSCAD rows: **not available locally** (not fabricated or downloaded).
  - External datasets (`difraud`, `agnialf`, Kaggle Synthetic NLP): **not downloaded or merged** (per Phase 6F audit).
  - User-submitted MongoDB `reports`: **not accessed or exported**.
  - Phase 6B & Phase 6F synthetic benchmarks: **strictly excluded from training** (`0` overlap verified).
  - `telecommuting`, `has_company_logo`, `has_questions`, and `id`: excluded from model features (`id` retained solely as provenance `source_row_id`).
- **Exact duplicates removed:** `995` `full_hash` duplicates (`keep='first'`).
- **Empty/unusable rows removed:** `0`.
- **Conflicting `full_hash` rows removed:** `0`.

---

## 2. Leakage-Resistant Dual-Gate Grouping

- **Total groups:** `9393` (`762` multi-row; top 10 sizes: `[50, 39, 25, 24, 20, 16, 16, 15, 15, 14]`).
- **Exact merges:** `serving_hash=141`, `alnum_norm=115`.
- **Dual-gate similarity:** `token_cosine(1,2) >= 0.95` AND `word_jaccard >= 0.75` (`1356` merges applied, `0` rejected by Jaccard gate).
- **Chaining safeguard (`MAX_GROUP_SIZE=50`):** **`1326` edges blocked** to prevent mega-clusters (`0` groups `> 50`). Remaining limitation: split siblings inside the largest recurring template cluster (`~94` rows uncapped) could still span folds.
- **Conflicting-label groups preserved (flagged, NOT dropped):** **`3`** (`14` rows flagged `label_conflict_flag=True`).

---

## 3. Reproducible Group-Aware Split (`StratifiedGroupKFold`, `seed=42`)

| Split | Rows | % Dataset | Genuine (`0`) | Fraudulent (`1`) | Fraud % | Unique Dual-Gate Groups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `train` | 7861 | 71.43% | 7504 | 357 | 4.54% | 6711 |
| `validation` | 1572 | 14.28% | 1501 | 71 | 4.52% | 1341 |
| `test` | 1572 | 14.28% | 1500 | 72 | 4.58% | 1341 |

- **Zero cross-split overlap verified:** `dual_gate_group_id=0`, `serving_hash=0`, `full_hash=0`.
- **Synthetic benchmark overlap:** `phase6b=0`, `phase6f=0`.

---

## 4. Isolated Artifacts Produced (Local Datasets Are Gitignored)

- Candidate dataset CSV: `ml\dataset\job_postings_v2_candidate_v1.0.0.csv` (`sha256=5FB3712034BC7870B448D5CCB80462FC20DD00150F8FF5A66E53C7889B5AAB35`)
- Split metadata JSON: `ml\dataset\v2_candidate_splits_v1.0.0.json` (`sha256=9E83FBC4926941F7D2A3D4604097177F2008685267A005CBF44C713F1A9A6AAC`)

---

## 5. Limitations & Readiness Verdict

- **Ready for experimental V2 architecture & calibration training?** **Yes** — strictly for validating a leakage-free, Platt-calibrated (`B_lr_balanced_sigmoid`) V2 training pipeline and rollback workflow in shadow mode.
- **Does this dataset solve modern real-world scam detection?** **No.** It contains the exact same `2012–2014` EMSCAD listings (`0` Telegram scams, `0` crypto/USDT/gift-card/zelle scams, `0` WhatsApp scams, no `company_name`, URL, or email metadata). Real-world modern recall requires future privacy-safe first-party feedback and/or audited external modern datasets.
- **Preprocessing fit invariant:** No TF-IDF vectorizer, scaler, or calibrator was saved or fitted on validation/test rows; any future V2 training script must fit all transformations strictly inside `split == 'train'` (and inner CV folds for calibration).
