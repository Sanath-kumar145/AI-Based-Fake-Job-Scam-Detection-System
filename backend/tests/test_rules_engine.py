"""Focused unit tests for Phase 6B-2 rules-engine keyword precision.

Covers word-boundary matching, clause-scoped negation handling, mixed clauses,
direct deposit handling, embedded substring false matches, Telegram/WhatsApp
consistency, and existing keyword behavior regressions.
"""

from typing import Any

import pytest

from app.services.rules_engine import _has_active_keyword, analyze_job_posting


def _make_payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "source_type": "text",
        "job_title": "Software Engineer",
        "company_name": "Northstar Systems",
        "website": "https://northstar.example",
        "contact_email": "careers@northstar.example",
        "salary_range": "$90,000 - $110,000/year",
        "application_link": "https://northstar.example/careers/101",
        "job_url": None,
        "job_description": (
            "Build and maintain Python backend APIs, write automated tests, "
            "and collaborate with product engineering on production releases."
        ),
    }
    base.update(overrides)
    return base


def _flagged_phrases(result: dict[str, Any]) -> set[str]:
    return {kw["phrase"] for kw in result["flagged_keywords"]}


def _warning_titles(result: dict[str, Any]) -> set[str]:
    return {w["title"] for w in result["warnings"]}


def _factor_score(result: dict[str, Any], name: str) -> int:
    for item in result["feature_breakdown"]:
        if item["factor"] == name:
            return int(item["score"])
    raise KeyError(name)


# ---------------------------------------------------------------------------
# 1. Positive payment-demand & multi-word phrase regressions
# ---------------------------------------------------------------------------


def test_positive_payment_demands_still_detected() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description=(
                "Selected candidates must pay a registration fee, training fee, "
                "and refundable security deposit via wire transfer or crypto wallet."
            )
        )
    )
    phrases = _flagged_phrases(res)
    assert "registration fee" in phrases
    assert "training fee" in phrases
    assert "security deposit" in phrases
    assert "deposit" in phrases
    assert "wire transfer" in phrases
    assert "crypto wallet" in phrases
    assert "Upfront Payment / Financial Red Flag" in _warning_titles(res)


def test_multi_word_phrase_matches_across_extra_whitespace() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description=(
                "Candidates must submit an advance   payment and a "
                "processing\t\tfee prior to onboarding."
            )
        )
    )
    phrases = _flagged_phrases(res)
    assert "advance payment" in phrases
    assert "processing fee" in phrases


def test_no_experience_required_and_zero_skills_not_self_negated() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description="No experience required! Zero skills needed to start today."
        )
    )
    phrases = _flagged_phrases(res)
    assert "no experience required" in phrases
    assert "zero skills" in phrases


# ---------------------------------------------------------------------------
# 2. Negated payment disclaimers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "disclaimer,suppressed",
    [
        ("There is no registration fee to apply.", "registration fee"),
        ("We never charge a training fee for onboarding.", "training fee"),
        ("No deposit is required at any stage.", "deposit"),
        (
            "Applicants should never pay a processing fee for interviews.",
            "processing fee",
        ),
        (
            "All onboarding is free without any security deposit or upfront cost.",
            "security deposit",
        ),
        (
            "Zero training bond is required for graduate hires.",
            "training bond",
        ),
    ],
)
def test_negated_payment_disclaimers_suppressed(
    disclaimer: str, suppressed: str
) -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description=(
                "Develop reliable backend services with automated testing. "
                + disclaimer
            )
        )
    )
    assert suppressed not in _flagged_phrases(res)
    assert "Upfront Payment / Financial Red Flag" not in _warning_titles(res)


def test_negated_comma_list_disclaimer_suppressed() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description=(
                "Meridian Freight will never ask candidates for an advance payment, "
                "processing fee, or bank account details during interviews."
            )
        )
    )
    phrases = _flagged_phrases(res)
    assert "advance payment" not in phrases
    assert "processing fee" not in phrases
    assert "bank account" not in phrases
    assert "Upfront Payment / Financial Red Flag" not in _warning_titles(res)


def test_negated_repeated_no_list_suppressed() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description=(
                "There is no registration fee, no training fee, "
                "and no security deposit required at any stage."
            )
        )
    )
    phrases = _flagged_phrases(res)
    assert {"registration fee", "training fee", "security deposit", "deposit"}.isdisjoint(
        phrases
    )
    assert "Upfront Payment / Financial Red Flag" not in _warning_titles(res)


def test_negated_fraud_awareness_notice_suppressed() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description=(
                "Fraud awareness reminder: no gift card purchases, wire transfer "
                "requests, or Bitcoin payments are ever part of our hiring process."
            )
        )
    )
    phrases = _flagged_phrases(res)
    assert {"gift card", "wire transfer", "bitcoin"}.isdisjoint(phrases)
    assert "Upfront Payment / Financial Red Flag" not in _warning_titles(res)


