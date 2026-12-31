# Phase 6J-7 — Shadow Evaluation Performance & Reliability Report

- **Generated:** `2026-12-30T11:01:49.288098+00:00`
- **Mode:** Offline optimization only — zero live shadow deployment, zero production changes, zero model activation.
- **3× Repeated-Run Reproducibility (`tol=0.0`):** `6B=True`, `6F=True`

---

## 1. Optimization Approach

- Added thread-safe, immutable (`writeable=False`), per-`TfidfVectorizer`-instance feature-name caching via `weakref.WeakKeyDictionary` inside `shadow_explanations.py`.
- Separated prediction-only latency from explanation extraction latency inside `shadow_runner.py` and isolated explanation errors so they never drop valid V2 predictions.
- Distinct models never share cache entries; garbage-collected estimators automatically free cached arrays.

---

## 2. Model Loading Time (Measured Separately from Inference)

- V1 serving (`serving_aligned_pipeline.joblib`): `369.3 ms`
- V2 raw shadow (`v2_shadow_raw_lr_v1.0.0.joblib` + SHA-256): `475.0 ms`
- V2 sigmoid shadow (`v2_shadow_sigmoid_lr_v1.0.0.joblib` + SHA-256): `1823.2 ms`

---

## 3. Before vs. After Latency (`p50 / p95 / max ms`, Phase 6B `n=39`, `33` ML-eligible)

| Mode (`phase6b_vs_v2_sigmoid`) | V1 Pred | V2 Pred | V2 Expl | Total Eval |
|---|---:|---:|---:|---:|
| No explanations | `2.06 / 3.23 / 3.34` | `16.24 / 24.31 / 35.61` | `0.00 / 0.00 / 0.00` | `20.48 / 28.66 / 41.26` |
| Uncached explanations (6J-6 baseline) | `1.92 / 3.02 / 4.31` | `12.56 / 20.26 / 29.13` | `176.70 / 277.65 / 294.67` | `228.92 / 385.71 / 509.77` |
| Cached explanations (6J-7 optimized) | `1.17 / 1.87 / 1.96` | `9.62 / 11.90 / 13.13` | `3.48 / 5.45 / 5.70` | `16.74 / 21.63 / 24.74` |
| No explanations (raw) | `2.26 / 3.27 / 3.33` | `2.08 / 3.04 / 3.96` | `0.00 / 0.00 / 0.00` | `6.20 / 11.14 / 11.54` |
| Cached explanations (raw) | `1.26 / 2.05 / 2.16` | `1.21 / 2.19 / 2.38` | `0.90 / 1.54 / 41.37` | `6.50 / 8.98 / 47.04` |

- **Measured V2 calibrated explanation speedup (p50):** **`50.79×`** (`176.70 ms → 3.48 ms`).

---

## 4. Cache Behavior & Memory Footprint

- **Hits:** `945` | **Misses:** `6` | **Active entries (vectorizer instances):** `6` | **Estimated UTF-8 memory:** `3,798,439` bytes (`3.62 MB`).

---

## 5. Remaining Performance Limitations

- Sparse `tfidf.transform([text])` still runs once per inner calibrated estimator (`4×` per call on `CalibratedClassifierCV`).
- Process-local `WeakKeyDictionary` warms lazily per worker; first request on each inner estimator incurs one cache miss.
- Live shadow deployment remains disabled pending independent modern real-world data (Phase 6I-7 `READY_FOR_RESEARCH_ONLY`).
