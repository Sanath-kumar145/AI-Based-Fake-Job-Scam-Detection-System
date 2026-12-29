"""Unit and integration tests for Phase 3D Hybrid ML integration.

All unit/integration tests use mocked ML pipelines or isolated temp paths and
AnalysisFakeDatabase — never touching MongoDB Atlas. A single explicit smoke
test verifies loading the real serving_aligned_pipeline.joblib when present.
"""

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.extensions import ensure_mongo_indexes
from app.models.analysis_model import (
    ANALYSIS_ENGINE_HYBRID,
    ANALYSIS_ENGINE_RULES,
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_HIGH_RISK,
    CLASSIFICATION_SUSPICIOUS,
)
from app.services.analysis_service import _combine_hybrid_result
from app.services.ml_service import predict_job_scam, reset_ml_cache
from tests.test_analyses import (
    AnalysisFakeDatabase,
    _genuine_payload,
    _high_risk_payload,
    _register_and_login,
    _suspicious_payload,
)


def _make_mock_pipeline(prob_fraud: float) -> MagicMock:
    pipe = MagicMock()
    pipe.predict_proba.return_value = np.array([[1.0 - prob_fraud, prob_fraud]])
    pipe.named_steps = {}
    return pipe


@pytest.fixture(autouse=True)
def _clean_ml_cache():
    reset_ml_cache()
    yield
    reset_ml_cache()


@pytest.fixture
def fake_db() -> AnalysisFakeDatabase:
    return AnalysisFakeDatabase()


@pytest.fixture
def app(fake_db: AnalysisFakeDatabase) -> Flask:
    application = create_app("testing")
    application.extensions["mongo_db"] = fake_db
    application.extensions["mongo_state"] = "connected"
    ensure_mongo_indexes(fake_db, app=application)  # type: ignore[arg-type]
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


def test_ml_disabled_skips_loading(app: Flask) -> None:
    """When ML_ENABLED is False (TestingConfig), joblib.load is never called."""
    with patch("app.services.ml_service.joblib.load") as mock_load:
        result = predict_job_scam(
            "Software Engineer",
            "$120,000/yr",
            "Build scalable backend Python APIs with automated tests.",
            app=app,
        )
    mock_load.assert_not_called()
    assert result.ok is False
    assert result.reason == "disabled"


def test_ml_short_or_empty_text_skipped(app: Flask) -> None:
    """Empty or very short text (< 25 chars) bypasses TF-IDF safely."""
    app.config["ML_ENABLED"] = True
    with patch("app.services.ml_service.joblib.load") as mock_load:
        res_empty = predict_job_scam("", "", "", app=app)
        res_short = predict_job_scam("Dev", "", "Short text", app=app)
    mock_load.assert_not_called()
    assert res_empty.ok is False and res_empty.reason == "insufficient_text"
    assert res_short.ok is False and res_short.reason == "insufficient_text"


def test_ml_missing_artifact_falls_back_gracefully(
    app: Flask, tmp_path: Path
) -> None:
    """Missing model file never raises and returns artifact_unavailable."""
    app.config["ML_ENABLED"] = True
    app.config["ML_MODEL_PATH"] = str(tmp_path / "does_not_exist.joblib")
    result = predict_job_scam(
        "Frontend Engineer",
        "$130,000/yr",
        "Build modern React applications with TypeScript and Jest testing.",
        app=app,
    )
    assert result.ok is False
    assert result.reason == "artifact_unavailable"


def test_ml_corrupt_artifact_falls_back_gracefully(
    app: Flask, tmp_path: Path
) -> None:
    """Corrupt joblib file fails safely without leaking stack traces."""
    bad_file = tmp_path / "corrupt.joblib"
    bad_file.write_bytes(b"not-a-valid-joblib")
    app.config["ML_ENABLED"] = True
    app.config["ML_MODEL_PATH"] = str(bad_file)

    with patch("app.services.ml_service.joblib.load", side_effect=ValueError("bad pickle")):
        result = predict_job_scam(
            "Backend Developer",
            "$140,000/yr",
            "Develop RESTful APIs and maintain cloud infrastructure reliably.",
            app=app,
        )
    assert result.ok is False
    assert result.reason == "artifact_unavailable"


