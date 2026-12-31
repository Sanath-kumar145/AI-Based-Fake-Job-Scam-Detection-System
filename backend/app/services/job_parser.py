"""Deterministic, pure-Python job description parser for JobShield AI.

Extracts structured display entities from submitted job postings without
modifying validated request fields, scoring formulas, ML inputs, or API
contracts, and without performing any external network calls.
"""

from __future__ import annotations

import html
import re
from typing import Any

from app.models.analysis_model import SOURCE_TYPE_URL

MAX_SKILLS = 20
MAX_RESPONSIBILITIES = 8
MAX_FALLBACK_RESPONSIBILITIES = 5

_BLOCK_HTML_LI_RE = re.compile(r"<\s*li\b[^>]{0,200}>", re.IGNORECASE)
_BLOCK_HTML_BREAK_RE = re.compile(
    r"</?\s*(?:br|p|div|ul|ol|li|h[1-6]|tr|section|article)\b[^>]{0,200}>",
    re.IGNORECASE,
)
_ANY_HTML_TAG_RE = re.compile(r"<[^>]{0,200}>")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HORIZONTAL_WS_RE = re.compile(r"[ \t]+")
_BULLET_PREFIX_RE = re.compile(
    r"^\s*(?:[-*•–—▪▸◦·+]|\d{1,2}[.)]|\(\d{1,2}\))\s+"
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_PHONE_ONLY_RE = re.compile(r"^\+?[\d\s\-().]{7,}$")

# --- Section headers ---
_RESPONSIBILITY_HEADERS = frozenset(
    {
        "responsibilities",
        "key responsibilities",
        "job responsibilities",
        "core responsibilities",
        "primary responsibilities",
        "role responsibilities",
        "duties",
        "key duties",
        "job duties",
        "duties and responsibilities",
        "responsibilities and duties",
        "what you will do",
        "what you'll do",
        "what youll do",
        "your role",
        "your impact",
        "tasks",
        "key tasks",
        "day-to-day",
        "day to day",
        "day-to-day responsibilities",
    }
)

_SKILL_OR_REQ_HEADERS = frozenset(
    {
        "requirements",
        "key requirements",
        "job requirements",
        "minimum requirements",
        "basic requirements",
        "required skills",
        "skills",
        "skills and qualifications",
        "qualifications and skills",
        "technical skills",
        "core skills",
        "key skills",
        "tech stack",
        "technologies",
        "tools and technologies",
        "qualifications",
        "key qualifications",
        "minimum qualifications",
        "preferred qualifications",
        "required qualifications",
        "who you are",
        "what we are looking for",
        "what we're looking for",
        "what you bring",
        "must have",
        "must-have",
    }
)

_OTHER_SECTION_HEADERS = frozenset(
    {
        "about us",
        "about the company",
        "about the role",
        "about this role",
        "about the job",
        "about our team",
        "company overview",
        "job description",
        "job overview",
        "job summary",
        "summary",
        "overview",
        "benefits",
        "perks",
        "perks and benefits",
        "benefits and perks",
        "what we offer",
        "compensation",
        "compensation and benefits",
        "salary",
        "salary and benefits",
        "pay",
        "how to apply",
        "apply",
        "application process",
        "location",
        "work location",
        "job details",
        "experience",
        "education",
        "contact",
        "contact us",
        "equal opportunity",
        "equal opportunity employer",
        "note",
        "disclaimer",
    }
)

_ALL_HEADER_MAP: dict[str, str] = {
    **{h: "responsibilities" for h in _RESPONSIBILITY_HEADERS},
    **{h: "skills" for h in _SKILL_OR_REQ_HEADERS},
    **{h: "other" for h in _OTHER_SECTION_HEADERS},
}
# Longest headers first so multi-word headings match before shorter suffixes.
_INLINE_HEADER_ALTERNATION = "|".join(
    re.escape(header).replace(r"\ ", r"\s+")
    for header in sorted(_ALL_HEADER_MAP, key=len, reverse=True)
)
# Match supported section headings with a colon ONLY at start-of-line or after
# sentence/delimiter punctuation, preventing ordinary prose words from splitting.
_INLINE_HEADER_RE = re.compile(
    rf"(?:^|(?<=[.!?;|])\s+)({_INLINE_HEADER_ALTERNATION})\s*:",
    re.IGNORECASE,
)

# --- Labeled fallback patterns for title & company ---
_TITLE_LABEL_RE = re.compile(
    r"^(?:job\s+title|position|role|job\s+role|hiring\s+for|designation|opening\s+for)\s*[:\-–]\s*(.+)$",
    re.IGNORECASE,
)
_COMPANY_LABEL_RE = re.compile(
    r"^(?:company(?:\s+name)?|organization|organisation|employer|hiring\s+company)\s*[:\-–]\s*(.+)$",
    re.IGNORECASE,
)
_ABOUT_HEADING_RE = re.compile(
    r"^(?i:about)\s+([A-Z][A-Za-z0-9&.,'\- ]{1,58}):?$", re.ASCII
)
_GENERIC_ABOUT_TARGETS = frozenset(
    {
        "us",
        "me",
        "you",
        "the role",
        "this role",
        "the job",
        "this job",
        "the position",
        "this position",
        "the opportunity",
        "this opportunity",
        "the team",
        "our team",
        "the company",
        "our company",
        "this company",
        "the organization",
        "our organization",
        "the organisation",
        "our organisation",
        "our mission",
        "the project",
        "this project",
        "the department",
        "our culture",
        "the internship",
    }
)
_CORPORATE_SUFFIX_RE = re.compile(
    r"(?:inc|ltd|llc|corp|co|pvt|llp|plc|gmbh)\.$", re.IGNORECASE
)
_PROMO_OR_NON_TITLE_RE = re.compile(
    r"\b(?:urgent\s+hiring|apply\s+now|easy\s+money|fast\s+cash|join\s+immediately|"
    r"immediate\s+joining|limited\s+slots|no\s+experience|earn\s+money|"
    r"work\s+from\s+home\s+and\s+earn|click\s+here|dear\b|hello\b|hi\b|greetings\b)\b",
    re.IGNORECASE,
)
_FIELD_LABEL_WORD_RE = re.compile(
    r"\b(?:salary|compensation|location|contact|company|organization|employer)\b",
    re.IGNORECASE,
)
_ROLE_KEYWORD_RE = re.compile(
    r"\b(?:engineer|developer|programmer|architect|analyst|scientist|manager|"
    r"designer|specialist|coordinator|assistant|associate|lead|director|officer|"
    r"administrator|admin|executive|representative|technician|clerk|writer|editor|"
    r"accountant|recruiter|tester|qa|devops|sre|consultant|intern|trainee|"
    r"strategist|operator|agent|support|data\s+entry|nurse|teacher|tutor|"
    r"cashier|driver|clerk|bookkeeper|auditor|counsel|researcher)\b",
    re.IGNORECASE,
)
_GREETING_OR_BOILERPLATE_RE = re.compile(
    r"^(?:hi|hello|hey|dear|greetings|welcome|urgent|congratulations|"
    r"apply\s+now|click\s+here|thank\s+you|please\s+note|note:|we\s+are\s+an\s+equal|"
    r"equal\s+opportunity|founded\s+in|established\s+in)\b",
    re.IGNORECASE,
)

# --- Salary extraction ---
_SALARY_LABEL_RE = re.compile(
    r"(?:salary|compensation|ctc|pay(?:\s+rate|\s+range)?|package|stipend|remuneration)"
    r"(?:\s+range)?\s*[:\-–]\s*([^\n]{2,100})",
    re.IGNORECASE,
)
_CURRENCY_SYMBOLS = r"(?:₹|\$|£|€)"
_CURRENCY_CODES = r"(?:INR|USD|GBP|EUR|CAD|AUD|Rs\.?)"
_AMOUNT = r"\d+(?:,\d{2,3})*(?:\.\d+)?(?:\s*[kK])?"
_RANGE_SEP = r"\s*(?:[-–—]|to)\s*"
_PERIOD = (
    r"(?:\s*(?:per\s+(?:year|annum|month|week|hour|hr|day)"
    r"|/\s*(?:year|yr|month|mo|week|wk|hour|hr|day)"
    r"|p\.?\s*a\.?|a\s+(?:year|month|week|hour|day)"
    r"|LPA|lakhs?(?:\s+(?:per\s+(?:year|annum)|p\.?\s*a\.?))?))"
)
_NON_SALARY_FOLLOW_RE = re.compile(
    r"^\s*(?:registration|training|processing|activation|application|background\s+check|"
    r"security)?\s*(?:fee|fees|deposit|charge|charges|fine|bond|penalty)\b",
    re.IGNORECASE,
)
_EXPERIENCE_ONLY_RE = re.compile(
    r"^\s*\d+(?:\.\d+)?(?:\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?)?\+?\s*(?:years?|yrs?|months?|mos?)\b",
    re.IGNORECASE,
)

# Matches currency-prefixed amounts/ranges (e.g. ₹8–12 LPA, $60k–$80k/year, €3,000/month, £45,000/year, $25/hour, INR 12,00,000 per year).
_SALARY_CURRENCY_RE = re.compile(
    rf"(?<![A-Za-z0-9])"
    rf"(?:{_CURRENCY_SYMBOLS}\s*|{_CURRENCY_CODES}\s+)"
    rf"{_AMOUNT}"
    rf"(?:{_RANGE_SEP}(?:{_CURRENCY_SYMBOLS}\s*|{_CURRENCY_CODES}\s+)?{_AMOUNT})?"
    rf"(?:{_PERIOD})?",
    re.IGNORECASE,
)
# Matches LPA / lakh ranges even without a leading currency symbol (e.g. "8-12 LPA", "12 lakhs per annum").
_SALARY_LPA_RE = re.compile(
    rf"(?<![A-Za-z0-9])"
    rf"{_AMOUNT}"
    rf"(?:{_RANGE_SEP}{_AMOUNT})?"
    rf"\s*(?:LPA|lakhs?(?:\s+(?:per\s+(?:year|annum)|p\.?\s*a\.?))?)(?![A-Za-z])",
    re.IGNORECASE,
)
# Matches bare numbers with explicit pay period only when prefixed cleanly (e.g. "50000/month" -> skipped unless currency or labeled).
_SALARY_EXPLICIT_MONEY_WORDS_RE = re.compile(
    r"(?:₹|\$|£|€|\b(?:INR|USD|GBP|EUR|CAD|AUD|Rs\.?|LPA|lakhs?)\b)",
    re.IGNORECASE,
)

# --- Skills extraction (boundary-safe, canonical casing) ---
# Tuple of (canonical_name, regex_pattern, flags).
_SKILL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # Requested core skills
    ("JavaScript", re.compile(r"(?<![A-Za-z0-9_])JavaScript(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("TypeScript", re.compile(r"(?<![A-Za-z0-9_])TypeScript(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Java", re.compile(r"(?<![A-Za-z0-9_])Java(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Python", re.compile(r"(?<![A-Za-z0-9_])Python(?![A-Za-z0-9_])", re.IGNORECASE)),
    # Case-sensitive Go / Golang to avoid matching English words ("go", "good", "going", "Google", "logo").
    (
        "Go",
        re.compile(
            r"(?<![A-Za-z0-9+#._\-])"
            r"(?:[Gg]olang|Go(?!(?:\s+(?:to|through|ahead|back|above|beyond|live|directly|on|out|over|into|from|for|with\s+us)\b)))"
            r"(?![A-Za-z0-9+#._\-])"
        ),
    ),
    ("C++", re.compile(r"(?<![A-Za-z0-9_])C\+\+(?![A-Za-z0-9_])")),
    ("C#", re.compile(r"(?<![A-Za-z0-9_])C#(?![A-Za-z0-9_])")),
    # Strict standalone uppercase C, avoiding C-suite/C-level/Vitamin C/Plan C/Grade C.
    (
        "C",
        re.compile(
            r"(?<!Vitamin\s)(?<!Plan\s)(?<!Grade\s)(?<!Option\s)(?<!Section\s)"
            r"(?<!Schedule\s)(?<!Appendix\s)(?<!Part\s)(?<!Class\s)(?<!Type\s)"
            r"(?<![A-Za-z0-9+#._\-/])C(?![A-Za-z0-9+#._\-/])"
        ),
    ),
    ("SQL", re.compile(r"(?<![A-Za-z0-9_])SQL(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("HTML", re.compile(r"(?<![A-Za-z0-9_])HTML5?(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("CSS", re.compile(r"(?<![A-Za-z0-9_])CSS3?(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Node.js", re.compile(r"(?<![A-Za-z0-9_])Node(?:\.js|JS)(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("React", re.compile(r"(?<![A-Za-z0-9_])React(?:\.js|JS)?(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Angular", re.compile(r"(?<![A-Za-z0-9_])Angular(?:\.js|JS)?(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("MongoDB", re.compile(r"(?<![A-Za-z0-9_])MongoDB(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("PostgreSQL", re.compile(r"(?<![A-Za-z0-9_])(?:PostgreSQL|Postgres)(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("MySQL", re.compile(r"(?<![A-Za-z0-9_])MySQL(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Flask", re.compile(r"(?<![A-Za-z0-9_])Flask(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Django", re.compile(r"(?<![A-Za-z0-9_])Django(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("REST API", re.compile(r"(?<![A-Za-z0-9_])REST(?:ful)?\s+APIs?(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("AWS", re.compile(r"(?<![A-Za-z0-9_])AWS(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Azure", re.compile(r"(?<![A-Za-z0-9_])Azure(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("GCP", re.compile(r"(?<![A-Za-z0-9_])GCP(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Git", re.compile(r"(?<![A-Za-z0-9_])Git(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Docker", re.compile(r"(?<![A-Za-z0-9_])Docker(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Kubernetes", re.compile(r"(?<![A-Za-z0-9_])(?:Kubernetes|K8s)(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Machine Learning", re.compile(r"(?<![A-Za-z0-9_])Machine\s+Learning(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Artificial Intelligence", re.compile(r"(?<![A-Za-z0-9_])Artificial\s+Intelligence(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Data Analysis", re.compile(r"(?<![A-Za-z0-9_])Data\s+Analysis(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Power BI", re.compile(r"(?<![A-Za-z0-9_])Power\s*BI(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Excel", re.compile(r"(?<![A-Za-z0-9_])Excel(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("UI/UX", re.compile(r"(?<![A-Za-z0-9_])(?:UI/UX|UX/UI)(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("CI/CD", re.compile(r"(?<![A-Za-z0-9_])CI/CD(?![A-Za-z0-9_])", re.IGNORECASE)),
    (".NET", re.compile(r"(?<![A-Za-z0-9_])\.NET(?![A-Za-z0-9_])", re.IGNORECASE)),
    # Existing JobShield AI skills preserved
    ("Terraform", re.compile(r"(?<![A-Za-z0-9_])Terraform(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Spreadsheets", re.compile(r"(?<![A-Za-z0-9_])Spreadsheets?(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("HubSpot", re.compile(r"(?<![A-Za-z0-9_])HubSpot(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Salesforce", re.compile(r"(?<![A-Za-z0-9_])Salesforce(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Data Entry", re.compile(r"(?<![A-Za-z0-9_])Data\s+Entry(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Customer Support", re.compile(r"(?<![A-Za-z0-9_])Customer\s+Support(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Figma", re.compile(r"(?<![A-Za-z0-9_])Figma(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Tableau", re.compile(r"(?<![A-Za-z0-9_])Tableau(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Looker", re.compile(r"(?<![A-Za-z0-9_])Looker(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Communication", re.compile(r"(?<![A-Za-z0-9_])Communication(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Typing", re.compile(r"(?<![A-Za-z0-9_])Typing(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("Project Management", re.compile(r"(?<![A-Za-z0-9_])Project\s+Management(?![A-Za-z0-9_])", re.IGNORECASE)),
)

# --- Experience extraction ---
_COMPANY_HISTORY_RE = re.compile(
    r"\b(?:in\s+business|serving\s+(?:customers|clients|businesses|companies|users|industries)|"
    r"years?\s+ago|founded|established|in\s+operation|operating\s+for|"
    r"of\s+(?:industry\s+)?(?:excellence|history|legacy|track\s+record)|"
    r"years?\s+old|company\s+(?:has|with)\s+\d+)\b",
    re.IGNORECASE,
)
_EXP_NO_EXP_RE = re.compile(
    r"\b(?:no\s+(?:prior\s+|previous\s+)?experience(?:\s+(?:is\s+)?(?:required|needed|necessary))?|zero\s+experience)\b",
    re.IGNORECASE,
)
_EXP_FRESHER_RE = re.compile(r"\b(freshers?)\b", re.IGNORECASE)
_EXP_ENTRY_LEVEL_RE = re.compile(r"\b(entry[\s-]+level)\b", re.IGNORECASE)
_EXP_QUALIFIED_NUM_RE = re.compile(
    r"\b((?:minimum\s+(?:of\s+)?|at\s+least\s+|min\.?\s+)\d+(?:\.\d+)?"
    r"(?:\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?)?\+?\s*(?:years?|yrs?|months?|mos?))\b",
    re.IGNORECASE,
)
_EXP_RANGE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?\s*(?:years?|yrs?|months?|mos?))\b",
    re.IGNORECASE,
)
_EXP_PLUS_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\+\s*(?:years?|yrs?|months?|mos?))(?![A-Za-z])",
    re.IGNORECASE,
)
_EXP_SIMPLE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:years?|yrs?|months?|mos?))\b",
    re.IGNORECASE,
)
_EXP_CONTEXT_CUE_RE = re.compile(
    r"\b(?:experience|exp\.?|required|requirement|qualifications?|preferred|minimum|"
    r"at\s+least|hands[\s-]+on|background|internship|tenure|working\s+with)\b",
    re.IGNORECASE,
)

# --- Employment type extraction (strict word boundaries) ---
_EMPLOYMENT_TYPE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Internship", re.compile(r"\b(?:internships?|intern)\b", re.IGNORECASE)),
    ("Part-Time", re.compile(r"\bpart[\s-]+time\b", re.IGNORECASE)),
    ("Full-Time", re.compile(r"\bfull[\s-]+time\b", re.IGNORECASE)),
    ("Contract", re.compile(r"\b(?:contract(?:or)?|fixed[\s-]+term)\b", re.IGNORECASE)),
    ("Freelance", re.compile(r"\bfreelanc(?:e|er|ing)\b", re.IGNORECASE)),
    (
        "Temporary",
        re.compile(
            r"\b(?:temporary|temp\s+(?:role|position|job|worker|staff|assignment))\b",
            re.IGNORECASE,
        ),
    ),
)

# --- Conservative action-verb fallback for responsibilities ---
_ACTION_VERB_START_RE = re.compile(
    r"^(?:you\s+will\s+|the\s+candidate\s+will\s+|responsible\s+for\s+|duties\s+include\s+)?"
    r"(?:build|design|develop|maintain|manage|coordinate|analyze|analyse|create|"
    r"collaborate|support|prepare|enter|verify|monitor|assist|conduct|deliver|"
    r"implement|optimize|optimise|review|write|test|deploy|lead|drive|handle|"
    r"process|troubleshoot|resolve|communicate|document|research|track|report|"
    r"perform|ensure|execute|own|administer|automate|configure|integrate|architect|"
    r"mentor|debug|plan|oversee|operate|organize|organise|update|audit|streamline)\w*\b",
    re.IGNORECASE,
)
_PROMO_SENTENCE_RE = re.compile(
    r"\b(?:registration\s+fee|advance\s+payment|crypto\s+wallet|wire\s+transfer|"
    r"gift\s+card|telegram|whatsapp|apply\s+now|urgent\s+hiring|guaranteed\s+employment|"
    r"easy\s+money|fast\s+cash|limited\s+slots|click\s+here|equal\s+opportunity)\b",
    re.IGNORECASE,
)


def _normalize_description(raw: Any) -> str:
    """Clean HTML snippets, control chars, and whitespace while keeping line structure."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = html.unescape(raw)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _BLOCK_HTML_LI_RE.sub("\n- ", text)
    text = _BLOCK_HTML_BREAK_RE.sub("\n", text)
    text = _ANY_HTML_TAG_RE.sub(" ", text)
    text = _CONTROL_CHARS_RE.sub("", text)

    cleaned_lines: list[str] = []
    for line in text.split("\n"):
        collapsed = _HORIZONTAL_WS_RE.sub(" ", line).strip()
        cleaned_lines.append(collapsed)
    return "\n".join(cleaned_lines).strip()


def _normalize_header_key(line: str) -> str:
    """Strip markdown markers, punctuation, and whitespace from a candidate header line."""
    stripped = line.strip().lstrip("#*-–—•▪▸◦· ").rstrip(":; ").strip()
    return _HORIZONTAL_WS_RE.sub(" ", stripped).lower()


def _classify_header(line: str) -> str | None:
    """Return section category if `line` is a recognizable section heading."""
    if not line or len(line) > 65:
        return None
    # Bullet items or long sentences ending in period are not section headers.
    if _BULLET_PREFIX_RE.match(line) and not line.strip().startswith(("*", "#")):
        return None
    if line.endswith((".", "!", "?")):
        return None
    key = _normalize_header_key(line)
    if key in _RESPONSIBILITY_HEADERS:
        return "responsibilities"
    if key in _SKILL_OR_REQ_HEADERS:
        return "skills"
    if key in _OTHER_SECTION_HEADERS:
        return "other"
    return None


def _split_sections(lines: list[str]) -> dict[str, list[str]]:
    """Group description lines under recognized standalone or inline section headings."""
    sections: dict[str, list[str]] = {
        "responsibilities": [],
        "skills": [],
        "other": [],
        "preamble": [],
    }
    current = "preamble"
    for line in lines:
        if not line:
            continue
        header_type = _classify_header(line)
        if header_type is not None:
            current = header_type
            continue
        # Keep bulleted content lines intact so inline phrases inside bullets do not switch sections.
        if _BULLET_PREFIX_RE.match(line) and not line.strip().startswith(("*", "#")):
            sections[current].append(line)
            continue
        matches = list(_INLINE_HEADER_RE.finditer(line))
        if not matches:
            sections[current].append(line)
            continue
        cursor = 0
        for match in matches:
            before = line[cursor : match.start()].strip()
            if before:
                before_header = _classify_header(before)
                if before_header is not None:
                    current = before_header
                else:
                    sections[current].append(before)
            header_key = _normalize_header_key(match.group(1))
            matched_type = _ALL_HEADER_MAP.get(header_key)
            if matched_type is not None:
                current = matched_type
            cursor = match.end()
        trailing = line[cursor:].strip()
        if trailing:
            sections[current].append(trailing)
    return sections


def _is_valid_title_candidate(candidate: str) -> bool:
    cleaned = candidate.strip(" -–—:|\t")
    if not (2 <= len(cleaned) <= 100):
        return False
    if len(cleaned.split()) > 12:
        return False
    if cleaned.endswith(("?", "!")):
        return False
    if _EMAIL_RE.search(cleaned) or _URL_RE.search(cleaned) or _PHONE_ONLY_RE.match(cleaned):
        return False
    if _PROMO_OR_NON_TITLE_RE.search(cleaned):
        return False
    return True


def _extract_title(explicit_title: str | None, lines: list[str]) -> str | None:
    if explicit_title:
        return explicit_title

    for line in lines[:12]:
        match = _TITLE_LABEL_RE.match(line)
        if match:
            candidate = match.group(1).strip()
            if _is_valid_title_candidate(candidate):
                return candidate

    # Conservative standalone heading fallback on the first non-empty line only.
    for line in lines:
        if not line:
            continue
        if (
            _classify_header(line) is None
            and not _BULLET_PREFIX_RE.match(line)
            and not _COMPANY_LABEL_RE.match(line)
            and not _SALARY_LABEL_RE.match(line)
            and not _FIELD_LABEL_WORD_RE.search(line)
            and not line.endswith((":", ".", "!", "?"))
            and 3 <= len(line) <= 70
            and len(line.split()) <= 8
            and _is_valid_title_candidate(line)
            and _ROLE_KEYWORD_RE.search(line)
        ):
            return line
        break

    return None


def _is_valid_company_candidate(candidate: str) -> bool:
    cleaned = candidate.strip(" -–—:|\t")
    if cleaned.endswith(".") and not _CORPORATE_SUFFIX_RE.search(cleaned):
        cleaned = cleaned.rstrip(".")
    if not (2 <= len(cleaned) <= 80):
        return False
    if len(cleaned.split()) > 8:
        return False
    if cleaned.endswith(("?", "!", ";")):
        return False
    if _EMAIL_RE.search(cleaned) or _URL_RE.search(cleaned) or _PHONE_ONLY_RE.match(cleaned):
        return False
    if cleaned.lower() in _GENERIC_ABOUT_TARGETS:
        return False
    if _PROMO_OR_NON_TITLE_RE.search(cleaned):
        return False
    return True


def _extract_company(explicit_company: str | None, lines: list[str]) -> str | None:
    if explicit_company:
        return explicit_company

    for line in lines[:20]:
        match = _COMPANY_LABEL_RE.match(line)
        if match:
            candidate = match.group(1).strip()
            if candidate.endswith(".") and not _CORPORATE_SUFFIX_RE.search(candidate):
                candidate = candidate.rstrip(".")
            if _is_valid_company_candidate(candidate):
                return candidate

    for line in lines:
        if len(line) > 65 or _BULLET_PREFIX_RE.match(line):
            continue
        match = _ABOUT_HEADING_RE.match(line)
        if match:
            candidate = match.group(1).strip().rstrip(":")
            if candidate.lower() in _GENERIC_ABOUT_TARGETS:
                continue
            if len(candidate.split()) <= 6 and _is_valid_company_candidate(candidate):
                return candidate

    return None


def _clean_salary_fragment(fragment: str) -> str:
    return fragment.strip(" \t.,;:|")


def _extract_salary(explicit_salary: str | None, description: str, lines: list[str]) -> str | None:
    if explicit_salary:
        return explicit_salary

    if not description:
        return None

    # 1. Check explicitly labeled salary/compensation/CTC lines first.
    for line in lines:
        match = _SALARY_LABEL_RE.search(line)
        if not match:
            continue
        raw_val = _clean_salary_fragment(match.group(1))
        if not raw_val or not any(ch.isdigit() for ch in raw_val):
            continue
        if _PHONE_ONLY_RE.match(raw_val) or _EXPERIENCE_ONLY_RE.match(raw_val):
            continue
        # Stop before trailing unrelated clauses separated by " | " or " ; ".
        raw_val = re.split(r"\s+[|;]\s+", raw_val, maxsplit=1)[0].strip(" \t.,;:")
        if raw_val and len(raw_val) <= 80:
            # Prefer a clean currency/LPA match inside the labeled fragment when present.
            cur_match = _SALARY_CURRENCY_RE.search(raw_val)
            if cur_match:
                after = raw_val[cur_match.end() :]
                if not _NON_SALARY_FOLLOW_RE.match(after):
                    return _clean_salary_fragment(cur_match.group(0))
            lpa_match = _SALARY_LPA_RE.search(raw_val)
            if lpa_match:
                return _clean_salary_fragment(lpa_match.group(0))
            if _SALARY_EXPLICIT_MONEY_WORDS_RE.search(raw_val) or re.search(
                r"\d", raw_val
            ):
                return raw_val

    # 2. Scan description for unambiguous currency or LPA expressions.
    for pattern in (_SALARY_CURRENCY_RE, _SALARY_LPA_RE):
        for match in pattern.finditer(description):
            after = description[match.end() : match.end() + 40]
            if _NON_SALARY_FOLLOW_RE.match(after):
                continue
            cleaned = _clean_salary_fragment(match.group(0))
            if cleaned and not _PHONE_ONLY_RE.match(cleaned):
                return cleaned

    return None


def _match_skills_in_text(text: str) -> list[str]:
    """Return deduplicated skills matched in `text`, preserving match position order."""
    if not text:
        return []
    hits: list[tuple[int, str]] = []
    seen_lower: set[str] = set()
    for canonical, pattern in _SKILL_PATTERNS:
        key = canonical.lower()
        if key in seen_lower:
            continue
        match = pattern.search(text)
        if match:
            seen_lower.add(key)
            hits.append((match.start(), canonical))
    hits.sort(key=lambda pair: pair[0])
    return [skill for _, skill in hits[:MAX_SKILLS]]


def _extract_skills(
    explicit_title: str | None,
    description: str,
    sections: dict[str, list[str]],
) -> list[str]:
    # Prefer Requirements / Skills sections when present.
    req_text = "\n".join(sections["skills"])
    if req_text:
        section_skills = _match_skills_in_text(req_text)
        if section_skills:
            return section_skills

    # Fallback: scan description (plus explicit job title when present), never company_name/salary_range.
    fallback_parts = [part for part in (explicit_title or "", description) if part]
    if not fallback_parts:
        return []
    return _match_skills_in_text("\n".join(fallback_parts))


def _is_company_history_match(text: str, start: int, end: int) -> bool:
    """Return True when a numeric duration match describes company history, not candidate experience."""
    window = text[max(0, start - 30) : min(len(text), end + 35)]
    return bool(_COMPANY_HISTORY_RE.search(window))


def _match_experience_in_text(text: str, *, require_cue_for_simple: bool) -> str | None:
    if not text:
        return None

    m = _EXP_NO_EXP_RE.search(text)
    if m:
        phrase = _HORIZONTAL_WS_RE.sub(" ", m.group(0)).strip()
        return phrase[0].upper() + phrase[1:]

    m = _EXP_FRESHER_RE.search(text)
    if m:
        word = m.group(1)
        return word[0].upper() + word[1:].lower()

    m = _EXP_ENTRY_LEVEL_RE.search(text)
    if m:
        return "Entry-level"

    for m in _EXP_QUALIFIED_NUM_RE.finditer(text):
        if _is_company_history_match(text, m.start(), m.end()):
            continue
        val = _HORIZONTAL_WS_RE.sub(" ", m.group(1)).strip()
        return val[0].upper() + val[1:]

    for m in _EXP_RANGE_RE.finditer(text):
        if _is_company_history_match(text, m.start(), m.end()):
            continue
        return _HORIZONTAL_WS_RE.sub(" ", m.group(1)).strip()

    for m in _EXP_PLUS_RE.finditer(text):
        if _is_company_history_match(text, m.start(), m.end()):
            continue
        return _HORIZONTAL_WS_RE.sub(" ", m.group(1)).strip()

    for m in _EXP_SIMPLE_RE.finditer(text):
        if _is_company_history_match(text, m.start(), m.end()):
            continue
        if not require_cue_for_simple or _EXP_CONTEXT_CUE_RE.search(text):
            return _HORIZONTAL_WS_RE.sub(" ", m.group(1)).strip()

    return None


def _extract_experience(
    explicit_title: str | None,
    description: str,
    sections: dict[str, list[str]],
) -> str | None:
    candidate_segments: list[tuple[str, bool]] = []

    for line in sections["skills"]:
        candidate_segments.append((line, False))

    if description:
        for line in description.split("\n"):
            if not line.strip():
                continue
            for sentence in re.split(r"(?<=[.!?])\s+", line):
                s = sentence.strip()
                if s:
                    candidate_segments.append((s, True))

    if explicit_title:
        candidate_segments.append((explicit_title, True))

    for segment, require_cue in candidate_segments:
        result = _match_experience_in_text(
            segment, require_cue_for_simple=require_cue
        )
        if result:
            return result
    return None


def _clean_responsibility_item(raw_item: str) -> str:
    cleaned = _BULLET_PREFIX_RE.sub("", raw_item).strip()
    return _HORIZONTAL_WS_RE.sub(" ", cleaned).strip()


def _is_valid_responsibility(item: str) -> bool:
    if len(item) < 10 or len(item) > 260:
        return False
    if _EMAIL_RE.search(item) or _URL_RE.search(item):
        return False
    if _GREETING_OR_BOILERPLATE_RE.search(item):
        return False
    if _PROMO_SENTENCE_RE.search(item):
        return False
    return True


def _extract_responsibilities(
    description: str, sections: dict[str, list[str]]
) -> list[str]:
    resp_lines = sections["responsibilities"]
    if resp_lines:
        items: list[str] = []
        for line in resp_lines:
            is_bullet = bool(_BULLET_PREFIX_RE.match(line))
            cleaned = _clean_responsibility_item(line)
            if not cleaned:
                continue
            if is_bullet:
                if _is_valid_responsibility(cleaned):
                    items.append(cleaned)
            elif items and len(items[-1]) < 140 and not items[-1].endswith((".", "!", "?")):
                # Join wrapped continuation lines cleanly.
                merged = f"{items[-1]} {cleaned}".strip()
                if len(merged) <= 260 and not _EMAIL_RE.search(cleaned) and not _URL_RE.search(cleaned):
                    items[-1] = merged
            else:
                if _is_valid_responsibility(cleaned):
                    items.append(cleaned)
            if len(items) >= MAX_RESPONSIBILITIES:
                break
        return items

    if not description:
        return []

    # Conservative fallback: only action-oriented sentences without boilerplate/links/emails.
    fallback_items: list[str] = []
    seen_lower: set[str] = set()
    for line in description.split("\n"):
        if not line.strip():
            continue
        if _classify_header(line) is not None:
            continue
        # Handle unheaded bullet lines or sentences cleanly.
        candidates = (
            [_clean_responsibility_item(line)]
            if _BULLET_PREFIX_RE.match(line)
            else re.split(r"(?<=[.!?])\s+", line)
        )
        for cand in candidates:
            s = _clean_responsibility_item(cand)
            if len(s) < 20 or not _is_valid_responsibility(s):
                continue
            if _COMPANY_HISTORY_RE.search(s):
                continue
            if not _ACTION_VERB_START_RE.match(s):
                continue
            key = s.lower()
            if key not in seen_lower:
                seen_lower.add(key)
                fallback_items.append(s)
            if len(fallback_items) >= MAX_FALLBACK_RESPONSIBILITIES:
                return fallback_items
    return fallback_items


def _extract_employment_type(
    explicit_title: str | None, description: str
) -> str | None:
    for text in (explicit_title or "", description):
        if not text:
            continue
        for label, pattern in _EMPLOYMENT_TYPE_PATTERNS:
            if pattern.search(text):
                return label
    return None


def _parse_explicit_skills(raw_skills: str | None) -> list[str]:
    """Split user-supplied required_skills text into deduplicated display chips."""
    if not raw_skills:
        return []
    items: list[str] = []
    seen_lower: set[str] = set()
    for token in re.split(r"[,;\n]+", raw_skills):
        cleaned = _HORIZONTAL_WS_RE.sub(" ", token).strip(" \t-•*·")
        if not cleaned or len(cleaned) > 60:
            continue
        key = cleaned.lower()
        if key not in seen_lower:
            seen_lower.add(key)
            items.append(cleaned)
        if len(items) >= MAX_SKILLS:
            break
    return items


def parse_job_posting(validated: dict[str, Any]) -> dict[str, Any]:
    """Parse structured display entities from a validated job analysis payload.

    Explicit form values (`job_title`, `company_name`, `salary_range`,
    `required_skills`, `experience`) always take priority and are never
    overwritten on the caller's `validated` dict.
    """
    explicit_title = (validated.get("job_title") or "").strip() or None
    explicit_company = (validated.get("company_name") or "").strip() or None
    explicit_salary = (validated.get("salary_range") or "").strip() or None
    explicit_skills_raw = (validated.get("required_skills") or "").strip() or None
    explicit_experience = (validated.get("experience") or "").strip() or None
    is_url_mode = validated.get("source_type") == SOURCE_TYPE_URL
    normalized_description = _normalize_description(validated.get("job_description"))

    # In URL mode, never parse text-derived entities even if raw description text is passed.
    if is_url_mode:
        return {
            "title": explicit_title,
            "company": explicit_company,
            "salary": explicit_salary,
            "experience": None,
            "employment_type": None,
            "skills": [],
            "responsibilities": [],
        }

    lines = normalized_description.split("\n") if normalized_description else []
    sections = _split_sections(lines)

    title = _extract_title(explicit_title, lines)
    company = _extract_company(explicit_company, lines)
    salary = _extract_salary(explicit_salary, normalized_description, lines)
    extracted_skills = _extract_skills(explicit_title, normalized_description, sections)
    explicit_skills = _parse_explicit_skills(explicit_skills_raw)
    if explicit_skills:
        merged_skills: list[str] = []
        seen_lower: set[str] = set()
        for skill in (*explicit_skills, *extracted_skills):
            key = skill.lower()
            if key not in seen_lower:
                seen_lower.add(key)
                merged_skills.append(skill)
            if len(merged_skills) >= MAX_SKILLS:
                break
        skills = merged_skills
    else:
        skills = extracted_skills
    experience = explicit_experience or _extract_experience(
        explicit_title, normalized_description, sections
    )
    employment_type = _extract_employment_type(explicit_title, normalized_description)
    responsibilities = _extract_responsibilities(normalized_description, sections)

    return {
        "title": title,
        "company": company,
        "salary": salary,
        "experience": experience,
        "employment_type": employment_type,
        "skills": skills,
        "responsibilities": responsibilities,
    }
