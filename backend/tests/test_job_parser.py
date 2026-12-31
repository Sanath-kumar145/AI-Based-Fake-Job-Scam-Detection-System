"""Comprehensive unit tests for Phase 5B deterministic job description parser."""

import time
from typing import Any

import pytest

from app.services.job_parser import MAX_SKILLS, parse_job_posting
from app.services.rules_engine import analyze_job_posting


def _payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "source_type": "text",
        "job_title": None,
        "company_name": None,
        "website": None,
        "contact_email": None,
        "salary_range": None,
        "application_link": None,
        "job_url": None,
        "job_description": "",
    }
    base.update(overrides)
    return base


def test_explicit_form_values_take_priority_and_input_not_mutated() -> None:
    raw = _payload(
        job_title="Staff Backend Engineer",
        company_name="Explicit Corp",
        salary_range="$180,000/yr",
        job_description=(
            "Job Title: Junior Clerk\n"
            "Company: Other Org\n"
            "Salary: $30,000/yr\n"
            "Responsibilities:\n"
            "- Build reliable APIs with Python and Flask.\n"
        ),
    )
    snapshot = dict(raw)
    entities = parse_job_posting(raw)

    assert entities["title"] == "Staff Backend Engineer"
    assert entities["company"] == "Explicit Corp"
    assert entities["salary"] == "$180,000/yr"
    assert raw == snapshot


def test_labeled_fallback_extraction_for_title_company_and_salary() -> None:
    entities = parse_job_posting(
        _payload(
            job_description=(
                "Job Title: Senior Python Developer\n"
                "Company: Acme Analytics Inc.\n"
                "Compensation: INR 12,00,000 per year\n"
                "Full-time role.\n"
            )
        )
    )
    assert entities["title"] == "Senior Python Developer"
    assert entities["company"] == "Acme Analytics Inc."
    assert entities["salary"] == "INR 12,00,000 per year"
    assert entities["employment_type"] == "Full-Time"


def test_standalone_title_heading_and_about_company_heading() -> None:
    entities = parse_job_posting(
        _payload(
            job_description=(
                "Backend Software Engineer\n"
                "\n"
                "About Nimbus Labs:\n"
                "We build cloud monitoring tools for engineering teams.\n"
            )
        )
    )
    assert entities["title"] == "Backend Software Engineer"
    assert entities["company"] == "Nimbus Labs"


def test_title_and_company_reject_promotional_or_generic_lines() -> None:
    promo = parse_job_posting(
        _payload(
            job_description=(
                "URGENT HIRING! Apply now for easy money!\n"
                "About the Role:\n"
                "Send your resume today.\n"
            )
        )
    )
    assert promo["title"] is None
    assert promo["company"] is None

    unstructured = parse_job_posting(
        _payload(
            job_description=(
                "Hi there, we are growing quickly and looking for someone enthusiastic "
                "who loves working across distributed teams worldwide."
            )
        )
    )
    assert unstructured["title"] is None
    assert unstructured["company"] is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CTC: ₹8–12 LPA", "₹8–12 LPA"),
        ("Salary: ₹12,00,000 per year", "₹12,00,000 per year"),
        ("Package: $60k–$80k/year", "$60k–$80k/year"),
        ("Compensation: £45,000/year", "£45,000/year"),
        ("Monthly pay is €3,000/month for this role.", "€3,000/month"),
        ("Hourly rate: $25/hour", "$25/hour"),
        ("Offered CTC is 8-12 LPA depending on experience.", "8-12 LPA"),
        ("Annual salary USD 95,000 - 115,000 per year.", "USD 95,000 - 115,000 per year"),
        ("Pay: $50,000 - $65,000", "$50,000 - $65,000"),
    ],
)
def test_multiple_salary_formats_extracted(text: str, expected: str) -> None:
    entities = parse_job_posting(_payload(job_description=text))
    assert entities["salary"] == expected