def test_ml_runtime_prediction_error_falls_back_gracefully(
    app: Flask, tmp_path: Path
) -> None:
    """Exceptions during predict_proba return prediction_error cleanly."""
    model_file = tmp_path / "model.joblib"
    model_file.write_bytes(b"placeholder")
    mock_pipe = MagicMock()
    mock_pipe.predict_proba.side_effect = RuntimeError("inference boom")

    app.config["ML_ENABLED"] = True
    app.config["ML_MODEL_PATH"] = str(model_file)
    app.config["ML_METADATA_PATH"] = str(tmp_path / "missing_meta.json")

    with patch("app.services.ml_service.joblib.load", return_value=mock_pipe):
        result = predict_job_scam(
            "Data Analyst",
            "$90,000/yr",
            "Analyze product funnels using SQL, Tableau, and Python scripts.",
            app=app,
        )
    assert result.ok is False
    assert result.reason == "prediction_error"


def test_hybrid_scoring_genuine_suspicious_and_high_risk_examples(
    app: Flask, client: FlaskClient, tmp_path: Path
) -> None:
    """Hybrid API preserves schema, keeps confidence=null, and classifies correctly."""
    model_file = tmp_path / "serving_aligned_pipeline.joblib"
    model_file.write_bytes(b"placeholder")
    meta_file = tmp_path / "metadata.json"
    meta_file.write_text(
        json.dumps(
            {
                "model_version": "emscad-tfidf-v1.0",
                "serving_aligned_model": {"threshold": 0.69},
            }
        ),
        encoding="utf-8",
    )

    app.config.update(
        {
            "ML_ENABLED": True,
            "ML_MODEL_PATH": str(model_file),
            "ML_METADATA_PATH": str(meta_file),
            "ML_THRESHOLD": 0.50,
        }
    )

    _uid, headers = _register_and_login(client, "hybrid@example.com")

    # 1. Genuine example with low ML score
    with patch(
        "app.services.ml_service.joblib.load",
        return_value=_make_mock_pipeline(0.06),
    ):
        gen_resp = client.post("/api/analyses", headers=headers, json=_genuine_payload())
    assert gen_resp.status_code == 201
    gen = gen_resp.get_json()["data"]["analysis"]
    assert gen["analysis_engine"] == ANALYSIS_ENGINE_HYBRID
    assert gen["model_version"] == "emscad-tfidf-v1.0"
    assert gen["ml_probability"] == 0.06
    assert gen["confidence"] is None
    assert gen["risk_score"] < 40
    assert gen["classification"] == CLASSIFICATION_GENUINE
    assert any("ML Model Score" in b["factor"] for b in gen["feature_breakdown"])
    assert not any(w["title"] == "ML Model Score Advisory" for w in gen["warnings"])
    assert "not a verified real-world fraud probability" in gen["summary"].lower()

    reset_ml_cache()

    # 2. Suspicious example with moderate ML score (above 0.50 advisory threshold)
    with patch(
        "app.services.ml_service.joblib.load",
        return_value=_make_mock_pipeline(0.62),
    ):
        susp_resp = client.post("/api/analyses", headers=headers, json=_suspicious_payload())
    assert susp_resp.status_code == 201
    susp = susp_resp.get_json()["data"]["analysis"]
    assert susp["analysis_engine"] == ANALYSIS_ENGINE_HYBRID
    assert susp["ml_probability"] == 0.62
    assert susp["confidence"] is None
    assert 40 <= susp["risk_score"] < 70
    assert susp["classification"] == CLASSIFICATION_SUSPICIOUS
    assert any(w["title"] == "ML Model Score Advisory" for w in susp["warnings"])

    reset_ml_cache()

    # 3. Modern high-risk payment scam where ML outputs LOW score (0.08):
    # critical payment floor + non-text rules keep it classified High Risk!
    with patch(
        "app.services.ml_service.joblib.load",
        return_value=_make_mock_pipeline(0.08),
    ):
        high_resp = client.post("/api/analyses", headers=headers, json=_high_risk_payload())
    assert high_resp.status_code == 201
    high = high_resp.get_json()["data"]["analysis"]
    assert high["analysis_engine"] == ANALYSIS_ENGINE_HYBRID
    assert high["ml_probability"] == 0.08
    assert high["confidence"] is None
    assert high["risk_score"] >= 70
    assert high["classification"] == CLASSIFICATION_HIGH_RISK


