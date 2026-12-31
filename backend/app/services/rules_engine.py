"""Deterministic rules-only job scam risk analysis engine.

IMPORTANT:
- This module uses transparent, rule-based heuristics only.
- It does NOT run a trained ML model and does NOT fabricate ML confidence or
  accuracy metrics.
- In URL mode, only submitted URL metadata is inspected; external webpages are
  never fetched and no job description is fabricated.
"""

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

from app.models.analysis_model import (
    CLASSIFICATION_GENUINE,
    CLASSIFICATION_HIGH_RISK,
    CLASSIFICATION_SUSPICIOUS,
    SOURCE_TYPE_URL,
)
from app.services.job_parser import parse_job_posting

KEYWORD_RULES: tuple[dict[str, Any], ...] = (
    {"phrase": "registration fee", "category": "Payment Demand", "severity": "high", "impact": 24},
    {"phrase": "advance payment", "category": "Payment Demand", "severity": "high", "impact": 22},
    {"phrase": "training fee", "category": "Payment Demand", "severity": "high", "impact": 22},
    {"phrase": "training bond", "category": "Payment Demand", "severity": "high", "impact": 19},
    {"phrase": "processing fee", "category": "Payment Demand", "severity": "high", "impact": 20},
    {"phrase": "activation fee", "category": "Payment Demand", "severity": "high", "impact": 20},
    {"phrase": "security deposit", "category": "Payment Demand", "severity": "high", "impact": 18},
    {"phrase": "background check fee", "category": "Payment Demand", "severity": "high", "impact": 18},
    {"phrase": "deposit", "category": "Payment Demand", "severity": "medium", "impact": 12},
    {"phrase": "guaranteed employment", "category": "Unrealistic Promise", "severity": "high", "impact": 18},
    {"phrase": "guaranteed income", "category": "Unrealistic Promise", "severity": "high", "impact": 18},
    {"phrase": "guaranteed salary", "category": "Unrealistic Promise", "severity": "high", "impact": 18},
    {"phrase": "no experience required", "category": "Too Good To Be True", "severity": "medium", "impact": 9},
    {"phrase": "zero skills", "category": "Too Good To Be True", "severity": "medium", "impact": 11},
    {"phrase": "wire transfer", "category": "Untraceable Payment", "severity": "high", "impact": 17},
    {"phrase": "crypto wallet", "category": "Untraceable Payment", "severity": "high", "impact": 18},
    {"phrase": "usdt", "category": "Untraceable Payment", "severity": "high", "impact": 16},
    {"phrase": "bitcoin", "category": "Untraceable Payment", "severity": "high", "impact": 16},
    {"phrase": "gift card", "category": "Untraceable Payment", "severity": "high", "impact": 22},
    {"phrase": "cashier check", "category": "Check Fraud Pattern", "severity": "high", "impact": 24},
    {"phrase": "western union", "category": "Untraceable Payment", "severity": "high", "impact": 18},
    {"phrase": "moneygram", "category": "Untraceable Payment", "severity": "high", "impact": 18},
    {"phrase": "zelle", "category": "Untraceable Payment", "severity": "high", "impact": 14},
    {"phrase": "telegram", "category": "Off-Platform Channel", "severity": "high", "impact": 14},
    {"phrase": "whatsapp", "category": "Off-Platform Channel", "severity": "medium", "impact": 11},
    {"phrase": "urgent", "category": "Urgency Tactic", "severity": "low", "impact": 5},
    {"phrase": "urgent requirement", "category": "Urgency Tactic", "severity": "low", "impact": 5},
    {"phrase": "urgent joining", "category": "Urgency Tactic", "severity": "low", "impact": 6},
    {"phrase": "immediate start", "category": "Urgency Tactic", "severity": "low", "impact": 6},
    {"phrase": "immediate joining", "category": "Urgency Tactic", "severity": "low", "impact": 6},
    {"phrase": "join immediately", "category": "Urgency Tactic", "severity": "low", "impact": 6},
    {"phrase": "apply immediately", "category": "Urgency Tactic", "severity": "low", "impact": 5},
    {"phrase": "instant hiring", "category": "Urgency Tactic", "severity": "low", "impact": 6},
    {"phrase": "immediate hiring", "category": "Urgency Tactic", "severity": "low", "impact": 6},
    {"phrase": "limited slots", "category": "Urgency Tactic", "severity": "low", "impact": 7},
    {"phrase": "same day offer", "category": "Urgency Tactic", "severity": "low", "impact": 9},
    {"phrase": "offer on the spot", "category": "Urgency Tactic", "severity": "low", "impact": 9},
    {"phrase": "unlimited earning", "category": "Unrealistic Promise", "severity": "medium", "impact": 14},
    {"phrase": "unlimited income", "category": "Unrealistic Promise", "severity": "medium", "impact": 14},
    {"phrase": "easy money", "category": "Unrealistic Promise", "severity": "high", "impact": 16},
    {"phrase": "fast cash", "category": "Unrealistic Promise", "severity": "high", "impact": 16},
    {"phrase": "id photo", "category": "Identity Theft Risk", "severity": "high", "impact": 16},
    {"phrase": "forward parcels", "category": "Reshipping Mule Pattern", "severity": "high", "impact": 22},
    {"phrase": "forward orders", "category": "Reshipping Mule Pattern", "severity": "high", "impact": 20},
    {"phrase": "bank account", "category": "Sensitive Data Request", "severity": "high", "impact": 18},
    {"phrase": "social security", "category": "Identity Theft Risk", "severity": "high", "impact": 24},
)