# ---------------------------------------------------------------------------
# 3. Mixed clauses (disclaimer + real demand)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,expected_phrase",
    [
        (
            "No experience required, but a registration fee applies.",
            "registration fee",
        ),
        (
            "We never charge upfront, however a processing fee is due before start.",
            "processing fee",
        ),
        (
            "No fees apply except a refundable security deposit.",
            "security deposit",
        ),
        (
            "There is no registration fee. Pay a training fee to unlock onboarding.",
            "training fee",
        ),
        (
            "No registration fee; send a $50 advance payment to reserve your spot.",
            "advance payment",
        ),
        (
            "There is no registration fee to apply. However, a registration fee applies for onboarding.",
            "registration fee",
        ),
        (
            "No experience required and pay a registration fee before training.",
            "registration fee",
        ),
        (
            "No upfront cost, registration fee applies upon selection.",
            "registration fee",
        ),
        (
            "Do not pay anyone else, send us a processing fee via Zelle.",
            "processing fee",
        ),
    ],
)
def test_mixed_clause_still_flags_real_payment_demand(
    text: str, expected_phrase: str
) -> None:
    res = analyze_job_posting(_make_payload(job_description=text))
    assert expected_phrase in _flagged_phrases(res)
    assert "Upfront Payment / Financial Red Flag" in _warning_titles(res)


def test_disclaimer_after_real_demand_does_not_suppress_it() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description="Pay a registration fee today. We never offer refunds."
        )
    )
    assert "registration fee" in _flagged_phrases(res)


# ---------------------------------------------------------------------------
# 4. Direct deposit handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Salary is paid biweekly through direct deposit.",
        "Benefits include competitive pay and direct-deposit payroll.",
        "Employees are enrolled in direct deposit during orientation.",
    ],
)
def test_direct_deposit_does_not_trigger_payment_warning(text: str) -> None:
    res = analyze_job_posting(_make_payload(job_description=text))
    assert "deposit" not in _flagged_phrases(res)
    assert "Upfront Payment / Financial Red Flag" not in _warning_titles(res)


def test_direct_deposit_does_not_hide_separate_upfront_deposit() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description=(
                "Employees are paid via direct deposit. "
                "Candidates must pay a $200 deposit before receiving equipment."
            )
        )
    )
    assert "deposit" in _flagged_phrases(res)
    assert "Upfront Payment / Financial Red Flag" in _warning_titles(res)


# ---------------------------------------------------------------------------
# 5. Standalone word-boundary matching & embedded substring false matches
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,phrase",
    [
        ("Our resurgent engineering team builds detergent analytics.", "urgent"),
        ("Payments were deposited into the depository account.", "deposit"),
        ("We evaluate busdtoken liquidity metrics for institutional desks.", "usdt"),
        ("Check the telegrams archive and whatsappify integration.", "telegram"),
        ("Check the telegrams archive and whatsappify integration.", "whatsapp"),
        ("Use zellemetry monitoring across distributed services.", "zelle"),
        ("Handle prebitcoin cryptography research.", "bitcoin"),
    ],
)
def test_embedded_substrings_do_not_match(text: str, phrase: str) -> None:
    assert _has_active_keyword(text.lower(), phrase) is False
    res = analyze_job_posting(_make_payload(job_description=text))
    assert phrase not in _flagged_phrases(res)


@pytest.mark.parametrize(
    "text,phrase",
    [
        ("Urgent hiring for a remote analyst.", "urgent"),
        ("Urgent: apply before Friday.", "urgent"),
        ("Weekly payouts via (USDT).", "usdt"),
        ("Contact our recruiter on Telegram!", "telegram"),
        ("Message hr via WhatsApp.", "whatsapp"),
        ("Send funds through Zelle.", "zelle"),
    ],
)
def test_standalone_keywords_with_punctuation_match(text: str, phrase: str) -> None:
    assert _has_active_keyword(text.lower(), phrase) is True
    res = analyze_job_posting(_make_payload(job_description=text))
    assert phrase in _flagged_phrases(res)


# ---------------------------------------------------------------------------
# 6. Telegram & WhatsApp consistency across keywords, contact risk & warnings
# ---------------------------------------------------------------------------


def test_negated_telegram_and_whatsapp_skip_off_platform_warning_and_risk() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description=(
                "We never conduct interviews via WhatsApp or Telegram "
                "and never ask applicants for money."
            )
        )
    )
    phrases = _flagged_phrases(res)
    assert "telegram" not in phrases
    assert "whatsapp" not in phrases
    assert "Off-Platform Communication Channel" not in _warning_titles(res)
    assert _factor_score(res, "Contact Channel Risk") == 10


def test_embedded_telegram_substring_skips_off_platform_warning_and_risk() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description="Maintain legacy telegrams logs and whatsappbot webhooks."
        )
    )
    assert "telegram" not in _flagged_phrases(res)
    assert "whatsapp" not in _flagged_phrases(res)
    assert "Off-Platform Communication Channel" not in _warning_titles(res)
    assert _factor_score(res, "Contact Channel Risk") == 10


def test_active_telegram_sets_keyword_contact_risk_and_warning() -> None:
    res = analyze_job_posting(
        _make_payload(
            job_description=(
                "We never use WhatsApp. However, contact our hiring manager on Telegram."
            )
        )
    )
    phrases = _flagged_phrases(res)
    assert "whatsapp" not in phrases
    assert "telegram" in phrases
    assert "Off-Platform Communication Channel" in _warning_titles(res)
    assert _factor_score(res, "Contact Channel Risk") == 84
