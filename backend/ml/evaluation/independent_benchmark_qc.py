r"""Reusable quality-control framework for independent modern scam benchmarks.

Reuses existing project helpers (`ml.training.preprocess.text_group_hash` and
`ml.evaluation.evaluate_group_cv._alnum_norm`, `_word_set`, `_word_jaccard`)
without duplicating normalization or Jaccard implementations.

Does NOT load real user reports, does NOT download external datasets, and does
NOT invent or modify benchmark records.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from ml.evaluation.evaluate_group_cv import _alnum_norm, _word_jaccard, _word_set
from ml.evaluation.independent_benchmark_schema import (
    HUMAN_PRIVACY_REVIEW_CHECKLIST,
    RECOMMENDED_CATEGORIES,
    SCORABLE_BINARY_LABELS,
    UNKNOWN_VALUE,
    IndependentBenchmarkRecord,
    validate_benchmark_record,
)
from ml.training.preprocess import text_group_hash

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<![A-Za-z0-9])(?:\+?\d[\d\s\-().]{8,}\d)(?![A-Za-z0-9])")
_CRYPTO_WALLET_RE = re.compile(r"\b(?:0x[a-fA-F0-9]{40}|bc1[a-zA-Z0-9]{25,59}|T[A-Za-z1-9]{33})\b")
_NUMBERS_RE = re.compile(r"\d+(?:\.\d+)?")

# Polarity / meaning-flipping tokens guarded in conservative short-text matching
# so opposite-meaning pairs (e.g. "no fee" vs "a fee", "refundable" vs
# "nonrefundable", "fake" vs "real") are NEVER merged as duplicates.
_SHORT_TEXT_POLARITY_TOKENS = frozenset(
    {
        "no",
        "not",
        "never",
        "without",
        "dont",
        "wont",
        "cant",
        "cannot",
        "zero",
        "neither",
        "none",
        "non",
        "refundable",
        "nonrefundable",
        "fake",
        "real",
        "genuine",
        "scam",
        "fraud",
        "fraudulent",
        "legitimate",
        "official",
        "unofficial",
        "send",
        "receive",
        "pay",
        "prepay",
        "reimburse",
        "deposit",
        "stipend",
    }
)

PII_SCAN_LIMITATIONS = (
    "Regex scan covers email addresses, phone numbers, and crypto wallet addresses "
    "only and does NOT guarantee complete PII removal. Names, street addresses, social "
    "handles, and indirect identifiers require mandatory human privacy review."
)


@dataclass(frozen=True)
class ShortTextDupConfig:
    """Configurable, precision-oriented thresholds for short-message duplicate detection."""

    enabled: bool = True
    min_tokens: int = 5
    max_tokens: int = 40
    # Gate A: minor spelling edits (high sequence ratio, moderate char/token cosine)
    edit_char_cosine: float = 0.80
    edit_sequence_ratio: float = 0.94
    edit_token_cosine: float = 0.70
    # Gate B: reordered words/clauses (near-identical token & char bag)
    reorder_char_cosine: float = 0.92
    reorder_token_cosine: float = 0.95
    reorder_jaccard: float = 0.90
    # Gate C: small synonym/wording swap
    wording_char_cosine: float = 0.85
    wording_sequence_ratio: float = 0.90
    wording_token_cosine: float = 0.88
    wording_jaccard: float = 0.80
    # Conservative anti-false-positive guards
    require_matching_polarity_tokens: bool = True
    require_matching_numbers: bool = True


DEFAULT_SHORT_TEXT_DUP_CONFIG = ShortTextDupConfig()


def _detect_short_text_near_duplicate(
    text_a: str,
    text_b: str,
    cfg: ShortTextDupConfig,
) -> dict[str, Any] | None:
    """Return match metadata if two non-exact short messages satisfy a conservative gate."""
    if not cfg.enabled:
        return None
    na, nb = _alnum_norm(text_a), _alnum_norm(text_b)
    if not na or not nb or na == nb:
        return None

    toks_a = na.split()
    toks_b = nb.split()
    min_len = min(len(toks_a), len(toks_b))
    if min_len < cfg.min_tokens or min_len > cfg.max_tokens:
        return None

    ws_a, ws_b = _word_set(na), _word_set(nb)
    if cfg.require_matching_polarity_tokens and (
        (ws_a & _SHORT_TEXT_POLARITY_TOKENS) != (ws_b & _SHORT_TEXT_POLARITY_TOKENS)
    ):
        return None
    if cfg.require_matching_numbers and (
        sorted(_NUMBERS_RE.findall(na)) != sorted(_NUMBERS_RE.findall(nb))
    ):
        return None

    char_vec = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, use_idf=False, norm="l2"
    )
    tok_vec = TfidfVectorizer(
        ngram_range=(1, 1), token_pattern=r"[a-z0-9]+", sublinear_tf=False, use_idf=False, norm="l2"
    )
    xc = char_vec.fit_transform([na, nb])
    xt = tok_vec.fit_transform([na, nb])
    char_cos = float((xc[0] @ xc[1].T).toarray()[0, 0])
    tok_cos = float((xt[0] @ xt[1].T).toarray()[0, 0])
    seq_ratio = SequenceMatcher(None, na, nb).ratio()
    jac = _word_jaccard(ws_a, ws_b)

    gate: str | None = None
    if (
        char_cos >= cfg.reorder_char_cosine
        and tok_cos >= cfg.reorder_token_cosine
        and jac >= cfg.reorder_jaccard
    ):
        gate = "word_reorder"
    elif (
        char_cos >= cfg.edit_char_cosine
        and seq_ratio >= cfg.edit_sequence_ratio
        and tok_cos >= cfg.edit_token_cosine
    ):
        gate = "spelling_edit"
    elif (
        char_cos >= cfg.wording_char_cosine
        and seq_ratio >= cfg.wording_sequence_ratio
        and tok_cos >= cfg.wording_token_cosine
        and jac >= cfg.wording_jaccard
    ):
        gate = "small_wording_swap"

    if gate is None:
        return None

    return {
        "matched_gate": gate,
        "char_cosine": round(char_cos, 4),
        "sequence_ratio": round(seq_ratio, 4),
        "token_cosine": round(tok_cos, 4),
        "word_jaccard": round(jac, 4),
    }


def scan_pii_patterns(text: str) -> list[str]:
    """Return advisory PII pattern categories detected inside unredacted text.

    ADVISORY ONLY: Covers email addresses, phone numbers, and crypto wallet
    addresses. Cannot detect personal names, street addresses, social handles,
    or indirect identifiers — never use as a substitute for human privacy review.
    """
    hits: list[str] = []
    if _EMAIL_RE.search(text):
        hits.append("email_address")
    text_no_wallets = text
    if _CRYPTO_WALLET_RE.search(text):
        hits.append("crypto_wallet_address")
        text_no_wallets = _CRYPTO_WALLET_RE.sub(" ", text)
    if _PHONE_RE.search(text_no_wallets):
        hits.append("phone_number")
    return hits


def filter_scorable_binary_records(
    records: list[IndependentBenchmarkRecord],
) -> tuple[list[IndependentBenchmarkRecord], list[str]]:
    """Return `(binary_scorable_records, excluded_uncertain_case_ids)`.

    Guarantees `uncertain` cases never pollute ordinary binary metrics.
    """
    scorable: list[IndependentBenchmarkRecord] = []
    excluded_ids: list[str] = []
    for rec in records:
        if rec.label in SCORABLE_BINARY_LABELS:
            scorable.append(rec)
        else:
            excluded_ids.append(rec.case_id)
    return scorable, excluded_ids


def run_independent_benchmark_qc(
    raw_records: list[dict[str, Any]],
    *,
    allow_synthetic: bool = False,
    reference_texts: list[str] | None = None,
    reference_name: str = "existing_project_dataset",
    near_dup_cosine: float = 0.95,
    near_dup_jaccard: float = 0.75,
    short_text_config: ShortTextDupConfig | None = None,
) -> dict[str, Any]:
    """Run all Phase 6I-2 / 6I-6 QC checks on a candidate independent benchmark batch."""
    st_cfg = short_text_config if short_text_config is not None else DEFAULT_SHORT_TEXT_DUP_CONFIG
    errors: list[str] = []
    warnings: list[str] = []
    valid_records: list[IndependentBenchmarkRecord] = []

    seen_ids: set[str] = set()
    dup_ids: list[str] = []

    for idx, raw in enumerate(raw_records):
        rec, rec_errors = validate_benchmark_record(raw, allow_synthetic=allow_synthetic)
        if rec_errors:
            errors.extend(f"[row {idx}] {msg}" for msg in rec_errors)
            continue
        assert rec is not None
        if rec.case_id in seen_ids:
            dup_ids.append(rec.case_id)
            errors.append(f"Duplicate case_id detected: '{rec.case_id}'.")
            continue
        seen_ids.add(rec.case_id)
        valid_records.append(rec)

    # PII pattern scan & compliance cross-check
    pii_pattern_hits: list[dict[str, Any]] = []
    for rec in valid_records:
        if rec.license_status == UNKNOWN_VALUE:
            warnings.append(f"{rec.case_id}: license_status is UNKNOWN (cannot promote to training/public release).")
        if rec.pii_review_status in {"pending_review", UNKNOWN_VALUE}:
            warnings.append(f"{rec.case_id}: pii_review_status is '{rec.pii_review_status}'.")
        hits = scan_pii_patterns(rec.job_text)
        if hits:
            pii_pattern_hits.append({"case_id": rec.case_id, "patterns": hits})
            if rec.pii_review_status in {"redacted_verified", "no_pii_verified"}:
                errors.append(
                    f"{rec.case_id}: marked '{rec.pii_review_status}' but contains unredacted PII patterns {hits}."
                )
            else:
                warnings.append(f"{rec.case_id}: contains potential PII patterns {hits}.")

    # Exact duplicate & label-conflict checks within benchmark
    norm_hashes = [text_group_hash(_alnum_norm(r.job_text)) for r in valid_records]
    by_exact: dict[str, list[int]] = defaultdict(list)
    for idx, h in enumerate(norm_hashes):
        by_exact[h].append(idx)

    exact_dup_groups: list[list[str]] = []
    conflicting_label_groups: list[dict[str, Any]] = []
    for idxs in by_exact.values():
        if len(idxs) > 1:
            ids = [valid_records[i].case_id for i in idxs]
            exact_dup_groups.append(ids)
            errors.append(f"Exact duplicate job_text found across case IDs: {ids}.")
            lbls = sorted({valid_records[i].label for i in idxs})
            if len(lbls) > 1:
                conflicting_label_groups.append({"case_ids": ids, "labels": lbls})
                errors.append(f"Conflicting labels inside exact duplicate group {ids}: {lbls}.")

    # Declared duplicate_group_id checks: label conflicts & split leakage
    by_group_id: dict[str, list[IndependentBenchmarkRecord]] = defaultdict(list)
    for rec in valid_records:
        if rec.duplicate_group_id != UNKNOWN_VALUE:
            by_group_id[rec.duplicate_group_id].append(rec)

    split_leakage_groups: list[dict[str, Any]] = []
    for gid, members in by_group_id.items():
        lbls = sorted({m.label for m in members})
        if len(lbls) > 1:
            ids = [m.case_id for m in members]
            conflicting_label_groups.append({"duplicate_group_id": gid, "case_ids": ids, "labels": lbls})
            errors.append(f"Conflicting labels in duplicate_group_id '{gid}': {ids} -> {lbls}.")
        splits = sorted({m.split for m in members if m.split != "unassigned"})
        if len(splits) > 1:
            ids = [m.case_id for m in members]
            split_leakage_groups.append({"duplicate_group_id": gid, "case_ids": ids, "splits": splits})
            errors.append(f"Split leakage in duplicate_group_id '{gid}': {ids} across splits {splits}.")

    # Exact-text split leakage check even if duplicate_group_id is UNKNOWN
    for idxs in by_exact.values():
        splits = sorted({valid_records[i].split for i in idxs if valid_records[i].split != "unassigned"})
        if len(splits) > 1:
            ids = [valid_records[i].case_id for i in idxs]
            errors.append(f"Exact-text split leakage across {ids}: splits {splits}.")

    # Internal near-duplicate check (catches slight edits inside the same batch).
    # Uses use_idf=False so small-batch IDF weighting does not suppress similarity
    # when two postings differ by only a single edited word.
    internal_near_duplicates: list[dict[str, Any]] = []
    short_text_near_duplicates: list[dict[str, Any]] = []
    matched_near_pairs: set[tuple[int, int]] = set()
    if len(valid_records) >= 2:
        int_vec = TfidfVectorizer(
            ngram_range=(1, 2),
            min_df=1,
            max_features=30000,
            sublinear_tf=True,
            use_idf=False,
            stop_words="english",
            norm="l2",
        )
        X_int = int_vec.fit_transform([r.job_text for r in valid_records]).astype(np.float32)
        sim_int = (X_int @ X_int.T).toarray()
        ws_all = [_word_set(r.job_text) for r in valid_records]
        norm_all = [_alnum_norm(r.job_text) for r in valid_records]
        for i in range(len(valid_records)):
            for j in range(i + 1, len(valid_records)):
                if norm_hashes[i] == norm_hashes[j]:
                    continue
                # For short messages, avoid stopword-blind false matches on
                # negation/polarity flips ("no fee" vs "a fee", "never" vs "always")
                # or changed numeric amounts ("$50" vs "$500").
                is_short_pair = (
                    st_cfg.enabled
                    and min(len(norm_all[i].split()), len(norm_all[j].split())) <= st_cfg.max_tokens
                )
                short_guard_blocked = is_short_pair and (
                    (
                        st_cfg.require_matching_polarity_tokens
                        and (ws_all[i] & _SHORT_TEXT_POLARITY_TOKENS)
                        != (ws_all[j] & _SHORT_TEXT_POLARITY_TOKENS)
                    )
                    or (
                        st_cfg.require_matching_numbers
                        and sorted(_NUMBERS_RE.findall(norm_all[i]))
                        != sorted(_NUMBERS_RE.findall(norm_all[j]))
                    )
                )
                cos_v = float(sim_int[i, j])
                if not short_guard_blocked and cos_v >= near_dup_cosine:
                    jac_v = _word_jaccard(ws_all[i], ws_all[j])
                    if jac_v >= near_dup_jaccard:
                        matched_near_pairs.add((i, j))
                        ri, rj = valid_records[i], valid_records[j]
                        pair_info = {
                            "case_ids": [ri.case_id, rj.case_id],
                            "cosine": round(cos_v, 4),
                            "jaccard": round(jac_v, 4),
                        }
                        internal_near_duplicates.append(pair_info)
                        errors.append(
                            f"Internal near-duplicate detected across {[ri.case_id, rj.case_id]} "
                            f"(cos={cos_v:.3f}, jac={jac_v:.3f})."
                        )
                        if ri.label != rj.label:
                            conflicting_label_groups.append(
                                {
                                    "case_ids": [ri.case_id, rj.case_id],
                                    "labels": sorted([ri.label, rj.label]),
                                }
                            )
                            errors.append(
                                f"Conflicting labels across near-duplicate pair {[ri.case_id, rj.case_id]}."
                            )
                        if (
                            ri.split != "unassigned"
                            and rj.split != "unassigned"
                            and ri.split != rj.split
                        ):
                            split_leakage_groups.append(
                                {
                                    "case_ids": [ri.case_id, rj.case_id],
                                    "splits": sorted([ri.split, rj.split]),
                                }
                            )
                            errors.append(
                                f"Near-duplicate split leakage across {[ri.case_id, rj.case_id]}: "
                                f"splits {sorted([ri.split, rj.split])}."
                            )

                # Conservative short-message duplicate check (F-06)
                if (i, j) not in matched_near_pairs:
                    st_hit = _detect_short_text_near_duplicate(
                        valid_records[i].job_text, valid_records[j].job_text, st_cfg
                    )
                    if st_hit is not None:
                        ri, rj = valid_records[i], valid_records[j]
                        short_text_near_duplicates.append(
                            {"case_ids": [ri.case_id, rj.case_id], **st_hit}
                        )
                        errors.append(
                            f"Short-text near-duplicate detected across {[ri.case_id, rj.case_id]} "
                            f"(gate={st_hit['matched_gate']}, char={st_hit['char_cosine']:.3f}, "
                            f"seq={st_hit['sequence_ratio']:.3f}, tok={st_hit['token_cosine']:.3f}, "
                            f"jac={st_hit['word_jaccard']:.3f})."
                        )
                        if ri.label != rj.label:
                            conflicting_label_groups.append(
                                {
                                    "case_ids": [ri.case_id, rj.case_id],
                                    "labels": sorted([ri.label, rj.label]),
                                }
                            )
                            errors.append(
                                f"Conflicting labels across short-text near-duplicate pair {[ri.case_id, rj.case_id]}."
                            )
                        if (
                            ri.split != "unassigned"
                            and rj.split != "unassigned"
                            and ri.split != rj.split
                        ):
                            split_leakage_groups.append(
                                {
                                    "case_ids": [ri.case_id, rj.case_id],
                                    "splits": sorted([ri.split, rj.split]),
                                }
                            )
                            errors.append(
                                f"Short-text near-duplicate split leakage across {[ri.case_id, rj.case_id]}: "
                                f"splits {sorted([ri.split, rj.split])}."
                            )

    # Near-duplicate overlap vs existing reference dataset (e.g., EMSCAD)
    ref_exact_overlaps: list[str] = []
    ref_near_overlaps: list[dict[str, Any]] = []
    if reference_texts and valid_records:
        ref_hash_set = {text_group_hash(_alnum_norm(t)) for t in reference_texts}
        for rec, h in zip(valid_records, norm_hashes):
            if h in ref_hash_set:
                ref_exact_overlaps.append(rec.case_id)
                errors.append(
                    f"{rec.case_id}: exact duplicate of record in '{reference_name}'."
                )

        vec = TfidfVectorizer(
            ngram_range=(1, 2),
            min_df=1,
            max_features=30000,
            sublinear_tf=True,
            stop_words="english",
            norm="l2",
        )
        X_ref = vec.fit_transform(reference_texts).astype(np.float32)
        X_rec = vec.transform([r.job_text for r in valid_records]).astype(np.float32)
        sim = (X_rec @ X_ref.T).toarray()
        ws_rec = [_word_set(r.job_text) for r in valid_records]
        rows, cols = np.where(sim >= near_dup_cosine)
        seen_hit: set[str] = set()
        for r_i, c_j in zip(rows.tolist(), cols.tolist()):
            cid = valid_records[r_i].case_id
            if cid in seen_hit or cid in ref_exact_overlaps:
                continue
            jv = _word_jaccard(ws_rec[r_i], _word_set(reference_texts[c_j]))
            if jv >= near_dup_jaccard:
                seen_hit.add(cid)
                ref_near_overlaps.append(
                    {
                        "case_id": cid,
                        "reference": reference_name,
                        "cosine": round(float(sim[r_i, c_j]), 4),
                        "jaccard": round(jv, 4),
                    }
                )
                errors.append(
                    f"{cid}: near-duplicate of '{reference_name}' (cos={sim[r_i, c_j]:.3f}, jac={jv:.3f})."
                )

    scorable, excluded_uncertain = filter_scorable_binary_records(valid_records)
    cat_counts = dict(Counter(r.category for r in valid_records))
    missing_recommended = [c for c in RECOMMENDED_CATEGORIES if c not in cat_counts]

    return {
        "qc_passed": len(errors) == 0,
        "total_input_records": len(raw_records),
        "valid_records": len(valid_records),
        "binary_scorable_count": len(scorable),
        "excluded_uncertain_case_ids": excluded_uncertain,
        "synthetic_count": sum(1 for r in valid_records if r.source_type == "synthetic"),
        "independent_count": sum(1 for r in valid_records if r.source_type != "synthetic"),
        "duplicate_ids": dup_ids,
        "exact_duplicate_groups": exact_dup_groups,
        "internal_near_duplicates": internal_near_duplicates,
        "short_text_near_duplicates": short_text_near_duplicates,
        "short_text_dup_config": asdict(st_cfg),
        "conflicting_label_groups": conflicting_label_groups,
        "split_leakage_groups": split_leakage_groups,
        "pii_pattern_hits": pii_pattern_hits,
        "pii_scan_advisory_only": True,
        "pii_scan_limitations": PII_SCAN_LIMITATIONS,
        "human_privacy_review_checklist": list(HUMAN_PRIVACY_REVIEW_CHECKLIST),
        "reference_dataset_checked": reference_name if reference_texts else None,
        "reference_exact_overlaps": ref_exact_overlaps,
        "reference_near_overlaps": ref_near_overlaps,
        "category_counts": cat_counts,
        "missing_recommended_categories": missing_recommended,
        "errors": errors,
        "warnings": warnings,
    }