def test_url_mode_remains_rules_only_even_when_ml_enabled(
    app: Flask, client: FlaskClient, tmp_path: Path
) -> None:
    """URL metadata-only submissions never call the ML model."""
    model_file = tmp_path / "serving_aligned_pipeline.joblib"
    model_file.write_bytes(b"placeholder")
    app.config["ML_ENABLED"] = True
    app.config["ML_MODEL_PATH"] = str(model_file)

    _uid, headers = _register_and_login(client, "urlml@example.com")
    with patch("app.services.ml_service.joblib.load") as mock_load:
        resp = client.post(
            "/api/analyses",
            headers=headers,
            json={"source_type": "url", "job_url": "https://stripe.com/jobs/role"},
        )
    mock_load.assert_not_called()
    assert resp.status_code == 201
    analysis = resp.get_json()["data"]["analysis"]
    assert analysis["analysis_engine"] == ANALYSIS_ENGINE_RULES
    assert analysis["model_version"] is None
    assert analysis["ml_probability"] is None
    assert analysis["confidence"] is None


def test_api_falls_back_to_rules_only_when_ml_fails(
    app: Flask, client: FlaskClient, tmp_path: Path
) -> None:
    """POST /api/analyses still returns 201 rules-only when ML artifact is missing."""
    app.config["ML_ENABLED"] = True
    app.config["ML_MODEL_PATH"] = str(tmp_path / "missing.joblib")

    _uid, headers = _register_and_login(client, "fallback@example.com")
    resp = client.post("/api/analyses", headers=headers, json=_high_risk_payload())
    assert resp.status_code == 201
    analysis = resp.get_json()["data"]["analysis"]
    assert analysis["analysis_engine"] == ANALYSIS_ENGINE_RULES
    assert analysis["model_version"] is None
    assert analysis["ml_probability"] is None
    assert analysis["confidence"] is None
    assert analysis["risk_score"] >= 70
    assert analysis["classification"] == CLASSIFICATION_HIGH_RISK


def test_real_serving_aligned_artifact_smoke_test(app: Flask) -> None:
    """Verifies real serving_aligned_pipeline.joblib loads and scores cleanly."""
    artifact = (
        Path(__file__).resolve().parent.parent
        / "ml"
        / "artifacts"
        / "serving_aligned_pipeline.joblib"
    )
    if not artifact.is_file():
        pytest.skip("serving_aligned_pipeline.joblib not present")

    app.config["ML_ENABLED"] = True
    app.config["ML_MODEL_PATH"] = str(artifact)
    app.config["ML_METADATA_PATH"] = str(artifact.parent / "metadata.json")
    app.config["ML_THRESHOLD"] = 0.50

    scam = predict_job_scam(
        "Data Entry Clerk",
        "$45/hr",
        "Earn money fast from home doing administrative data entry typing. "
        "Apply using the link below and call us for immediate start.",
        app=app,
    )
    genuine = predict_job_scam(
        "Senior Frontend Software Engineer",
        "$145,000 - $175,000/yr",
        "Join our growing product team to build scalable React and TypeScript web "
        "applications for our customers. Collaborate with designers and backend developers.",
        app=app,
    )

    assert scam.ok is True and genuine.ok is True
    assert scam.model_version == "emscad-tfidf-v1.0"
    assert scam.validation_f1_threshold == 0.69
    assert 0.0 <= scam.ml_probability <= 1.0  # type: ignore[operator]
    assert 0.0 <= genuine.ml_probability <= 1.0  # type: ignore[operator]
    assert scam.ml_probability > genuine.ml_probability  # type: ignore[operator]


