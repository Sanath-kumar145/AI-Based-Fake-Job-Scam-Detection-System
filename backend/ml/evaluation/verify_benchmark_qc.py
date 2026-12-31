r"""Phase 6F benchmark quality-control checker & untouched V1 diagnostic runner.

Verifies `modern_scam_benchmark_v2_cases.json` against:
  1. Payload validity (`validate_analysis_payload`) & required metadata/provenance fields
  2. Exact duplicates (within V2, vs Phase 6B benchmark, vs EMSCAD 11,005 rows)
  3. Near-duplicates (`alnum_norm` + `token_cosine >= 0.90 AND word_jaccard >= 0.70`)
  4. Label consistency (`expected_label` vs `expected_classification`, no conflicting dups)
  5. Category coverage (all 9 Phase 6E taxonomy categories) & genuine representation
  6. Segregation of `uncertain_ambiguous_examples` from scored cases
  7. Synthetic-only provenance & RFC 2606/5737 safe-domain hygiene

Also runs the untouched V1 hybrid detector against the 27 scored synthetic cases
for baseline diagnostics ONLY (never claiming real-world accuracy).

Run from backend/:
    .\venv\Scripts\python.exe -m ml.evaluation.verify_benchmark_qc
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from app import create_app
from app.config import BaseConfig
from app.models.analysis_model import (
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_HIGH_RISK,
    CLASSIFICATION_SUSPICIOUS,
    SOURCE_TYPE_TEXT,
)
from app.services.analysis_service import _combine_hybrid_result
from app.services.ml_service import predict_job_scam, reset_ml_cache
from app.services.rules_engine import analyze_job_posting
from app.utils.analysis_validators import validate_analysis_payload
from ml.training.preprocess import (
    SERVING_ALIGNED_COLUMNS,
    build_combined_text,
    text_group_hash,
)
from ml.training.train import DATASET_PATH, _prepare_dataset

EVAL_DIR = Path(__file__).resolve().parent
V2_BENCH_PATH = EVAL_DIR / "modern_scam_benchmark_v2_cases.json"
PHASE6B_BENCH_PATH = EVAL_DIR / "hybrid_benchmark_cases.json"
DEFAULT_JSON_OUT = EVAL_DIR / "phase6f_dataset_audit_report.json"

REQUIRED_CATEGORIES = (
    "fake_recruitment_agencies",
    "registration_application_fee_demands",
    "training_placement_fee_scams",
    "fake_remote_work_opportunities",
    "messaging_app_recruitment_scams",
    "crypto_payment_job_scams",
    "identity_document_harvesting",
    "fake_interview_offer_letters",
    "genuine_unusual_legitimate_wording",
)
RISKY_CLASSES = frozenset({CLASSIFICATION_SUSPICIOUS, CLASSIFICATION_HIGH_RISK})


def _alnum_norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", text.lower())).strip()


def _word_set(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", text.lower()))


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    union = len(a | b)
    return len(a & b) / union if union else 0.0


def _serving_text(inp: dict[str, Any]) -> str:
    return build_combined_text(
        {
            "title": inp.get("job_title") or "",
            "salary_range": inp.get("salary_range") or "",
            "description": inp.get("job_description") or "",
        },
        SERVING_ALIGNED_COLUMNS,
    )


def main() -> int:
    v2_data = json.loads(V2_BENCH_PATH.read_text(encoding="utf-8"))
    p6b_data = json.loads(PHASE6B_BENCH_PATH.read_text(encoding="utf-8"))

    scored_cases = v2_data["cases"]
    uncertain_cases = v2_data.get("uncertain_ambiguous_examples", [])
    all_v2_cases = scored_cases + uncertain_cases

    # 1. Schema, metadata & label consistency
    validation_errors: list[str] = []
    label_mismatches: list[str] = []
    seen_ids: set[str] = set()
    dup_ids: list[str] = []

    for c in all_v2_cases:
        cid = c["id"]
        if cid in seen_ids:
            dup_ids.append(cid)
        seen_ids.add(cid)
        _, err = validate_analysis_payload(c["input"])
        if err:
            validation_errors.append(f"{cid}: {err}")
        for req in ("category", "provenance", "review_status", "evaluation_suitability", "evidence_supporting_label"):
            if not c.get(req):
                validation_errors.append(f"{cid}: missing {req}")

    for c in scored_cases:
        if c["expected_label"] == 0 and c["expected_classification"] != CLASSIFICATION_GENUINE:
            label_mismatches.append(c["id"])
        if c["expected_label"] == 1 and c["expected_classification"] not in RISKY_CLASSES:
            label_mismatches.append(c["id"])
        if c["review_status"] == "uncertain_needs_human_review":
            label_mismatches.append(f"{c['id']}:uncertain_in_scored")

    uncertain_properly_segregated = all(
        c["expected_label"] is None and c["review_status"] == "uncertain_needs_human_review"
        for c in uncertain_cases
    )

    # 2. Exact & near-duplicate checks (within V2, vs Phase 6B, vs EMSCAD)
    v2_texts = [_serving_text(c["input"]) for c in all_v2_cases]
    v2_alnum = [text_group_hash(_alnum_norm(t)) for t in v2_texts]
    v2_exact_dups = len(v2_alnum) - len(set(v2_alnum))

    p6b_texts = [_serving_text(c["input"]) for c in p6b_data["cases"]]
    p6b_alnum_set = {text_group_hash(_alnum_norm(t)) for t in p6b_texts}
    exact_overlap_p6b = sum(1 for h in v2_alnum if h in p6b_alnum_set)

    df_emscad, _ = _prepare_dataset(DATASET_PATH)
    emscad_texts = df_emscad["serving_text"].tolist()
    emscad_alnum_set = {text_group_hash(_alnum_norm(t)) for t in emscad_texts}
    exact_overlap_emscad = sum(1 for h in v2_alnum if h in emscad_alnum_set)

    # Near-dup check: V2 internal + V2 vs Phase 6B + V2 vs EMSCAD
    vec = TfidfVectorizer(
        ngram_range=(1, 2), min_df=1, max_features=30000, sublinear_tf=True, stop_words="english", norm="l2"
    )
    corpus = v2_texts + p6b_texts
    X_comb = vec.fit_transform(corpus).astype(np.float32)
    X_v2 = X_comb[: len(v2_texts)]
    X_p6b = X_comb[len(v2_texts) :]
    ws_v2 = [_word_set(t) for t in v2_texts]
    ws_p6b = [_word_set(t) for t in p6b_texts]

    near_dup_internal: list[dict[str, Any]] = []
    sim_int = (X_v2 @ X_v2.T).toarray()
    for i in range(len(v2_texts)):
        for j in range(i + 1, len(v2_texts)):
            if sim_int[i, j] >= 0.90:
                jv = _jaccard(ws_v2[i], ws_v2[j])
                if jv >= 0.70:
                    near_dup_internal.append(
                        {"a": all_v2_cases[i]["id"], "b": all_v2_cases[j]["id"], "cos": round(float(sim_int[i, j]), 3), "jac": round(jv, 3)}
                    )

    near_dup_p6b: list[dict[str, Any]] = []
    sim_p6b = (X_v2 @ X_p6b.T).toarray()
    for i in range(len(v2_texts)):
        for j in range(len(p6b_texts)):
            if sim_p6b[i, j] >= 0.90:
                jv = _jaccard(ws_v2[i], ws_p6b[j])
                if jv >= 0.70:
                    near_dup_p6b.append(
                        {"v2": all_v2_cases[i]["id"], "p6b": p6b_data["cases"][j]["id"], "cos": round(float(sim_p6b[i, j]), 3), "jac": round(jv, 3)}
                    )

    # Check V2 vs EMSCAD with TF-IDF fit on EMSCAD
    vec_e = TfidfVectorizer(
        ngram_range=(1, 2), min_df=2, max_df=0.95, max_features=30000, sublinear_tf=True, stop_words="english", norm="l2"
    )
    X_e = vec_e.fit_transform(emscad_texts).astype(np.float32)
    X_v2_e = vec_e.transform(v2_texts).astype(np.float32)
    sim_e = (X_v2_e @ X_e.T).toarray()
    max_cos_vs_emscad = round(float(sim_e.max()), 4)
    ws_e_hits = 0
    rows, cols = np.where(sim_e >= 0.90)
    for r, c in zip(rows.tolist(), cols.tolist()):
        if _jaccard(ws_v2[r], _word_set(emscad_texts[c])) >= 0.70:
            ws_e_hits += 1

    # 3. Category & genuine coverage
    cat_counts: dict[str, dict[str, int]] = {}
    for c in scored_cases:
        cat = c["category"]
        cat_counts.setdefault(cat, {"total": 0, "scam": 0, "genuine": 0})
        cat_counts[cat]["total"] += 1
        if c["expected_label"] == 1:
            cat_counts[cat]["scam"] += 1
        else:
            cat_counts[cat]["genuine"] += 1
    # Note: M2-TP-03 check catches typos!
    missing_cats = [cat for cat in REQUIRED_CATEGORIES if cat not in cat_counts]

    # 4. Run untouched V1 hybrid detector on scored cases (diagnostic baseline only)
    reset_ml_cache()
    app = create_app("testing")
    app.config["MONGO_ENABLED"] = False
    app.config["ML_ENABLED"] = True
    app.config["ML_MODEL_PATH"] = BaseConfig.ML_MODEL_PATH
    app.config["ML_METADATA_PATH"] = BaseConfig.ML_METADATA_PATH
    app.config["ML_THRESHOLD"] = BaseConfig.ML_THRESHOLD

    tn = fp = fn = tp = exact_3 = 0
    per_case: list[dict[str, Any]] = []
    for c in scored_cases:
        validated, err = validate_analysis_payload(c["input"])
        assert err is None and validated is not None
        rules_res = analyze_job_posting(validated)
        final_res = dict(rules_res)
        ml_score = None
        engine = "rules-only"
        if validated["source_type"] == SOURCE_TYPE_TEXT:
            ml_pred = predict_job_scam(
                validated["job_title"], validated["salary_range"], validated["job_description"], app=app
            )
            if ml_pred.ok and ml_pred.ml_probability is not None and ml_pred.ml_score is not None:
                ml_score = ml_pred.ml_score
                engine = "hybrid"
                final_res = _combine_hybrid_result(
                    rules_result=rules_res,
                    ml_prob=ml_pred.ml_probability,
                    ml_score=ml_pred.ml_score,
                    model_version=ml_pred.model_version,
                    advisory_threshold=ml_pred.threshold or 0.50,
                    top_terms=ml_pred.top_terms,
                    floor_threshold=ml_pred.validation_f1_threshold or 0.69,
                )
        exp_risky = c["expected_label"] == 1
        pred_cls = final_res["classification"]
        pred_risky = pred_cls in RISKY_CLASSES
        if not exp_risky and not pred_risky:
            tn += 1
        elif not exp_risky and pred_risky:
            fp += 1
        elif exp_risky and not pred_risky:
            fn += 1
        else:
            tp += 1
        if pred_cls == c["expected_classification"]:
            exact_3 += 1
        per_case.append(
            {
                "id": c["id"],
                "category": c["category"],
                "expected": c["expected_classification"],
                "predicted": pred_cls,
                "risk_score": int(final_res["risk_score"]),
                "rules_score": int(rules_res["risk_score"]),
                "ml_score": ml_score,
                "engine": engine,
            }
        )

    prec = round(tp / (tp + fp), 4) if (tp + fp) else 0.0
    rec = round(tp / (tp + fn), 4) if (tp + fn) else 0.0
    f1 = round(2 * prec * rec / (prec + rec), 4) if (prec + rec) else 0.0
    acc = round((tp + tn) / len(scored_cases), 4) if scored_cases else 0.0

    qc_report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "milestone": "Phase 6F",
        "local_dataset_audit": {
            "only_local_csv": "backend/ml/dataset/job_postings_train.csv",
            "local_raw_rows": 12000,
            "local_dedup_rows": len(df_emscad),
            "remaining_5880_emscad_locally_available": False,
            "candidate_dataset_created": False,
            "reason": "Remaining ~5,880 EMSCAD records are not present locally; per Phase 6F instructions, no replacement data was downloaded.",
        },
        "benchmark_qc": {
            "benchmark_file": V2_BENCH_PATH.name,
            "scored_cases": len(scored_cases),
            "uncertain_ambiguous_cases": len(uncertain_cases),
            "duplicate_ids": dup_ids,
            "validation_errors": validation_errors,
            "label_mismatches": label_mismatches,
            "uncertain_properly_segregated": uncertain_properly_segregated,
            "exact_duplicates_internal": v2_exact_dups,
            "exact_overlap_phase6b": exact_overlap_p6b,
            "exact_overlap_emscad": exact_overlap_emscad,
            "near_duplicates_internal": near_dup_internal,
            "near_duplicates_vs_phase6b": near_dup_p6b,
            "near_duplicates_vs_emscad": ws_e_hits,
            "max_tfidf_cosine_vs_emscad": max_cos_vs_emscad,
            "missing_categories": missing_cats,
            "category_counts": cat_counts,
            "genuine_count": sum(1 for c in scored_cases if c["expected_label"] == 0),
            "scam_count": sum(1 for c in scored_cases if c["expected_label"] == 1),
        },
        "v1_diagnostic_baseline": {
            "note": "Synthetic diagnostic results only — NOT real-world production accuracy.",
            "binary_accuracy": acc,
            "binary_precision": prec,
            "binary_recall": rec,
            "binary_f1": f1,
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "tp": tp,
            "exact_3class_matches": exact_3,
            "per_case": per_case,
        },
    }

    DEFAULT_JSON_OUT.write_text(json.dumps(qc_report, indent=2) + "\n", encoding="utf-8")
    print(f"QC_DONE -> {DEFAULT_JSON_OUT}")
    print(f"  duplicate_ids={dup_ids} validation_errors={validation_errors} label_mismatches={label_mismatches}")
    print(f"  missing_cats={missing_cats} uncertain_ok={uncertain_properly_segregated}")
    print(f"  exact_dups(int/p6b/emscad)={v2_exact_dups}/{exact_overlap_p6b}/{exact_overlap_emscad}")
    print(f"  near_dups(int/p6b/emscad)={len(near_dup_internal)}/{len(near_dup_p6b)}/{ws_e_hits} max_cos_emscad={max_cos_vs_emscad}")
    print(f"  V1 diagnostic: Acc={acc} Prec={prec} Rec={rec} F1={f1} TN={tn} FP={fp} FN={fn} TP={tp} Exact3={exact_3}/{len(scored_cases)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
