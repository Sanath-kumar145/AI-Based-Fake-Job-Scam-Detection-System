r"""Phase 6J-7 — Shadow Evaluation Performance & Reliability Benchmark.

Measures separately (strictly offline, zero production impact):
  - Model-loading time (isolated from inference latency).
  - V1, V2 raw, and V2 calibrated prediction-only latency (`p50`, `p95`, `max`).
  - Top-contributing-term extraction latency (`use_cache=False` vs `use_cache=True`).
  - Total shadow evaluation latency (with explanations disabled vs. enabled).
  - Cache hit/miss behavior and estimated UTF-8 memory usage.
  - 3x repeated-run reproducibility verification.

Stores outputs strictly under `backend/ml/artifacts/phase6j7/` (gitignored) and
reports under `backend/ml/reports/`.

Run from backend/:
    .\venv\Scripts\python.exe -m ml.evaluation.shadow_performance
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib

from ml.evaluation.evaluation_harness import PHASE6B_CASES_PATH, PHASE6F_CASES_PATH
from ml.evaluation.shadow_explanations import (
    clear_feature_name_cache,
    get_feature_name_cache_stats,
)
from ml.evaluation.shadow_model_config import (
    load_shadow_model_config,
    load_validated_shadow_model,
)
from ml.evaluation.shadow_runner import (
    V1_META_PATH,
    V1_MODEL_PATH,
    V2_RAW_META_PATH,
    V2_SIG_META_PATH,
    run_shadow_comparison,
)
from ml.training.train import ARTIFACTS_DIR

PHASE6J7_ARTIFACTS_DIR = ARTIFACTS_DIR / "phase6j7"
RAW_OUTPUT_PATH = PHASE6J7_ARTIFACTS_DIR / "shadow_performance_phase6j7.json"
REPORT_JSON_PATH = Path(__file__).resolve().parent.parent / "reports" / "phase6j7_shadow_performance_report.json"
REPORT_MD_PATH = Path(__file__).resolve().parent.parent / "reports" / "phase6j7_shadow_performance_report.md"


def _assert_phase6j7_path(target: Path) -> None:
    resolved = target.resolve()
    if PHASE6J7_ARTIFACTS_DIR.resolve() not in resolved.parents:
        raise RuntimeError(f"Refusing to write outside phase6j7/: {resolved}")


def _verify_reproducibility(runs: list[dict[str, Any]]) -> dict[str, Any]:
    ref = runs[0]
    identical = True
    diffs: list[str] = []
    for idx, cur in enumerate(runs[1:], start=2):
        if cur["v1_metadata"] != ref["v1_metadata"] or cur["v2_metadata"] != ref["v2_metadata"]:
            identical = False
            diffs.append(f"run {idx}: metadata mismatch")
            continue
        if len(cur["case_comparisons"]) != len(ref["case_comparisons"]):
            identical = False
            diffs.append(f"run {idx}: case count mismatch")
            continue
        for c_ref, c_cur in zip(ref["case_comparisons"], cur["case_comparisons"]):
            if c_ref["v1_production_reference"] != c_cur["v1_production_reference"]:
                identical = False
                diffs.append(f"run {idx} {c_ref['id']}: v1 output mismatch")
                break
            if c_ref["v2_experimental_shadow"] != c_cur["v2_experimental_shadow"]:
                identical = False
                diffs.append(f"run {idx} {c_ref['id']}: v2 output mismatch")
                break
    return {"runs_checked": len(runs), "all_identical": identical, "tolerance": 0.0, "diffs": diffs}


def _render_md(report: dict[str, Any]) -> str:
    b = report["benchmarks"]
    lt = report["model_loading_ms"]
    cs = report["cache_stats_after_cached_runs"]
    lines = [
        "# Phase 6J-7 — Shadow Evaluation Performance & Reliability Report",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        "- **Mode:** Offline optimization only — zero live shadow deployment, zero production changes, zero model activation.",
        f"- **3× Repeated-Run Reproducibility (`tol=0.0`):** `6B={report['reproducibility']['phase6b_vs_v2_sigmoid']['all_identical']}`, `6F={report['reproducibility']['phase6f_vs_v2_sigmoid']['all_identical']}`",
        "",
        "---",
        "",
        "## 1. Optimization Approach",
        "",
        "- Added thread-safe, immutable (`writeable=False`), per-`TfidfVectorizer`-instance feature-name caching via `weakref.WeakKeyDictionary` inside `shadow_explanations.py`.",
        "- Separated prediction-only latency from explanation extraction latency inside `shadow_runner.py` and isolated explanation errors so they never drop valid V2 predictions.",
        "- Distinct models never share cache entries; garbage-collected estimators automatically free cached arrays.",
        "",
        "---",
        "",
        "## 2. Model Loading Time (Measured Separately from Inference)",
        "",
        f"- V1 serving (`serving_aligned_pipeline.joblib`): `{lt['v1_serving_ms']:.1f} ms`",
        f"- V2 raw shadow (`v2_shadow_raw_lr_v1.0.0.joblib` + SHA-256): `{lt['v2_raw_ms']:.1f} ms`",
        f"- V2 sigmoid shadow (`v2_shadow_sigmoid_lr_v1.0.0.joblib` + SHA-256): `{lt['v2_sigmoid_ms']:.1f} ms`",
        "",
        "---",
        "",
        "## 3. Before vs. After Latency (`p50 / p95 / max ms`, Phase 6B `n=39`, `33` ML-eligible)",
        "",
        "| Mode (`phase6b_vs_v2_sigmoid`) | V1 Pred | V2 Pred | V2 Expl | Total Eval |",
        "|---|---:|---:|---:|---:|",
    ]
    for label, key in (
        ("No explanations", "6b_sig_no_expl"),
        ("Uncached explanations (6J-6 baseline)", "6b_sig_uncached"),
        ("Cached explanations (6J-7 optimized)", "6b_sig_cached"),
        ("No explanations (raw)", "6b_raw_no_expl"),
        ("Cached explanations (raw)", "6b_raw_cached"),
    ):
        s = b[key]["summary"]
        v1p = s["v1_prediction_latency_ms"]
        v2p = s["v2_prediction_latency_ms"]
        v2e = s["v2_explanation_latency_ms"]
        tot = s["total_shadow_eval_latency_ms"]
        lines.append(
            f"| {label} | `{v1p['p50_ms']:.2f} / {v1p['p95_ms']:.2f} / {v1p['max_ms']:.2f}` | "
            f"`{v2p['p50_ms']:.2f} / {v2p['p95_ms']:.2f} / {v2p['max_ms']:.2f}` | "
            f"`{v2e['p50_ms']:.2f} / {v2e['p95_ms']:.2f} / {v2e['max_ms']:.2f}` | "
            f"`{tot['p50_ms']:.2f} / {tot['p95_ms']:.2f} / {tot['max_ms']:.2f}` |"
        )

    unc_e = b["6b_sig_uncached"]["summary"]["v2_explanation_latency_ms"]["p50_ms"]
    cac_e = b["6b_sig_cached"]["summary"]["v2_explanation_latency_ms"]["p50_ms"]
    speedup = round(unc_e / cac_e, 2) if cac_e > 0 else 0.0
    lines.extend(
        [
            "",
            f"- **Measured V2 calibrated explanation speedup (p50):** **`{speedup}×`** (`{unc_e:.2f} ms → {cac_e:.2f} ms`).",
            "",
            "---",
            "",
            "## 4. Cache Behavior & Memory Footprint",
            "",
            f"- **Hits:** `{cs['hits']}` | **Misses:** `{cs['misses']}` | **Active entries (vectorizer instances):** `{cs['entries']}` | **Estimated UTF-8 memory:** `{cs['estimated_bytes']:,}` bytes (`{cs['estimated_bytes'] / (1024 * 1024):.2f} MB`).",
            "",
            "---",
            "",
            "## 5. Remaining Performance Limitations",
            "",
            "- Sparse `tfidf.transform([text])` still runs once per inner calibrated estimator (`4×` per call on `CalibratedClassifierCV`).",
            "- Process-local `WeakKeyDictionary` warms lazily per worker; first request on each inner estimator incurs one cache miss.",
            "- Live shadow deployment remains disabled pending independent modern real-world data (Phase 6I-7 `READY_FOR_RESEARCH_ONLY`).",
            "",
        ]
    )
    return "\n".join(lines)


def run_shadow_performance_benchmark() -> dict[str, Any]:
    _assert_phase6j7_path(RAW_OUTPUT_PATH)

    # 1. Measure model loading strictly separately
    t0 = time.perf_counter()
    v1_meta = json.loads(V1_META_PATH.read_text(encoding="utf-8"))
    v1_model = joblib.load(V1_MODEL_PATH)
    v1_version = str(v1_meta["model_version"])
    v1_load_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    t1 = time.perf_counter()
    raw_cfg = load_shadow_model_config(V2_RAW_META_PATH)
    raw_model = load_validated_shadow_model(raw_cfg)
    v2_raw_load_ms = round((time.perf_counter() - t1) * 1000.0, 2)

    t2 = time.perf_counter()
    sig_cfg = load_shadow_model_config(V2_SIG_META_PATH)
    sig_model = load_validated_shadow_model(sig_cfg)
    v2_sig_load_ms = round((time.perf_counter() - t2) * 1000.0, 2)

    cases_6b = json.loads(PHASE6B_CASES_PATH.read_text(encoding="utf-8"))["cases"]
    cases_6f = json.loads(PHASE6F_CASES_PATH.read_text(encoding="utf-8"))["cases"]

    # Warm-up single prediction (excluded from timed runs)
    _ = run_shadow_comparison(
        cases_6b[:1], suite_name="warmup", v1_model=v1_model, v1_version=v1_version, v2_config=sig_cfg, v2_model=sig_model, include_explanations=False
    )

    clear_feature_name_cache()
    benchmarks: dict[str, dict[str, Any]] = {
        "6b_sig_no_expl": run_shadow_comparison(
            cases_6b, suite_name="phase6b_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=sig_cfg, v2_model=sig_model, include_explanations=False
        ),
        "6b_raw_no_expl": run_shadow_comparison(
            cases_6b, suite_name="phase6b_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=raw_cfg, v2_model=raw_model, include_explanations=False
        ),
        "6b_sig_uncached": run_shadow_comparison(
            cases_6b, suite_name="phase6b_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=sig_cfg, v2_model=sig_model, include_explanations=True, use_explanation_cache=False
        ),
    }

    # Now benchmark cached runs (starting clean to observe exact misses + hits)
    clear_feature_name_cache()
    sig_cached_run_1 = run_shadow_comparison(
        cases_6b, suite_name="phase6b_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=sig_cfg, v2_model=sig_model, include_explanations=True, use_explanation_cache=True
    )
    sig_cached_run_2 = run_shadow_comparison(
        cases_6b, suite_name="phase6b_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=sig_cfg, v2_model=sig_model, include_explanations=True, use_explanation_cache=True
    )
    sig_cached_run_3 = run_shadow_comparison(
        cases_6b, suite_name="phase6b_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=sig_cfg, v2_model=sig_model, include_explanations=True, use_explanation_cache=True
    )
    benchmarks["6b_sig_cached"] = sig_cached_run_2
    benchmarks["6b_raw_cached"] = run_shadow_comparison(
        cases_6b, suite_name="phase6b_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=raw_cfg, v2_model=raw_model, include_explanations=True, use_explanation_cache=True
    )

    f6_runs = [
        run_shadow_comparison(
            cases_6f, suite_name="phase6f_modern_synthetic", v1_model=v1_model, v1_version=v1_version, v2_config=sig_cfg, v2_model=sig_model, include_explanations=True, use_explanation_cache=True
        )
        for _ in range(3)
    ]
    benchmarks["6f_sig_cached"] = f6_runs[1]
    cache_stats = get_feature_name_cache_stats()

    repro_6b = _verify_reproducibility([benchmarks["6b_sig_uncached"], sig_cached_run_1, sig_cached_run_2, sig_cached_run_3])
    repro_6f = _verify_reproducibility(f6_runs)

    report: dict[str, Any] = {
        "milestone": "Phase 6J-7",
        "title": "Shadow Evaluation Performance & Reliability Optimization",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "experimental": True,
        "affects_production": False,
        "writes_to_database": False,
        "production_unchanged": True,
        "v2_activated": False,
        "model_loading_ms": {
            "v1_serving_ms": v1_load_ms,
            "v2_raw_ms": v2_raw_load_ms,
            "v2_sigmoid_ms": v2_sig_load_ms,
        },
        "cache_stats_after_cached_runs": cache_stats,
        "reproducibility": {
            "phase6b_vs_v2_sigmoid": repro_6b,
            "phase6f_vs_v2_sigmoid": repro_6f,
        },
        "benchmarks": {
            k: {"summary": v["summary"], "include_explanations": v["include_explanations"], "use_explanation_cache": v["use_explanation_cache"]}
            for k, v in benchmarks.items()
        },
    }

    PHASE6J7_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    RAW_OUTPUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    REPORT_MD_PATH.write_text(_render_md(report), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = run_shadow_performance_benchmark()
    cs = out["cache_stats_after_cached_runs"]
    print(
        f"Phase 6J-7 complete | repro_6b={out['reproducibility']['phase6b_vs_v2_sigmoid']['all_identical']} "
        f"| repro_6f={out['reproducibility']['phase6f_vs_v2_sigmoid']['all_identical']} "
        f"| hits={cs['hits']} misses={cs['misses']}"
    )