def _make_rules_result(
    *,
    kw: int,
    url: int,
    email: int,
    salary: int,
    contact: int,
    rules_score: int,
    has_payment: bool = False,
) -> dict[str, Any]:
    flagged = [{"phrase": "registration fee", "category": "Payment Demand"}] if has_payment else []
    return {
        "risk_score": rules_score,
        "classification": (
            CLASSIFICATION_HIGH_RISK
            if rules_score >= 70
            else (CLASSIFICATION_SUSPICIOUS if rules_score >= 40 else CLASSIFICATION_GENUINE)
        ),
        "summary": "rules summary",
        "flagged_keywords": flagged,
        "warnings": [],
        "verification": [],
        "feature_breakdown": [
            {"factor": "Rule-Based Scam Keywords", "score": kw},
            {"factor": "URL & Domain Metadata", "score": url},
            {"factor": "Email Credibility", "score": email},
            {"factor": "Salary Anomaly Rules", "score": salary},
            {"factor": "Contact Channel Risk", "score": contact},
        ],
    }


@pytest.mark.parametrize(
    (
        "label",
        "ml_prob",
        "kw",
        "url",
        "email",
        "salary",
        "contact",
        "rules_score",
        "has_payment",
        "expected_score",
        "expected_class",
        "expected_advisory",
        "expected_severity",
    ),
    [
        ("observed_fictional", 0.79, 0, 8, 6, 10, 10, 5, False, 46, CLASSIFICATION_SUSPICIOUS, True, "medium"),
        ("extreme_ml_clean_meta", 1.00, 0, 8, 6, 10, 10, 5, False, 59, CLASSIFICATION_SUSPICIOUS, True, "medium"),
        ("boundary_floor_69", 0.69, 0, 8, 6, 10, 10, 5, False, 40, CLASSIFICATION_SUSPICIOUS, True, "medium"),
        ("just_below_floor_68", 0.68, 0, 8, 6, 10, 10, 5, False, 35, CLASSIFICATION_GENUINE, True, "medium"),
        ("moderate_ml_55", 0.55, 0, 8, 6, 10, 10, 5, False, 29, CLASSIFICATION_GENUINE, True, "medium"),
        ("borderline_advisory_50", 0.50, 0, 8, 6, 10, 10, 5, False, 27, CLASSIFICATION_GENUINE, True, "medium"),
        ("below_advisory_45", 0.45, 0, 8, 6, 10, 10, 5, False, 25, CLASSIFICATION_GENUINE, False, None),
        ("genuine_low_ml", 0.06, 0, 8, 6, 10, 10, 5, False, 7, CLASSIFICATION_GENUINE, False, None),
        ("suspicious_moderate_ml", 0.62, 28, 8, 82, 10, 84, 46, True, 62, CLASSIFICATION_SUSPICIOUS, True, "medium"),
        ("suspicious_low_ml", 0.10, 28, 8, 82, 10, 84, 46, True, 46, CLASSIFICATION_SUSPICIOUS, False, None),
        ("high_risk_low_ml", 0.08, 98, 46, 82, 88, 84, 93, True, 93, CLASSIFICATION_HIGH_RISK, False, None),
        ("high_risk_high_ml", 0.92, 98, 46, 82, 88, 84, 93, True, 93, CLASSIFICATION_HIGH_RISK, True, "high"),
        ("high_ml_bad_meta", 0.85, 10, 76, 82, 76, 84, 50, False, 82, CLASSIFICATION_HIGH_RISK, True, "high"),
        ("low_ml_bad_meta", 0.12, 15, 80, 82, 76, 84, 53, False, 51, CLASSIFICATION_SUSPICIOUS, False, None),
        ("high_ml_payment_kw", 0.80, 40, 25, 82, 10, 84, 55, True, 74, CLASSIFICATION_HIGH_RISK, True, "high"),
    ],
)
def test_calibrated_hybrid_scoring_matrix(
    label: str,
    ml_prob: float,
    kw: int,
    url: int,
    email: int,
    salary: int,
    contact: int,
    rules_score: int,
    has_payment: bool,
    expected_score: int,
    expected_class: str,
    expected_advisory: bool,
    expected_severity: str | None,
) -> None:
    """Verify every approved Phase 3D.1 hybrid calibration scenario and boundary."""
    rules_result = _make_rules_result(
        kw=kw,
        url=url,
        email=email,
        salary=salary,
        contact=contact,
        rules_score=rules_score,
        has_payment=has_payment,
    )
    ml_score = round(ml_prob * 100)
    combined = _combine_hybrid_result(
        rules_result=rules_result,
        ml_prob=ml_prob,
        ml_score=ml_score,
        model_version="emscad-tfidf-v1.0",
        advisory_threshold=0.50,
        top_terms=["data entry", "immediate"],
        floor_threshold=0.69,
    )

    assert combined["risk_score"] == expected_score, label
    assert combined["classification"] == expected_class, label
    assert combined["confidence"] is None, label
    assert combined["ml_probability"] == ml_prob, label

    advisories = [
        w for w in combined["warnings"] if w["title"] == "ML Model Score Advisory"
    ]
    if expected_advisory:
        assert len(advisories) == 1, label
        assert advisories[0]["severity"] == expected_severity, label
        assert "not a verified real-world fraud probability" in advisories[0]["detail"].lower(), label
        if expected_class == CLASSIFICATION_GENUINE:
            assert "model warning only" in advisories[0]["detail"].lower(), label
            assert "remains potentially genuine" in advisories[0]["detail"].lower(), label
        else:
            assert expected_class.lower() in advisories[0]["detail"].lower(), label
    else:
        assert advisories == [], label