FREE_EMAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "yahoo.com",
        "outlook.com",
        "hotmail.com",
        "aol.com",
        "protonmail.com",
        "icloud.com",
    }
)

URL_SHORTENERS = frozenset(
    {
        "bit.ly",
        "tinyurl.com",
        "t.co",
        "rb.gy",
        "goo.gl",
        "shorturl.at",
        "is.gd",
        "ow.ly",
        "cutt.ly",
        "lnkd.in",
        "rebrand.ly",
        "buff.ly",
        "t.ly",
    }
)

SUSPICIOUS_TLDS = (
    ".xyz",
    ".top",
    ".click",
    ".biz",
    ".loan",
    ".work",
    ".online",
    ".site",
    ".monster",
)

# Legitimate third-party ATS / recruiting platforms matched by exact domain or subdomain.
TRUSTED_ATS_DOMAINS = frozenset(
    {
        "greenhouse.io",
        "lever.co",
        "workday.com",
        "myworkdayjobs.com",
        "ashbyhq.com",
        "smartrecruiters.com",
        "icims.com",
        "jobvite.com",
        "bamboohr.com",
        "recruitee.com",
        "linkedin.com",
        "indeed.com",
        "naukri.com",
        "glassdoor.com",
        "wellfound.com",
        "ziprecruiter.com",
    }
)

# Common multi-part public suffixes for organizational domain normalization.
_MULTI_PART_PUBLIC_SUFFIXES = frozenset(
    {
        "co.uk",
        "org.uk",
        "gov.uk",
        "ac.uk",
        "co.in",
        "org.in",
        "gov.in",
        "net.in",
        "ac.in",
        "com.au",
        "org.au",
        "net.au",
        "co.nz",
        "co.jp",
        "com.br",
        "com.sg",
        "com.mx",
        "co.za",
    }
)

_TLD_SUPPORTING_PENALTY = 18
_PUNYCODE_SUPPORTING_PENALTY = 20
_APP_LINK_MISMATCH_PENALTY = 24

# Clause-scoped keyword matching & negation helpers (Phase 6B-2)
_CLAUSE_BREAK_RE = re.compile(
    r"[.!?;:\n()\[\]—–]|\b(?:but|however|except|although|though|yet|whereas|unless|instead|nonetheless|nevertheless)\b",
    re.IGNORECASE,
)
_NEGATION_CUE_RE = re.compile(
    r"\b(?:no|not|never|without|zero|neither|nor|cannot|can't|won't|don't|doesn't|didn't|"
    r"do\s+not|does\s+not|did\s+not|will\s+not|would\s+not|should\s+not|must\s+not|"
    r"strictly\s+prohibit(?:ed|s)?|free\s+of)\b",
    re.IGNORECASE,
)
# Prevent non-payment qualifiers (e.g. "no experience required") from negating a later payment demand.
_CLOSED_NON_PAYMENT_RE = re.compile(
    r"\b(?:no|zero|without)\s+(?:prior\s+|previous\s+)?(?:experience|skills?|degree|qualifications?|background|upfront\s+costs?|costs?)\b",
    re.IGNORECASE,
)
_DEMAND_VERB_RE = re.compile(
    r"\b(?:pay|paying|paid|send|sending|submit|(?<!wire\s)transfer|cover|charge|charging|buy|purchase|remit|wire(?!\s+transfer\b)|fund|deposit)\b",
    re.IGNORECASE,
)
_LIST_GLUE_ONLY_RE = re.compile(
    r"^\s*(?:(?:and|or|nor|any|a|an|the|upfront|refundable|additional|hidden|small|one-time|either)\b\s*)*$",
    re.IGNORECASE,
)
_DIRECT_DEPOSIT_PREFIX_RE = re.compile(r"\bdirect[\s-]+$", re.IGNORECASE)
_NEGATION_LOOKBACK_CHARS = 120
_DIRECT_SEGMENT_MAX_WORDS = 12