@pytest.mark.parametrize(
    "text",
    [
        "Call us at +1-555-234-5678 or 9876543210 for details.",
        "Requirements: 3-5 years of experience in backend systems.",
        "Pay a $150 registration fee and $200 security deposit upfront.",
        "We serve over 10,000 enterprise customers across 40 countries.",
    ],
)
def test_non_salary_numbers_and_fees_not_extracted_as_salary(text: str) -> None:
    entities = parse_job_posting(_payload(job_description=text))
    assert entities["salary"] is None


def test_skill_boundary_matching_avoids_false_positives() -> None:
    entities = parse_job_posting(
        _payload(
            company_name="GoGlobal JavaScript AWS Corp",
            job_description=(
                "We are a good team going to build a great logo on Google Cloud. "
                "This internal, international initiative uses JavaScript (not the older "
                "backend language) and requires Vitamin C and Plan C awareness."
            ),
        )
    )
    assert "JavaScript" in entities["skills"]
    assert "Java" not in entities["skills"]
    assert "Go" not in entities["skills"]
    assert "C" not in entities["skills"]
    # company_name must not pollute skills extraction.
    assert "AWS" not in entities["skills"]
    assert entities["employment_type"] is None


def test_expanded_skills_section_preference_dedup_and_cap() -> None:
    entities = parse_job_posting(
        _payload(
            job_description=(
                "About Us:\n"
                "Our legacy systems historically used Tableau and Looker.\n"
                "\n"
                "Required Skills:\n"
                "- Python, python, Go, Golang, Java, JavaScript, C, C++, C#, .NET\n"
                "- SQL, HTML, CSS, Node.js, React, Angular, MongoDB, PostgreSQL\n"
                "- MySQL, Flask, Django, REST API, AWS, Azure, GCP, Git, Docker\n"
                "- Kubernetes, Machine Learning, Artificial Intelligence, Data Analysis\n"
                "- Power BI, Excel, UI/UX, CI/CD\n"
            )
        )
    )
    skills = entities["skills"]
    # Prefers Required Skills section over About Us prose.
    assert "Tableau" not in skills
    assert "Looker" not in skills
    # Cap enforced and deduplicated case-insensitively.
    assert len(skills) == MAX_SKILLS
    assert len({s.lower() for s in skills}) == len(skills)
    assert "Python" in skills
    assert "Go" in skills
    assert "C++" in skills
    assert "C#" in skills
    assert ".NET" in skills

    # Separate check for remaining expanded skills.
    data_entities = parse_job_posting(
        _payload(
            job_description=(
                "Skills:\n"
                "Flask, Django, REST API, Azure, GCP, Git, Docker, Kubernetes, "
                "Machine Learning, Artificial Intelligence, Data Analysis, "
                "Power BI, Excel, UI/UX, CI/CD, MySQL, PostgreSQL, MongoDB, Angular, Node.js"
            )
        )
    )
    expected_set = {
        "Flask",
        "Django",
        "REST API",
        "Azure",
        "GCP",
        "Git",
        "Docker",
        "Kubernetes",
        "Machine Learning",
        "Artificial Intelligence",
        "Data Analysis",
        "Power BI",
        "Excel",
        "UI/UX",
        "CI/CD",
        "MySQL",
        "PostgreSQL",
        "MongoDB",
        "Angular",
        "Node.js",
    }
    assert set(data_entities["skills"]) == expected_set


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Requires 2 years of experience in Flask.", "2 years"),
        ("Looking for 3+ years experience with React.", "3+ years"),
        ("Qualifications:\n- 3–5 years building APIs", "3–5 years"),
        ("Experience required: 2 to 4 years in QA.", "2 to 4 years"),
        ("Must have 2 yrs hands-on SQL.", "2 yrs"),
        ("Duration/Experience: 6 months internship experience.", "6 months"),
        ("Fresher candidates are welcome to apply.", "Fresher"),
        ("Freshers may apply for this role.", "Freshers"),
        ("This is an entry-level analyst position.", "Entry-level"),
        ("No experience required to start.", "No experience required"),
        ("Zero experience needed; training provided.", "Zero experience"),
        ("Minimum of 2 years with PostgreSQL required.", "Minimum of 2 years"),
        ("At least 3 years of backend engineering experience.", "At least 3 years"),
    ],
)
def test_experience_patterns_and_qualifiers(text: str, expected: str) -> None:
    entities = parse_job_posting(_payload(job_description=text))
    assert entities["experience"] == expected


