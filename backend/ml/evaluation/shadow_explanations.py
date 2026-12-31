r"""Reusable experimental top-contributing-term extractor for shadow models.

Phase 6J-7 adds thread-safe, immutable, per-vectorizer-instance caching of
`get_feature_names_out()` via `WeakKeyDictionary` so:
  - Distinct model versions/instances never share feature-name arrays.
  - Garbage-collected estimators automatically release cached entries.
  - Cached arrays are read-only (`flags.writeable == False`) and cannot be mutated.
  - `use_cache=False` reproduces the uncached Phase 6J-6 behavior identically.

All returned contributions are statistical linear/TF-IDF term cues only —
NEVER proof that a job posting is fraudulent.
"""

from __future__ import annotations

import threading
import weakref
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import numpy as np

from ml.evaluation.shadow_integration_prototype import (
    extract_top_contributing_terms_compat,
    inspect_model_structure,
)

EXPLANATION_DISCLAIMER = (
    "Experimental statistical feature contributions only — never proof that a "
    "job posting is fraudulent or genuine."
)

_CACHE_LOCK = threading.Lock()
_FEATURE_NAME_CACHE: weakref.WeakKeyDictionary[Any, np.ndarray] = weakref.WeakKeyDictionary()
_CACHE_HITS = 0
_CACHE_MISSES = 0


def clear_feature_name_cache() -> None:
    """Clear cached feature-name arrays and reset hit/miss counters."""
    global _CACHE_HITS, _CACHE_MISSES
    with _CACHE_LOCK:
        _FEATURE_NAME_CACHE.clear()
        _CACHE_HITS = 0
        _CACHE_MISSES = 0


def get_feature_name_cache_stats() -> dict[str, int]:
    """Return current hit/miss counters, active entries, and estimated UTF-8 bytes."""
    with _CACHE_LOCK:
        entries = len(_FEATURE_NAME_CACHE)
        est_bytes = sum(
            int(arr.nbytes) + sum(len(str(x).encode("utf-8")) for x in arr)
            for arr in _FEATURE_NAME_CACHE.values()
        )
        return {
            "hits": _CACHE_HITS,
            "misses": _CACHE_MISSES,
            "entries": entries,
            "estimated_bytes": est_bytes,
        }


def _get_feature_names(tfidf: Any, *, use_cache: bool) -> np.ndarray:
    """Return an immutable (read-only) feature-name array for a fitted vectorizer."""
    global _CACHE_HITS, _CACHE_MISSES
    if not use_cache:
        arr = np.asarray(tfidf.get_feature_names_out(), dtype=object)
        arr.setflags(write=False)
        return arr

    with _CACHE_LOCK:
        cached = _FEATURE_NAME_CACHE.get(tfidf)
        if cached is not None:
            _CACHE_HITS += 1
            return cached

    # Compute outside the lock, then insert read-only array safely.
    arr = np.asarray(tfidf.get_feature_names_out(), dtype=object).copy()
    arr.setflags(write=False)

    with _CACHE_LOCK:
        existing = _FEATURE_NAME_CACHE.get(tfidf)
        if existing is not None:
            _CACHE_HITS += 1
            return existing
        try:
            _FEATURE_NAME_CACHE[tfidf] = arr
        except TypeError:
            # Non-weakref-able custom stub — return safely without caching.
            pass
        _CACHE_MISSES += 1
        return arr


def _pipeline_contribs_cached(pipeline: Any, text: str, *, use_cache: bool) -> dict[str, float]:
    tfidf = pipeline.named_steps.get("tfidf")
    clf = pipeline.named_steps.get("clf")
    if tfidf is None or clf is None or not hasattr(clf, "coef_"):
        return {}
    classes = [int(c) for c in getattr(clf, "classes_", [])]
    if classes and classes != [0, 1]:
        return {}
    vec = tfidf.transform([text])
    if vec.nnz == 0:
        return {}
    coefs = clf.coef_[0]
    feature_names = _get_feature_names(tfidf, use_cache=use_cache)
    contribs: dict[str, float] = {}
    for col_idx, val in zip(vec.indices.tolist(), vec.data.tolist()):
        score = float(val * coefs[col_idx])
        if score != 0.0:
            contribs[str(feature_names[col_idx])] = score
    return contribs