def _compile_phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Compile a case-insensitive alphanumeric word-boundary pattern for a phrase."""
    tokens = [re.escape(part) for part in phrase.strip().split()]
    body = r"\s+".join(tokens)
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])", re.IGNORECASE)


_KEYWORD_PATTERNS: dict[str, re.Pattern[str]] = {
    rule["phrase"]: _compile_phrase_pattern(rule["phrase"]) for rule in KEYWORD_RULES
}


def _is_direct_deposit_occurrence(text: str, match_start: int, phrase: str) -> bool:
    """Return True when bare 'deposit' is part of payroll phrase 'direct deposit'."""
    if phrase != "deposit":
        return False
    prefix = text[max(0, match_start - 20) : match_start]
    return bool(_DIRECT_DEPOSIT_PREFIX_RE.search(prefix))


def _segment_has_direct_negation(segment: str) -> bool:
    """Return True when a single comma-free segment directly negates the following phrase."""
    words = segment.strip().split()
    if len(words) > _DIRECT_SEGMENT_MAX_WORDS:
        segment = " ".join(words[-_DIRECT_SEGMENT_MAX_WORDS:])
    cue_matches = list(_NEGATION_CUE_RE.finditer(segment))
    if not cue_matches:
        return False
    last_cue = cue_matches[-1]
    tail = segment[last_cue.start() :]
    if _CLOSED_NON_PAYMENT_RE.search(tail):
        return False
    return True


def _is_clause_negated(text: str, match_start: int) -> bool:
    """Return True if a keyword occurrence is negated within the same clause.

    - Hard stops at sentence/clause punctuation and contrast terms (but, however, except, ...).
    - Supports negated comma-separated noun lists (e.g. 'never ask for X, Y, or Z')
      without allowing closed qualifiers ('no experience required, ...') or new
      demand verbs ('..., pay a registration fee') to be falsely suppressed.
    """
    window_start = max(0, match_start - _NEGATION_LOOKBACK_CHARS)
    prefix = text[window_start:match_start]

    breaks = list(_CLAUSE_BREAK_RE.finditer(prefix))
    clause = prefix[breaks[-1].end() :] if breaks else prefix

    segments = clause.split(",")
    current_seg = segments[-1]
    if _segment_has_direct_negation(current_seg):
        return True

    # Allow cross-comma inheritance ONLY inside a negated noun list.
    if len(segments) >= 2 and _LIST_GLUE_ONLY_RE.match(current_seg):
        for prev_seg in reversed(segments[:-1]):
            if _segment_has_direct_negation(prev_seg):
                return True
            if _CLOSED_NON_PAYMENT_RE.search(prev_seg):
                return False
            # If an intervening list item is very wordy or contains a demand verb, stop propagating.
            if len(prev_seg.strip().split()) > 6 or _DEMAND_VERB_RE.search(prev_seg):
                return False
    return False


def _has_active_keyword(text: str, phrase: str) -> bool:
    """Return True if phrase has at least one non-negated, boundary-safe match.

    Scans all occurrences so an earlier disclaimer or 'direct deposit' never hides
    a genuine suspicious demand appearing elsewhere in the same posting.
    """
    pattern = _KEYWORD_PATTERNS.get(phrase)
    if pattern is None:
        pattern = _compile_phrase_pattern(phrase)
    for match in pattern.finditer(text):
        start = match.start()
        if _is_direct_deposit_occurrence(text, start, phrase):
            continue
        if _is_clause_negated(text, start):
            continue
        return True
    return False

_HOURLY_REGEX = re.compile(r"\$\s*(\d+(?:,\d+)?)\s*/?\s*(?:hr|hour)", re.IGNORECASE)
_DAILY_REGEX = re.compile(r"\$\s*(\d+(?:,\d+)?)\s*/?\s*day", re.IGNORECASE)
_BARE_NUMERIC_SALARY_RE = re.compile(r"^[\d,.\s\-–—]+(?:to[\d,.\s]+)?$", re.IGNORECASE)
_ENTRY_ROLE_REGEX = re.compile(
    r"data entry|assistant|intern|survey|ad review|no experience", re.IGNORECASE
)


def _normalize_host(host: str | None) -> str:
    """Normalize a hostname safely (lowercase, no trailing dot, no leading 'www.')."""
    if not host:
        return ""
    return host.strip().lower().rstrip(".").removeprefix("www.")


def _extract_host(url_str: str | None) -> str:
    """Return normalized lowercase hostname without leading 'www.'."""
    if not url_str:
        return ""
    parsed = urlparse(url_str)
    return _normalize_host(parsed.hostname)


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _has_punycode_label(host: str) -> bool:
    """Return True when any DNS label uses punycode/IDN encoding (xn--)."""
    return any(label.startswith("xn--") for label in host.split(".") if label)


def _extract_org_domain(host: str) -> str:
    """Extract the organizational domain, respecting common multi-part suffixes."""
    normalized = _normalize_host(host)
    if not normalized or _is_ip_literal(normalized):
        return normalized
    labels = [label for label in normalized.split(".") if label]
    if len(labels) <= 2:
        return normalized
    last_two = ".".join(labels[-2:])
    if last_two in _MULTI_PART_PUBLIC_SUFFIXES and len(labels) >= 3:
        return ".".join(labels[-3:])
    return last_two


def _domains_match(domain_a: str, domain_b: str) -> bool:
    """Return True when two hosts represent the same organizational domain."""
    norm_a = _normalize_host(domain_a)
    norm_b = _normalize_host(domain_b)
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    if _is_ip_literal(norm_a) or _is_ip_literal(norm_b):
        return False
    return _extract_org_domain(norm_a) == _extract_org_domain(norm_b)


def _is_trusted_ats_host(host: str) -> bool:
    """Match trusted ATS platforms strictly by exact domain or legitimate subdomain."""
    normalized = _normalize_host(host)
    if not normalized or _is_ip_literal(normalized):
        return False
    return any(
        normalized == domain or normalized.endswith(f".{domain}")
        for domain in TRUSTED_ATS_DOMAINS
    )


def _is_shortener_host(host: str) -> bool:
    """Match known URL shorteners strictly by exact domain or legitimate subdomain."""
    normalized = _normalize_host(host)
    if not normalized or _is_ip_literal(normalized):
        return False
    return any(
        normalized == domain or normalized.endswith(f".{domain}")
        for domain in URL_SHORTENERS
    )


def _url_dedup_key(url: str) -> tuple[str, str, int | None, str]:
    """Build a normalized deduplication key for supplied URLs."""
    parsed = urlparse(url)
    try:
        port = parsed.port
    except ValueError:
        port = None
    return (
        parsed.scheme.lower(),
        _normalize_host(parsed.hostname),
        port,
        parsed.path or "/",
    )


def _classify_score(score: int) -> str:
    if score >= 70:
        return CLASSIFICATION_HIGH_RISK
    if score >= 40:
        return CLASSIFICATION_SUSPICIOUS
    return CLASSIFICATION_GENUINE


def _analyze_keywords(lower_text: str) -> tuple[list[dict[str, Any]], int]:
    flagged: list[dict[str, Any]] = []
    total_impact = 0
    for rule in KEYWORD_RULES:
        if _has_active_keyword(lower_text, rule["phrase"]):
            flagged.append(dict(rule))
            total_impact += rule["impact"]
    return flagged, min(98, total_impact)


def _analyze_url_metadata(
    link: str | None,
    *,
    website_url: str | None = None,
    application_url: str | None = None,
    job_url: str | None = None,
) -> dict[str, Any]:
    """Inspect metadata of all supplied URLs without fetching external webpages."""
    candidates: list[str] = []
    seen_keys: set[tuple[str, str, int | None, str]] = set()
    for candidate in (link, website_url, application_url, job_url):
        if not candidate:
            continue
        key = _url_dedup_key(candidate)
        if key not in seen_keys:
            seen_keys.add(key)
            candidates.append(candidate)

    if not candidates:
        return {
            "has_link": False,
            "host": "",
            "is_https": False,
            "is_http": False,
            "is_shortener": False,
            "suspicious_tld": False,
            "is_ip": False,
            "has_userinfo": False,
            "excessive_hyphens": False,
            "has_punycode": False,
            "punycode_corroborated": False,
            "has_non_standard_port": False,
            "non_standard_ports": [],
            "app_link_mismatch": False,
            "app_link_trusted_ats": False,
            "app_host": "",
            "job_url_mismatch": False,
            "job_host": "",
            "website_host": "",
            "score": 25,
        }

    is_https = False
    is_http = False
    is_shortener = False
    suspicious_tld = False
    is_ip = False
    has_userinfo = False
    excessive_hyphens = False
    has_punycode = False
    has_non_standard_port = False
    non_standard_ports: list[int] = []
    primary_host = ""
    base_max_score = 0
    per_url_records: list[dict[str, Any]] = []

    for idx, url in enumerate(candidates):
        parsed = urlparse(url)
        host = _normalize_host(parsed.hostname)
        if idx == 0:
            primary_host = host
        try:
            port = parsed.port
        except ValueError:
            port = None
        url_https = parsed.scheme.lower() == "https"
        url_http = parsed.scheme.lower() == "http"
        url_shortener = _is_shortener_host(host)
        url_sus_tld = any(host.endswith(tld) for tld in SUSPICIOUS_TLDS)
        url_ip = _is_ip_literal(host)
        url_userinfo = "@" in (parsed.netloc or "")
        # Exclude the 'xn--' ACE prefix so punycode encoding hyphens are not double-counted.
        non_ace_hyphen_count = sum(
            (label[4:] if label.startswith("xn--") else label).count("-")
            for label in host.split(".")
        )
        url_hyphens = non_ace_hyphen_count >= 3
        url_punycode = _has_punycode_label(host)
        url_non_standard_port = port is not None and port not in (80, 443)

        item_score = 8 if url_https else 12
        if url_http:
            item_score += 30
        if url_shortener:
            item_score += 38
        if url_sus_tld:
            item_score += _TLD_SUPPORTING_PENALTY
        if url_ip:
            item_score += 36
        if url_userinfo:
            item_score += 32
        if url_hyphens:
            item_score += 14

        is_https = is_https or url_https
        is_http = is_http or url_http
        is_shortener = is_shortener or url_shortener
        suspicious_tld = suspicious_tld or url_sus_tld
        is_ip = is_ip or url_ip
        has_userinfo = has_userinfo or url_userinfo
        excessive_hyphens = excessive_hyphens or url_hyphens
        has_punycode = has_punycode or url_punycode
        if url_non_standard_port and port is not None:
            has_non_standard_port = True
            if port not in non_standard_ports:
                non_standard_ports.append(port)
        if item_score > base_max_score:
            base_max_score = item_score

        per_url_records.append(
            {
                "host": host,
                "punycode": url_punycode,
                "has_own_risk": any(
                    (
                        url_http,
                        url_shortener,
                        url_sus_tld,
                        url_ip,
                        url_userinfo,
                        url_hyphens,
                    )
                ),
            }
        )

    website_host = _extract_host(website_url)
    app_host = _extract_host(application_url)
    job_host = _extract_host(job_url)

    app_link_trusted_ats = bool(app_host and _is_trusted_ats_host(app_host))
    app_is_shortener = bool(app_host and _is_shortener_host(app_host))
    app_link_mismatch = bool(
        website_host
        and app_host
        and not _domains_match(website_host, app_host)
        and not app_link_trusted_ats
        and not app_is_shortener
    )

    job_is_trusted_ats = bool(job_host and _is_trusted_ats_host(job_host))
    job_is_shortener = bool(job_host and _is_shortener_host(job_host))
    job_url_mismatch = bool(
        website_host
        and job_host
        and not _domains_match(website_host, job_host)
        and not job_is_trusted_ats
        and not job_is_shortener
    )

    score = base_max_score
    if app_link_mismatch or job_url_mismatch:
        score += _APP_LINK_MISMATCH_PENALTY

    # Scope punycode corroboration strictly to the SAME URL (either its own
    # metadata risk or a domain mismatch triggered by that specific URL).
    punycode_corroborated = any(
        rec["punycode"]
        and (
            rec["has_own_risk"]
            or (app_link_mismatch and rec["host"] == app_host)
            or (job_url_mismatch and rec["host"] == job_host)
        )
        for rec in per_url_records
    )
    if punycode_corroborated:
        score += _PUNYCODE_SUPPORTING_PENALTY

    return {
        "has_link": True,
        "host": primary_host,
        "is_https": is_https,
        "is_http": is_http,
        "is_shortener": is_shortener,
        "suspicious_tld": suspicious_tld,
        "is_ip": is_ip,
        "has_userinfo": has_userinfo,
        "excessive_hyphens": excessive_hyphens,
        "has_punycode": has_punycode,
        "punycode_corroborated": punycode_corroborated,
        "has_non_standard_port": has_non_standard_port,
        "non_standard_ports": non_standard_ports,
        "app_link_mismatch": app_link_mismatch,
        "app_link_trusted_ats": app_link_trusted_ats or job_is_trusted_ats,
        "app_host": app_host,
        "job_url_mismatch": job_url_mismatch,
        "job_host": job_host,
        "website_host": website_host,
        "score": min(98, score),
    }


def _analyze_email(contact_email: str | None, website_domain: str, is_url_mode: bool) -> dict[str, Any]:
    if not contact_email:
        return {
            "domain": "",
            "is_free": False,
            "matches_domain": False,
            "mismatch": False,
            "score": 15 if is_url_mode else 35,
        }

    email_domain = contact_email.split("@", 1)[1].lower().strip()
    is_free = email_domain in FREE_EMAIL_DOMAINS
    matches = _domains_match(email_domain, website_domain) if website_domain else False
    mismatch = bool(website_domain and not matches)

    if is_free:
        score = 82
    elif mismatch:
        score = 70
    elif matches:
        score = 6
    else:
        score = 24

    return {
        "domain": email_domain,
        "is_free": is_free,
        "matches_domain": matches,
        "mismatch": mismatch,
        "score": score,
    }


def _analyze_salary(salary_range: str | None, lower_text: str) -> tuple[int, str | None, bool, str | None]:
    """Analyze salary claims without imposing universal regional salary caps.

    Returns:
        (salary_score, high_risk_warning, is_ambiguous, ambiguous_warning)
    """
    salary_str = (salary_range or "").strip()
    salary_lower = salary_str.lower()
    is_entry_role = bool(_ENTRY_ROLE_REGEX.search(lower_text))
    has_guaranteed = "guaranteed" in salary_lower

    daily_match = _DAILY_REGEX.search(salary_str)
    if daily_match:
        amount = int(daily_match.group(1).replace(",", ""))
        if amount >= 200:
            return (
                90,
                f"Advertised daily rate (${amount}/day) is unusually high and common in task scams.",
                False,
                None,
            )

    hourly_match = _HOURLY_REGEX.search(salary_str)
    if hourly_match:
        amount = int(hourly_match.group(1).replace(",", ""))
        if amount >= 40 and is_entry_role:
            return (
                88,
                f"Hourly pay (${amount}/hr) appears unusually inflated for an entry-level role.",
                False,
                None,
            )

    if has_guaranteed:
        return (
            76,
            "Compensation description claims 'guaranteed' pay without formal verification.",
            False,
            None,
        )

    if salary_str and any(ch.isdigit() for ch in salary_str) and _BARE_NUMERIC_SALARY_RE.match(salary_str):
        return (
            32,
            None,
            True,
            (
                f'Salary value "{salary_str}" does not specify a currency or pay period '
                "(e.g., monthly, annual, or hourly)."
            ),
        )

    return (10 if salary_str else 15), None, False, None


def _extract_entities(
    validated: dict[str, Any], lower_text: str, is_url_mode: bool
) -> dict[str, Any]:
    """Delegate entity extraction to the dedicated deterministic job_parser module."""
    del lower_text, is_url_mode
    return parse_job_posting(validated)


def analyze_job_posting(validated: dict[str, Any]) -> dict[str, Any]:
    """Run deterministic rules-only analysis on a validated job payload."""
    is_url_mode = validated["source_type"] == SOURCE_TYPE_URL
    primary_link = (
        validated["job_url"]
        or validated["application_link"]
        or validated["website"]
    )
    website_domain = _extract_host(validated["website"] or validated["job_url"])

    combined_text = " ".join(
        part
        for part in (
            validated["job_title"] or "",
            validated["company_name"] or "",
            validated["salary_range"] or "",
            validated["job_description"] or "",
        )
        if part
    )
    lower_text = combined_text.lower()

    # 1. Keyword rule scan (text-based only when text is provided)
    flagged_keywords, keyword_score = _analyze_keywords(lower_text) if lower_text else ([], 0)

    # 2. URL metadata inspection across all supplied URLs (no external fetching)
    url_info = _analyze_url_metadata(
        primary_link,
        website_url=validated["website"],
        application_url=validated["application_link"],
        job_url=validated["job_url"],
    )

    # 3. Email vs website domain inspection
    email_info = _analyze_email(validated["contact_email"], website_domain, is_url_mode)

    # 4. Salary anomaly check
    salary_score, salary_warning, salary_ambiguous, ambiguous_salary_warning = _analyze_salary(
        validated["salary_range"], lower_text
    )

    # 5. Extract entities (reused for incomplete-information advisory)
    entities = _extract_entities(validated, lower_text, is_url_mode)

    # 5. Communication channel risk (boundary- and negation-aware)
    has_off_platform = bool(
        lower_text
        and (
            _has_active_keyword(lower_text, "telegram")
            or _has_active_keyword(lower_text, "whatsapp")
        )
    )
    if has_off_platform:
        contact_risk = 84
    elif email_info["is_free"]:
        contact_risk = 64
    elif url_info["is_http"]:
        contact_risk = 58
    else:
        contact_risk = 10

    # Composite rules-only risk score (0-100)
    has_payment_flag = any(
        kw["category"] in {"Payment Demand", "Untraceable Payment", "Check Fraud Pattern"}
        for kw in flagged_keywords
    )

    if is_url_mode and not validated["job_description"]:
        raw_score = (
            url_info["score"] * 0.65
            + email_info["score"] * 0.20
            + contact_risk * 0.15
        )
    else:
        raw_score = (
            keyword_score * 0.42
            + url_info["score"] * 0.23
            + email_info["score"] * 0.15
            + salary_score * 0.12
            + contact_risk * 0.08
        )
        # Combined financial demand + unverified contact channel elevates risk.
        if has_payment_flag and (
            email_info["is_free"] or email_info["mismatch"] or has_off_platform
        ):
            raw_score += 12

    risk_score = max(0, min(100, round(raw_score)))
    classification = _classify_score(risk_score)

    # Build warnings
    warnings: list[dict[str, str]] = []
    payment_hits = [
        kw["phrase"]
        for kw in flagged_keywords
        if kw["category"] in {"Payment Demand", "Untraceable Payment", "Check Fraud Pattern"}
    ]
    if payment_hits:
        sample = ", ".join(f'"{phrase}"' for phrase in payment_hits[:3])
        warnings.append(
            {
                "title": "Upfront Payment / Financial Red Flag",
                "detail": (
                    f"Detected suspicious payment references ({sample}). "
                    "Legitimate employers never ask candidates to pay fees or handle transfers."
                ),
                "severity": "high",
            }
        )

    if salary_warning:
        warnings.append(
            {
                "title": "Unrealistic Salary Claim",
                "detail": salary_warning,
                "severity": "high",
            }
        )
    elif ambiguous_salary_warning:
        warnings.append(
            {
                "title": "Ambiguous Salary Format",
                "detail": ambiguous_salary_warning,
                "severity": "low",
            }
        )

    if email_info["is_free"]:
        warnings.append(
            {
                "title": "Free Consumer Email Domain",
                "detail": (
                    f"Contact email uses @{email_info['domain']} instead of a corporate domain."
                ),
                "severity": "medium",
            }
        )
    elif email_info["mismatch"]:
        warnings.append(
            {
                "title": "Email and Website Domain Mismatch",
                "detail": (
                    f"Contact email (@{email_info['domain']}) does not match "
                    f"website domain ({website_domain})."
                ),
                "severity": "medium",
            }
        )

    url_issues: list[str] = []
    if url_info["is_http"]:
        url_issues.append("Uses unencrypted HTTP protocol.")
    if url_info["is_shortener"]:
        url_issues.append("Uses a URL shortener that masks the true destination.")
    if url_info["suspicious_tld"]:
        url_issues.append("Domain uses a high-abuse TLD frequently seen in phishing.")
    if url_info["is_ip"]:
        url_issues.append("URL uses a raw IP address instead of a domain name.")
    if url_info["has_userinfo"]:
        url_issues.append("URL contains an '@' userinfo segment that can obscure the real host.")
    if url_info["excessive_hyphens"]:
        url_issues.append("Domain contains an unusual number of hyphens.")
    if url_issues:
        warnings.append(
            {
                "title": "Suspicious URL Characteristics",
                "detail": " ".join(url_issues),
                "severity": "high" if (url_info["is_shortener"] or url_info["suspicious_tld"] or url_info["is_ip"] or url_info["has_userinfo"]) else "medium",
            }
        )

    if url_info["app_link_mismatch"]:
        warnings.append(
            {
                "title": "Application Link and Website Domain Mismatch",
                "detail": (
                    f"Application link ({url_info['app_host']}) uses a different domain than "
                    f"the company website ({url_info['website_host']}) and is not on the trusted "
                    "ATS platform list. This is a verification warning, not proof of fraud."
                ),
                "severity": "medium",
            }
        )

    if url_info["job_url_mismatch"] and (
        not url_info["app_link_mismatch"] or url_info["job_host"] != url_info["app_host"]
    ):
        warnings.append(
            {
                "title": "Job URL and Website Domain Mismatch",
                "detail": (
                    f"Job URL ({url_info['job_host']}) uses a different domain than "
                    f"the company website ({url_info['website_host']}) and is not on the trusted "
                    "ATS platform list. This is a verification warning, not proof of fraud."
                ),
                "severity": "medium",
            }
        )

    if url_info["has_punycode"]:
        warnings.append(
            {
                "title": "Internationalized / Punycode Domain",
                "detail": (
                    "Submitted URL contains a punycode (xn--) hostname label. Legitimate "
                    "internationalized domains exist, so verify the domain spelling carefully "
                    "before sharing personal details."
                ),
                "severity": "medium" if url_info["punycode_corroborated"] else "low",
            }
        )

    if url_info["has_non_standard_port"]:
        ports_str = ", ".join(str(p) for p in url_info["non_standard_ports"])
        warnings.append(
            {
                "title": "Non-Standard Port in URL",
                "detail": (
                    f"Submitted URL specifies a non-standard port ({ports_str}). "
                    "Legitimate career sites typically use standard HTTP/HTTPS ports (80/443); "
                    "verify this link carefully."
                ),
                "severity": "low",
            }
        )

    if has_off_platform:
        warnings.append(
            {
                "title": "Off-Platform Communication Channel",
                "detail": "Screening via Telegram or WhatsApp bypasses standard corporate recruiting channels.",
                "severity": "high",
            }
        )

    # Incomplete job information is reported strictly as unverified evidence (+0 score penalty).
    if not is_url_mode:
        description_text = (validated["job_description"] or "").strip()
        company_text = (validated["company_name"] or "").strip()
        completeness_gaps: list[str] = []
        if len(description_text) < 40 or len(description_text.split()) < 6:
            completeness_gaps.append("very short job description")
        if len(company_text) < 3:
            completeness_gaps.append("missing or incomplete company name")
        if not entities.get("skills") and not entities.get("experience") and not entities.get("responsibilities"):
            completeness_gaps.append("no role responsibilities or requirements identified")
        if not validated["salary_range"] or salary_ambiguous:
            completeness_gaps.append("missing or ambiguous salary context")

        if len(completeness_gaps) >= 2 or len(description_text) < 25:
            gap_list = ", ".join(completeness_gaps) if completeness_gaps else "limited text"
            warnings.append(
                {
                    "title": "Incomplete / Unverified Job Information",
                    "detail": (
                        f"Limited information was provided ({gap_list}). This represents "
                        "unverified evidence rather than confirmed fraud — request a full "
                        "written job description and verify the employer independently."
                    ),
                    "severity": (
                        "medium"
                        if (len(description_text) < 25 and len(completeness_gaps) >= 2)
                        else "low"
                    ),
                }
            )

    if is_url_mode:
        warnings.append(
            {
                "title": "URL Metadata Inspection Only",
                "detail": "External webpage content was not fetched in this phase; results reflect URL and supplied metadata only.",
                "severity": "low",
            }
        )

    # Verification checklist
    verification = [
        {
            "label": "HTTPS Protocol",
            "status": "fail" if url_info["is_http"] else ("pass" if url_info["is_https"] else "warn"),
            "detail": (
                "At least one submitted link uses unencrypted HTTP."
                if url_info["is_http"]
                else (
                    f"Submitted link uses HTTPS on {url_info['host']}."
                    if url_info["is_https"]
                    else "No URL was provided to check protocol encryption."
                )
            ),
        },
        {
            "label": "Corporate Email Domain Match",
            "status": (
                "pass"
                if email_info["matches_domain"]
                else ("fail" if (email_info["is_free"] or email_info["mismatch"]) else "warn")
            ),
            "detail": (
                f"Email domain (@{email_info['domain']}) matches {website_domain}."
                if email_info["matches_domain"]
                else (
                    f"Uses free email domain (@{email_info['domain']})."
                    if email_info["is_free"]
                    else (
                        f"Email (@{email_info['domain']}) does not match {website_domain}."
                        if email_info["mismatch"]
                        else "Insufficient email/website details to verify alignment."
                    )
                )
            ),
        },
        {
            "label": "URL Shortener & TLD Check",
            "status": (
                "fail"
                if (url_info["is_shortener"] or url_info["is_ip"] or url_info["has_userinfo"])
                else (
                    "warn"
                    if (
                        url_info["suspicious_tld"]
                        or url_info["app_link_mismatch"]
                        or url_info["job_url_mismatch"]
                        or url_info["has_punycode"]
                    )
                    else ("pass" if url_info["has_link"] else "warn")
                )
            ),
            "detail": (
                "Detected URL shortener, raw IP, or userinfo trick in submitted URL metadata."
                if (url_info["is_shortener"] or url_info["is_ip"] or url_info["has_userinfo"])
                else (
                    "Detected a supporting URL verification warning (TLD reputation, punycode, or domain mismatch)."
                    if (
                        url_info["suspicious_tld"]
                        or url_info["app_link_mismatch"]
                        or url_info["job_url_mismatch"]
                        or url_info["has_punycode"]
                    )
                    else (
                        "Application link uses a recognized third-party ATS platform."
                        if url_info["app_link_trusted_ats"]
                        else (
                            "No URL shortener or high-abuse TLD detected in submitted metadata."
                            if url_info["has_link"]
                            else "No URL was submitted."
                        )
                    )
                )
            ),
        },
        {
            "label": "Webpage Content Inspection",
            "status": "warn" if is_url_mode else "pass",
            "detail": (
                "Not performed (URL metadata-only mode; external fetching is disabled)."
                if is_url_mode
                else "Submitted job text was inspected with rules-based keyword checks."
            ),
        },
    ]

    feature_breakdown = [
        {"factor": "Rule-Based Scam Keywords", "score": keyword_score},
        {"factor": "URL & Domain Metadata", "score": url_info["score"]},
        {"factor": "Email Credibility", "score": email_info["score"]},
        {"factor": "Salary Anomaly Rules", "score": salary_score},
        {"factor": "Contact Channel Risk", "score": contact_risk},
    ]

    if is_url_mode:
        summary = (
            f"Rules-only URL metadata analysis scored {risk_score}/100 ({classification}). "
            "No external webpage was fetched or extracted."
        )
    elif risk_score >= 70:
        summary = (
            f"Rules-only analysis flagged high risk ({risk_score}/100) with "
            f"{len(flagged_keywords)} keyword indicator(s). Avoid sending money or sensitive data."
        )
    elif risk_score >= 40:
        summary = (
            f"Rules-only analysis flagged suspicious signals ({risk_score}/100). "
            "Independently verify the employer before proceeding."
        )
    else:
        summary = (
            f"Rules-only analysis found low risk ({risk_score}/100) in the submitted details. "
            "Always verify recruiter identity during interviews."
        )

    return {
        "risk_score": risk_score,
        "classification": classification,
        "summary": summary,
        "flagged_keywords": flagged_keywords,
        "warnings": warnings,
        "verification": verification,
        "feature_breakdown": feature_breakdown,
        "entities": entities,
    }