def test_experience_ignores_company_history_false_positives() -> None:
    only_history = parse_job_posting(
        _payload(
            job_description=(
                "We have 20 years in business. Founded 15 years ago, our firm has "
                "30 years serving customers globally."
            )
        )
    )
    assert only_history["experience"] is None

    mixed = parse_job_posting(
        _payload(
            job_description=(
                "With 30 years serving customers, we now seek a developer with "
                "3+ years of Python experience."
            )
        )
    )
    assert mixed["experience"] == "3+ years"


@pytest.mark.parametrize(
    "header",
    [
        "Responsibilities:",
        "Key Responsibilities:",
        "Duties:",
        "What You Will Do:",
        "Your Role:",
        "Tasks:",
        "Your Impact:",
    ],
)
def test_responsibilities_section_headings_bullets_and_stop_markers(header: str) -> None:
    entities = parse_job_posting(
        _payload(
            job_description=(
                f"{header}\n"
                "- Build REST APIs with Flask and MongoDB\n"
                "* Write automated Pytest integration suites\n"
                "• Collaborate with frontend React engineers\n"
                "– Review pull requests for security issues\n"
                "▪ Monitor production error rates daily\n"
                "1. Document deployment procedures\n"
                "2) Mentor junior backend developers\n"
                "Requirements:\n"
                "- 3+ years of Python experience\n"
                "Benefits:\n"
                "- Comprehensive health insurance\n"
                "How to Apply:\n"
                "- Email jobs@company.com or visit https://company.com/careers\n"
            )
        )
    )
    items = entities["responsibilities"]
    assert len(items) == 7
    assert items[0] == "Build REST APIs with Flask and MongoDB"
    assert items[-1] == "Mentor junior backend developers"
    assert all("health insurance" not in item.lower() for item in items)
    assert all("jobs@company.com" not in item for item in items)
    assert all("3+ years" not in item for item in items)


def test_responsibilities_fallback_and_boilerplate_exclusion() -> None:
    with_actions = parse_job_posting(
        _payload(
            job_description=(
                "Hello dear candidate! Urgent hiring! Visit https://example.com or "
                "email hr@example.com. We are an equal opportunity employer. "
                "You will design and maintain scalable backend services. "
                "Collaborate with product managers to define technical specs."
            )
        )
    )
    assert len(with_actions["responsibilities"]) == 2
    assert any("design and maintain" in r.lower() for r in with_actions["responsibilities"])
    assert any("collaborate with product" in r.lower() for r in with_actions["responsibilities"])

    no_actions = parse_job_posting(
        _payload(
            job_description=(
                "Hello! Awesome opportunity! Apply now at https://example.com "
                "or write to test@example.com today!"
            )
        )
    )
    assert no_actions["responsibilities"] == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("This is a Full-Time position.", "Full-Time"),
        ("Looking for part time support staff.", "Part-Time"),
        ("Summer software internship available.", "Internship"),
        ("6-month contractor assignment.", "Contract"),
        ("Freelance graphic designer needed.", "Freelance"),
        ("Temporary warehouse coordinator role.", "Temporary"),
        ("Internal international operations team member.", None),
        ("Remote software developer working from home.", None),
    ],
)
def test_employment_type_accuracy_and_no_default_full_time(
    text: str, expected: str | None
) -> None:
    entities = parse_job_posting(_payload(job_description=text))
    assert entities["employment_type"] == expected


