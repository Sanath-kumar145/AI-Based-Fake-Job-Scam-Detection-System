"""Thread-safe lazy loader and inference service for the serving-aligned ML pipeline.

Uses ONLY `serving_aligned_pipeline.joblib` (trained on title + salary_range + description).
Reuses `backend/ml/training/preprocess.py` so online text cleaning matches training exactly.
Never raises on missing/corrupt artifacts or runtime failures — callers fall back to rules-only.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from flask import Flask, current_app

from ml.training.preprocess import SERVING_ALIGNED_COLUMNS, build_combined_text

MIN_TEXT_LENGTH_FOR_ML = 25


@dataclass(frozen=True)
class MLPredictionResult:
    """Outcome of attempting an ML model score prediction."""

    ok: bool
    ml_probability: float | None = None
    ml_score: int | None = None
    model_version: str | None = None
    threshold: float | None = None
    validation_f1_threshold: float | None = None
    top_terms: list[str] = field(default_factory=list)
    reason: str | None = None


class _ModelCache:
    """Process-local lazy cache protected by a lock."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.model_path: str | None = None
        self.pipeline: Any | None = None
        self.model_version: str | None = None
        self.validation_f1_threshold: float | None = None
        self.load_failed: bool = False


_CACHE = _ModelCache()


def reset_ml_cache() -> None:
    """Reset the cached model state (primarily for unit tests)."""
    with _CACHE.lock:
        _CACHE.model_path = None
        _CACHE.pipeline = None
        _CACHE.model_version = None
        _CACHE.validation_f1_threshold = None
        _CACHE.load_failed = False


def _load_artifact(app: Flask) -> bool:
    """Lazily load serving_aligned_pipeline.joblib and metadata.json once."""
    model_path = str(app.config.get("ML_MODEL_PATH") or "").strip()
    metadata_path = str(app.config.get("ML_METADATA_PATH") or "").strip()

    with _CACHE.lock:
        if _CACHE.model_path == model_path and (_CACHE.pipeline is not None or _CACHE.load_failed):
            return _CACHE.pipeline is not None

        _CACHE.model_path = model_path
        _CACHE.pipeline = None
        _CACHE.model_version = None
        _CACHE.validation_f1_threshold = None
        _CACHE.load_failed = False

        if not model_path or not Path(model_path).is_file():
            _CACHE.load_failed = True
            app.logger.warning(
                "ML artifact not found; falling back to rules-only analysis."
            )
            return False

        try:
            pipeline = joblib.load(model_path)
            if not hasattr(pipeline, "predict_proba"):
                raise ValueError("Loaded artifact does not expose predict_proba.")

            model_version: str | None = None
            val_f1_threshold: float | None = None
            if metadata_path and Path(metadata_path).is_file():
                metadata = json.loads(Path(metadata_path).read_text(encoding="utf-8"))
                model_version = metadata.get("model_version")
                serving_meta = metadata.get("serving_aligned_model") or {}
                raw_thr = serving_meta.get("threshold")
                if isinstance(raw_thr, (int, float)):
                    val_f1_threshold = float(raw_thr)

            _CACHE.pipeline = pipeline
            _CACHE.model_version = model_version
            _CACHE.validation_f1_threshold = val_f1_threshold
            app.logger.info(
                "Serving-aligned ML artifact loaded (%s).",
                model_version or "version-unknown",
            )
            return True
        except Exception as exc:
            _CACHE.load_failed = True
            app.logger.error(
                "Failed to load ML artifact (%s); falling back to rules-only analysis.",
                type(exc).__name__,
            )
            return False


def _extract_top_contributing_terms(
    pipeline: Any, text: str, max_terms: int = 3
) -> list[str]:
    """Return top positive TF-IDF n-grams contributing to a linear classifier score."""
    try:
        tfidf = pipeline.named_steps.get("tfidf")
        clf = pipeline.named_steps.get("clf")
        if tfidf is None or clf is None or not hasattr(clf, "coef_"):
            return []
        vec = tfidf.transform([text])
        if vec.nnz == 0:
            return []
        coefs = clf.coef_[0]
        indices = vec.indices
        data = vec.data
        contributions = data * coefs[indices]
        positive_mask = contributions > 0
        if not np.any(positive_mask):
            return []
        pos_indices = indices[positive_mask]
        pos_contribs = contributions[positive_mask]
        order = np.argsort(pos_contribs)[-max_terms:][::-1]
        feature_names = tfidf.get_feature_names_out()
        return [str(feature_names[pos_indices[i]]) for i in order]
    except Exception:
        return []


def predict_job_scam(
    job_title: str | None,
    salary_range: str | None,
    job_description: str | None,
    app: Flask | None = None,
) -> MLPredictionResult:
    """Compute an ML model score using serving_aligned_pipeline.joblib only.

    Note: The returned `ml_probability` is a statistical model score trained on
    EMSCAD text — NOT a verified real-world fraud probability.
    """
    target_app = app if app is not None else current_app
    if not target_app.config.get("ML_ENABLED", True):
        return MLPredictionResult(ok=False, reason="disabled")

    combined = build_combined_text(
        {
            "title": job_title or "",
            "salary_range": salary_range or "",
            "description": job_description or "",
        },
        SERVING_ALIGNED_COLUMNS,
    )
    if len(combined) < MIN_TEXT_LENGTH_FOR_ML:
        return MLPredictionResult(ok=False, reason="insufficient_text")

    if not _load_artifact(target_app):
        return MLPredictionResult(ok=False, reason="artifact_unavailable")

    pipeline = _CACHE.pipeline
    if pipeline is None:
        return MLPredictionResult(ok=False, reason="artifact_unavailable")

    threshold = float(target_app.config.get("ML_THRESHOLD", 0.50))

    try:
        proba_matrix = pipeline.predict_proba([combined])
        raw_prob = float(proba_matrix[0][1])
        if not (0.0 <= raw_prob <= 1.0):
            raise ValueError("Model score out of [0, 1] bounds.")
        rounded_prob = round(raw_prob, 4)
        ml_score = max(0, min(100, round(raw_prob * 100)))
        top_terms = _extract_top_contributing_terms(pipeline, combined, max_terms=3)
        return MLPredictionResult(
            ok=True,
            ml_probability=rounded_prob,
            ml_score=ml_score,
            model_version=_CACHE.model_version,
            threshold=threshold,
            validation_f1_threshold=_CACHE.validation_f1_threshold,
            top_terms=top_terms,
        )
    except Exception as exc:
        target_app.logger.error(
            "ML prediction failed (%s); falling back to rules-only analysis.",
            type(exc).__name__,
        )
        return MLPredictionResult(ok=False, reason="prediction_error")