def test_corroboration_cap_prevents_ml_only_high_risk() -> None:
    """When independent rules score is < 40, ML alone cannot produce High Risk (>= 70)."""
    rules_result = _make_rules_result(
        kw=0,
        url=98,
        email=6,
        salary=10,
        contact=10,
        rules_score=26,
        has_payment=False,
    )
    combined = _combine_hybrid_result(
        rules_result=rules_result,
        ml_prob=1.0,
        ml_score=100,
        model_version="emscad-tfidf-v1.0",
        advisory_threshold=0.50,
        top_terms=["data entry"],
        floor_threshold=0.69,
    )
    assert combined["risk_score"] == 69
    assert combined["classification"] == CLASSIFICATION_SUSPICIOUS


def test_api_observed_fictional_case_scores_suspicious_via_calibration(
    app: Flask, client: FlaskClient, tmp_path: Path
) -> None:
    """End-to-end API regression test for the previously observed ML=0.7926, kw=0 case."""
    model_file = tmp_path / "serving_aligned_pipeline.joblib"
    model_file.write_bytes(b"placeholder")
    meta_file = tmp_path / "metadata.json"
    meta_file.write_text(
        json.dumps(
            {
                "model_version": "emscad-tfidf-v1.0",
                "serving_aligned_model": {"threshold": 0.69},
            }
        ),
        encoding="utf-8",
    )
    app.config.update(
        {
            "ML_ENABLED": True,
            "ML_MODEL_PATH": str(model_file),
            "ML_METADATA_PATH": str(meta_file),
            "ML_THRESHOLD": 0.50,
        }
    )

    _uid, headers = _register_and_login(client, "cal3d1@example.com")
    with patch(
        "app.services.ml_service.joblib.load",
        return_value=_make_mock_pipeline(0.7926),
    ):
        resp = client.post(
            "/api/analyses",
            headers=headers,
            json={
                "source_type": "text",
                "job_title": "data entry",
                "company_name": "xys",
                "website": "https://xys.com",
                "contact_email": "hr@xys.com",
                "salary_range": "10000",
                "application_link": "https://xys.carirresr",
                "job_description": "immediate joining",
            },
        )
    assert resp.status_code == 201
    analysis = resp.get_json()["data"]["analysis"]
    assert analysis["analysis_engine"] == ANALYSIS_ENGINE_HYBRID
    assert analysis["ml_probability"] == 0.7926
    assert analysis["confidence"] is None
    # Phase 3D.2: url_score rises 8->32 (domain mismatch) and salary_score 10->32
    # (bare numeric "10000"), moving weighted score 39.95 -> 47.49 (round = 47).
    assert analysis["risk_score"] == 47
    assert analysis["classification"] == CLASSIFICATION_SUSPICIOUS
    advisory = next(
        w for w in analysis["warnings"] if w["title"] == "ML Model Score Advisory"
    )
    assert advisory["severity"] == "medium"
    assert "69/100" in advisory["detail"]
    assert "50/100" in advisory["detail"]