def test_html_snippets_and_whitespace_normalized() -> None:
    entities = parse_job_posting(
        _payload(
            job_description=(
                "<p><b>Job Title:</b>&nbsp; Data Analyst</p>"
                "<h3>Responsibilities:</h3>"
                "<ul><li>Analyze customer retention funnels using SQL</li>"
                "<li>Build executive dashboards in Power BI</li></ul>"
                "<h3>Requirements:</h3>"
                "<p>Minimum of 2 years with SQL, Excel, and Python.</p>"
            )
        )
    )
    assert entities["title"] == "Data Analyst"
    assert entities["experience"] == "Minimum of 2 years"
    assert set(entities["skills"]) >= {"SQL", "Excel", "Python"}
    assert len(entities["responsibilities"]) == 2


def test_url_mode_returns_empty_text_derived_entities() -> None:
    entities = parse_job_posting(
        _payload(
            source_type="url",
            job_url="https://example.com/jobs/python-dev",
            job_description=(
                "Job Title: Python Engineer\n"
                "Company: Secret Corp\n"
                "Salary: $120,000/yr\n"
                "Responsibilities:\n"
                "- Build APIs with Flask and PostgreSQL.\n"
            ),
        )
    )
    assert entities == {
        "title": None,
        "company": None,
        "salary": None,
        "experience": None,
        "employment_type": None,
        "skills": [],
        "responsibilities": [],
    }


def test_malformed_and_long_descriptions_are_safe_and_fast() -> None:
    malformed = parse_job_posting(
        _payload(job_description="\x00\x07!!! ??? --- === <unclosed tag")
    )
    assert malformed["title"] is None
    assert malformed["company"] is None
    assert malformed["salary"] is None
    assert malformed["experience"] is None
    assert malformed["employment_type"] is None
    assert malformed["skills"] == []
    assert malformed["responsibilities"] == []

    long_desc = (
        "Job Title: Cloud Engineer\n"
        "Responsibilities:\n"
        "- Manage Kubernetes clusters on AWS.\n"
        + ("Standard operational line without special markers. " * 380)
    )[:20_000]
    start = time.monotonic()
    entities = parse_job_posting(_payload(job_description=long_desc))
    elapsed = time.monotonic() - start
    assert elapsed < 1.0
    assert entities["title"] == "Cloud Engineer"
    assert "Kubernetes" in entities["skills"]
    assert "AWS" in entities["skills"]


def test_fallback_salary_does_not_affect_rules_salary_scoring() -> None:
    """Fallback-extracted salary stays strictly in entities, never altering _analyze_salary()."""
    payload = _payload(
        job_title="Data Entry Assistant",
        company_name="Example Co",
        website="https://example.com",
        contact_email="hr@example.com",
        salary_range=None,
        job_description="Pay: $350/day guaranteed for simple data entry tasks.",
    )
    result = analyze_job_posting(payload)
    # Display entity captures the fallback salary string.
    assert result["entities"]["salary"] == "$350/day"
    # salary_range remained None -> _analyze_salary() must NOT score it as 90/76.
    salary_factor = next(
        b for b in result["feature_breakdown"] if b["factor"] == "Salary Anomaly Rules"
    )
    assert salary_factor["score"] == 15
    assert payload["salary_range"] is None


# ---------------------------------------------------------------------------
# Phase 6C: Inline section heading parsing tests
# ---------------------------------------------------------------------------


def test_inline_responsibilities_heading_mid_paragraph() -> None:
    text = (
        "We develop software applications. "
        "Responsibilities: Manage projects and coordinate teams."
    )
    entities = parse_job_posting(_payload(job_description=text))
    assert entities["responsibilities"] == ["Manage projects and coordinate teams."]