@dataclass(frozen=True)
class TermContribution:
    """Single positive-class token contribution."""

    term: str
    contribution: float


@dataclass(frozen=True)
class ShadowTermExplanation:
    """Structured explanation output for raw or calibrated experimental pipelines."""

    supported: bool
    wrapper: str
    estimators_used: int
    terms: tuple[TermContribution, ...]
    disclaimer: str = EXPLANATION_DISCLAIMER


def extract_shadow_term_explanations(
    model: Any,
    text: str,
    *,
    max_terms: int = 5,
    use_cache: bool = True,
) -> ShadowTermExplanation:
    """Extract ordered positive-class term contributions safely.

    Supports:
      - Plain `Pipeline(tfidf, clf)` (raw Logistic Regression)
      - `CalibratedClassifierCV` wrapping inner `Pipeline(tfidf, clf)` folds

    Safely returns `supported=False, terms=()` for unsupported structures.
    """
    if not text or max_terms <= 0:
        return ShadowTermExplanation(
            supported=False, wrapper="empty_input", estimators_used=0, terms=()
        )

    info = inspect_model_structure(model)
    wrapper = str(info.get("wrapper", "unknown"))
    if not info.get("binary_0_1_ordered", False):
        return ShadowTermExplanation(
            supported=False, wrapper=wrapper, estimators_used=0, terms=()
        )

    if wrapper == "pipeline":
        contribs = _pipeline_contribs_cached(model, text, use_cache=use_cache)
        if not contribs:
            return ShadowTermExplanation(
                supported=True, wrapper="pipeline", estimators_used=1, terms=()
            )
        ranked = sorted(
            ((t, s) for t, s in contribs.items() if s > 0.0),
            key=lambda item: (-item[1], item[0]),
        )[:max_terms]
        return ShadowTermExplanation(
            supported=True,
            wrapper="pipeline",
            estimators_used=1,
            terms=tuple(TermContribution(term=t, contribution=round(s, 6)) for t, s in ranked),
        )

    if wrapper == "calibrated_classifier_cv":
        cc_list = getattr(model, "calibrated_classifiers_", ())
        totals: dict[str, float] = defaultdict(float)
        used = 0
        for cc in cc_list:
            cc_classes = [int(c) for c in getattr(cc, "classes", [])]
            if cc_classes and cc_classes != [0, 1]:
                continue
            est = getattr(cc, "estimator", None)
            if est is None or not hasattr(est, "named_steps"):
                continue
            sign = 1.0
            cal = cc.calibrators[0] if getattr(cc, "calibrators", None) else None
            if cal is not None and hasattr(cal, "a_"):
                sign = 1.0 if float(cal.a_) < 0.0 else -1.0
            for term, score in _pipeline_contribs_cached(est, text, use_cache=use_cache).items():
                totals[term] += sign * score
            used += 1
        if used == 0:
            return ShadowTermExplanation(
                supported=False,
                wrapper="calibrated_classifier_cv",
                estimators_used=0,
                terms=(),
            )
        ranked = sorted(
            ((t, s / used) for t, s in totals.items() if s > 0.0),
            key=lambda item: (-item[1], item[0]),
        )[:max_terms]
        return ShadowTermExplanation(
            supported=True,
            wrapper="calibrated_classifier_cv",
            estimators_used=used,
            terms=tuple(TermContribution(term=t, contribution=round(s, 6)) for t, s in ranked),
        )

    return ShadowTermExplanation(
        supported=False, wrapper=wrapper, estimators_used=0, terms=()
    )


__all__ = [
    "EXPLANATION_DISCLAIMER",
    "ShadowTermExplanation",
    "TermContribution",
    "clear_feature_name_cache",
    "extract_shadow_term_explanations",
    "extract_top_contributing_terms_compat",
    "get_feature_name_cache_stats",
]