def test_multiple_inline_headings_in_one_paragraph() -> None:
    from app.services.job_parser import _normalize_description, _split_sections

    text = (
        "We build cloud platforms. "
        "Required Skills: Python, Java. "
        "Qualifications: Bachelor's degree and 3+ years experience. "
        "Responsibilities: Design REST APIs and lead code reviews. "
        "Benefits: Comprehensive medical coverage."
    )
    sections = _split_sections(_normalize_description(text).split("\n"))
    assert sections["preamble"] == ["We build cloud platforms."]
    assert sections["skills"] == [
        "Python, Java.",
        "Bachelor's degree and 3+ years experience.",
    ]
    assert sections["responsibilities"] == ["Design REST APIs and lead code reviews."]
    assert sections["other"] == ["Comprehensive medical coverage."]

    entities = parse_job_posting(_payload(job_description=text))
    assert set(entities["skills"]) == {"Python", "Java"}
    assert entities["experience"] == "3+ years"
    assert entities["responsibilities"] == ["Design REST APIs and lead code reviews."]


def test_inline_about_company_and_job_description_headings() -> None:
    from app.services.job_parser import _normalize_description, _split_sections

    text = (
        "About the Company: We build software products. "
        "Job Description: Develop applications."
    )
    sections = _split_sections(_normalize_description(text).split("\n"))
    assert sections["preamble"] == []
    assert sections["responsibilities"] == []
    assert sections["skills"] == []
    assert sections["other"] == [
        "We build software products.",
        "Develop applications.",
    ]


def test_inline_headings_with_punctuation_and_line_breaks() -> None:
    text = (
        "We build reliable services!\n"
        "Key Responsibilities: \n"
        "- Maintain Flask endpoints\n"
        "Requirements; Qualifications: 2+ years of SQL and Python | "
        "Benefits: Paid time off."
    )
    entities = parse_job_posting(_payload(job_description=text))
    assert entities["responsibilities"] == ["Maintain Flask endpoints"]
    assert set(entities["skills"]) == {"SQL", "Python"}
    assert entities["experience"] == "2+ years"


def test_ordinary_prose_resembling_headers_does_not_split_sections() -> None:
    from app.services.job_parser import _normalize_description, _split_sections

    text = (
        "We value strong communication skills: listening matters. "
        "This role requires experience: familiarity with cloud systems helps. "
        "Your daily tasks: keep releases predictable."
    )
    sections = _split_sections(_normalize_description(text).split("\n"))
    assert len(sections["preamble"]) == 1
    assert sections["skills"] == []
    assert sections["responsibilities"] == []
    assert sections["other"] == []


def test_inline_heading_inside_bullet_does_not_switch_section() -> None:
    from app.services.job_parser import _normalize_description, _split_sections

    lines = _normalize_description(
        "Responsibilities:\n"
        "- Salary: review annual payroll adjustments\n"
        "- Maintain vendor contracts\n"
    ).split("\n")
    sections = _split_sections(lines)
    assert len(sections["responsibilities"]) == 2
    assert sections["other"] == []


def test_inline_trailing_heading_switches_to_following_bullets() -> None:
    text = (
        "We build developer tools. Responsibilities:\n"
        "- Write automated Pytest suites\n"
        "- Review pull requests carefully\n"
    )
    entities = parse_job_posting(_payload(job_description=text))
    assert entities["responsibilities"] == [
        "Write automated Pytest suites",
        "Review pull requests carefully",
    ]


def test_explicit_required_skills_and_experience_take_priority() -> None:
    entities = parse_job_posting(
        _payload(
            required_skills="TypeScript, python, GraphQL",
            experience="3-5 years",
            job_description="Requirements: 1+ year of Python and SQL.",
        )
    )
    assert entities["experience"] == "3-5 years"
    assert entities["skills"][:3] == ["TypeScript", "python", "GraphQL"]
    assert "SQL" in entities["skills"]
    # Case-insensitive deduplication preserves the user's explicit entry.
    assert sum(1 for s in entities["skills"] if s.lower() == "python") == 1


def test_url_mode_ignores_explicit_required_skills_and_experience() -> None:
    entities = parse_job_posting(
        _payload(
            source_type="url",
            job_url="https://example.com/jobs/1",
            required_skills="Python, React",
            experience="2+ years",
            job_description="",
        )
    )
    assert entities["skills"] == []
    assert entities["experience"] is None
