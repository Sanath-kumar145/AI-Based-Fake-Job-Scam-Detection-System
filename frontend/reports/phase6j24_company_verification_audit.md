# Company Verification Feature Audit (Checkpoint `e020574`)

**Date:** 2026-12-31  
**Git Checkpoint:** `e020574` (`main`)  
**Audit Type:** Read-only code & architecture audit  
**Source / ML Files Modified:** None  
**Active V1 ML Model:** Unchanged (`serving_aligned_pipeline.joblib`, `emscad-tfidf-v1.0`)

---

## 1. Existing Functionality (Verified in Code)

1. **Company-name completeness ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L920-L952)):** Missing or `< 3`-character company names contribute to the `"Incomplete / Unverified Job Information"` warning strictly as **unverified evidence (`+0` penalty)**, never as confirmed fraud.
2. **Domain normalization ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L285-L341)):** `_normalize_host()`, `_extract_org_domain()` (handles 19 common multi-part suffixes in `_MULTI_PART_PUBLIC_SUFFIXES`), and `_domains_match()` match organizational subdomains safely (e.g., `jobs.company.com` == `company.com`).
3. **Trusted ATS matching ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L116-L133), [#L343-L350](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L343-L350)):** 16 platforms in `TRUSTED_ATS_DOMAINS` matched by exact domain or legitimate subdomain (prevents lookalikes such as `greenhouse.io.evil.com`), avoiding false mismatch penalties.
4. **Application-link & job-URL domain mismatch ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L525-L547), [#L848-L883](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L848-L883)):** Flags `application_link` and `job_url` domains differing from `website` when not a trusted ATS or shortener (`+24` URL score, `medium` warning).
5. **URL metadata signals ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L85-L114), [#L453-L570](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L453-L570)):** 13 `URL_SHORTENERS` (exact/subdomain), 9 `SUSPICIOUS_TLDS` (`+18` supporting penalty; `.zip`/`.mov` excluded), punycode/IDN `xn--` (low standalone warning; `+20` only when corroborated on the **same** URL), raw IP (`+36`), embedded userinfo `@` (`+32`), non-ACE excessive hyphens (`+14`), HTTP (`+30`), non-standard ports (low warning, `+0`), URL deduplication.
6. **Email-domain checks ([rules_engine.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L73-L83), [#L585-L619](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L585-L619)):** 7 `FREE_EMAIL_DOMAINS` (`score=82`, `medium` warning); corporate email mismatched with `website` (`score=70`, `medium` warning); matching corporate email (`score=6`); corporate email without website (`score=24`); missing email (`score=35` text / `15` URL).
7. **Hybrid risk-score integration ([analysis_service.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/analysis_service.py#L76-L162)):**
   - **Hybrid weights:** `text: 0.45`, `url: 0.25`, `email: 0.15`, `salary: 0.07`, `contact: 0.08` (rules-only text: `0.42 / 0.23 / 0.15 / 0.12 / 0.08`; URL-only: `url 0.65 / email 0.20 / contact 0.15`).
   - **Payment interaction bonus:** `+12` when a payment keyword is flagged AND (`email_score >= 65` or `contact_score >= 80`).
   - **Company-name completeness:** `+0` (warning only).
8. **Storage & API serialization ([analysis_model.py](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/models/analysis_model.py#L40-L103)):** Persisted in MongoDB `analyses` as `company_name`, `website`, `contact_email`, `application_link`, `job_url`, `warnings[]`, `verification[]` (4 `{label, status, detail}` items), `feature_breakdown[]`, and `entities.company`. Returned verbatim by `POST /api/analyses`, `GET /api/analyses`, and `GET /api/analyses/<id>`.
9. **Frontend display ([analysisService.js](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/services/analysisService.js#L1-L55), [ResultPage.jsx](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/pages/ResultPage.jsx#L497-L550)):** Renders `"Company & Link Verification"` checklist with `Passed` / `Warning` / `Failed` pills alongside company/email/website metadata and detailed warnings.
10. **External integrations:** **None.** Confirmed zero references to `whois`, `dnspython`, `rdap`, `requests.get`, `httpx`, `urllib.request`, `ssl`, `socket.getaddrinfo`, OpenCorporates, SEC EDGAR, or Companies House in `backend/app/` or `backend/requirements.txt`.

---

## 2. Missing Functionality & Concrete Gaps Found

| ID | Gap | Severity | Evidence |
| --- | --- | --- | --- |
| **CV-01** | **No official external company-registry verification** (no legal entity, registration status, or jurisdiction lookup). | High (scope) | Zero external integrations in `backend/app/` and `backend/requirements.txt`. |
| **CV-02** | **No domain-ownership, domain-age (RDAP/WHOIS), or DNS/email-auth (`MX`/`SPF`/`DMARC`) verification.** A freshly registered phishing domain with HTTPS + matching email receives `pass` on both `"HTTPS Protocol"` and `"Corporate Email Domain Match"`. | High | `rules_engine.py:478-619`, `959-1039`. |
| **CV-03** | **Subtle `website_domain` fallback bug on ATS `job_url`:** When `website` is omitted and `job_url` points to a trusted ATS (e.g., `boards.greenhouse.io`), `website_domain` becomes `boards.greenhouse.io`, which can falsely flag a legitimate corporate email (`hr@company.com`) as `"Email and Website Domain Mismatch"`. | Medium | [rules_engine.py:694](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L694). |
| **CV-04** | **No structured 3-state verification taxonomy in API/DB:** Findings are flattened into `warnings[]` and 4 checklist items with no explicit `verified_signals` / `suspicious_signals` / `unverified_checks` separation or `sources_checked[]`. | Medium | `analysis_model.py:61-65`, `rules_engine.py:959-1047`. |
| **CV-05** | **UI wording lacks explicit `"Unverified / Not Checked Externally"` status:** `ResultPage.jsx` displays `"Automated security & domain trust checklist."` with `Passed` badges for metadata syntax checks, without clarifying that official company registration, WHOIS/RDAP age, and DNS were not verified. | Medium | [ResultPage.jsx:504-543](file:///d:/shnoor/Fake-Job-Scam-Detection/frontend/src/pages/ResultPage.jsx#L504-L543). |
| **CV-06** | **No company-name vs website-domain consistency advisory** (e.g., claiming `"Google"` on `unrelated-careers.example` passes silently if email/app link share that domain) and no ATS board-slug mismatch note. | Low–Medium | `rules_engine.py:689-725`. |
| **CV-07** | **Narrow `FREE_EMAIL_DOMAINS` list (7 domains):** Omits common free providers (`proton.me`, `live.com`, `msn.com`, `ymail.com`, `zoho.com`, `mail.com`, `gmx.com`, `yandex.com`, `rediffmail.com`). | Low | [rules_engine.py:73-83](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L73-L83). |
| **CV-08** | **`has_non_standard_port` missing from URL checklist `warn` branch** (emits warning at line 898, but checklist can still show `pass`). | Low | [rules_engine.py:998-1036](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L998-L1036). |
| **CV-09** | **No dedicated unit-test coverage for several company-verification cases:** `test_rules_engine.py` covers keyword/negation only; `test_analyses.py` lacks tests for CV-03 (ATS `job_url` + corporate email), CV-08 (non-standard port checklist), and ResultPage `"Unverified"` rendering. | Medium | `test_rules_engine.py`, `test_analyses.py`. |
| **CV-10** | **Partial public-suffix list:** `_MULTI_PART_PUBLIC_SUFFIXES` covers 19 suffixes rather than the full PSL (edge cases like `.co.id`, `.com.tr`, `.org.au`). | Low | [rules_engine.py:136-156](file:///d:/shnoor/Fake-Job-Scam-Detection/backend/app/services/rules_engine.py#L136-L156). |

---

## 3. Security & Privacy Considerations

- **No authenticity claims from website/HTTPS existence:** Phishing sites routinely have live websites, valid TLS certificates, and matching custom email domains. Existence/alignment checks are **never** proof of legitimacy.
- **SSRF protection (if any live fetch is ever added):** Never fetch arbitrary user-submitted URLs from Flask without blocking loopback/private/link-local/metadata IPs (`127.0.0.0/8`, `10.0.0.0/8`, `169.254.169.254`, `172.16.0.0/12`, `192.168.0.0/16`, IPv6 equivalents), preventing DNS rebinding, capping redirect hops, and enforcing tight timeouts & size limits.
- **Data minimization:** Any future external lookup must transmit **only** the normalized public domain name or legal company name — never full job descriptions, recruiter emails, contact details, or user IDs.
- **Resilience & fail-open behavior:** Rate-limit and cache external lookups with TTL; timeout/error responses must map strictly to `"unverified"` (never crash the request or increase fraud risk score on lookup failure).

---

## 4. Recommended Practical Implementation (Zero Paid APIs)

### Phase A — Zero-External-Dependency Hardening (Recommended Next Milestone)
1. **Fix CV-03** in `rules_engine.py:694`: exclude trusted ATS `job_url` hosts from acting as `website_domain` in email-mismatch comparisons.
2. **Fix CV-08** in `rules_engine.py:998-1036`: include `url_info["has_non_standard_port"]` in the URL checklist `warn` state.
3. **Add backward-compatible `company_verification` structure (CV-04)** in `rules_engine.py` / `analysis_model.py` explicitly separating:
   - `checked_metadata_signals` (domain alignment, protocol, ATS, shortener/TLD/punycode/port — labeled as metadata checks, **not** legal verification),
   - `suspicious_signals`,
   - `unverified_checks` (`official_registry`, `domain_age_rdap`, `dns_email_auth` — status `"unavailable"` / `"not_checked"`).
4. **Update `ResultPage.jsx` (CV-05):** add `"Unverified"` / `"Not Checked Externally"` badge variant and a 1-sentence disclosure clarifying official company registration, WHOIS/RDAP age, and live DNS are not checked.
5. **Add zero-penalty (`+0`) company-name vs domain advisory (CV-06)** (warning only, since parent/subsidiary names legitimately differ) and optionally evaluate expanding `FREE_EMAIL_DOMAINS` (CV-07) **without** altering scoring weights or ML thresholds.

### Phase B — Optional Free Public Lookups (Feature-Flagged, Separate Milestone)
- **Passive RDAP domain age** (`rdap.org`, no API key, domain-only, 24h cache, 3s timeout, supporting signal only; lookup failure → `"unverified"`).
- **Passive DNS `MX`/`SPF`/`DMARC`** (requires adding `dnspython` only if approved; domain-only, fail-open to `"unverified"`).
- **Jurisdiction-limited official registries** (e.g., free UK Companies House API key, US SEC EDGAR public API with `User-Agent`) — **disabled by default**, never claims global coverage, explicitly reports `"Not available for this jurisdiction"` outside supported regions.

---

## 5. External Data-Source Requirements

| Source | Cost / Key | Coverage | Recommendation |
| --- | --- | --- | --- |
| **RDAP (`rdap.org` / IANA)** | Free, no API key | Global DNS domains (age/registrar only; not business legitimacy) | Best optional Phase B candidate (domain-only, cached, supporting signal). |
| **Public DNS (`MX`/`TXT` SPF/DMARC)** | Free, no API key (needs `dnspython` if approved) | Global domains | Optional Phase B candidate (domain-only, fail-open). |
| **US SEC EDGAR API** | Free, no key (`User-Agent` required) | US public reporting companies only | Limited coverage; optional/feature-flagged only. |
| **UK Companies House API** | Free, requires API key | UK registered entities only | Limited coverage; optional/feature-flagged only. |
| **OpenCorporates / Paid KYB** | Paid / restrictive limits | Broad global | **Not recommended** (violates zero-paid-API constraint). |

---

## 6. Exact Files That Would Need Changes (Phase A)

| File | Proposed Change |
| --- | --- |
| `backend/app/services/rules_engine.py` | Fix CV-03 (`website_domain` ATS fallback), CV-08 (non-standard port checklist), add structured `company_verification` object (CV-04), optional `+0` company-name vs domain advisory (CV-06) & `FREE_EMAIL_DOMAINS` review (CV-07). |
| `backend/app/models/analysis_model.py` | Persist & serialize optional `company_verification` field (backward-compatible default `{}`). |
| `frontend/src/services/analysisService.js` | Map `company_verification` cleanly in `normalizeAnalysis()` (preserving null/empty defaults for older records). |
| `frontend/src/pages/ResultPage.jsx` | Display explicit `"Unverified"` / `"Not Checked Externally"` status pill and external-check limitation disclosure (CV-05). |
| `backend/tests/test_rules_engine.py` | Add targeted unit tests for company/email/domain/ATS/checklist logic (including CV-03 & CV-08). |
| `backend/tests/test_analyses.py` | Add API regression tests verifying `company_verification` schema and backward compatibility. |
| `frontend/tests/pages.test.jsx` | Add `ResultPage` assertions for `"Unverified"` / external-check disclosure rendering. |

---

## 7. Required Tests for Future Implementation

1. Trusted ATS `job_url` with omitted `website` and corporate recruiter email → **no** false domain-mismatch warning (CV-03).
2. Non-standard port URL (`https://company.example:8443/jobs`) → checklist shows `warn`, not `pass` (CV-08).
3. Fresh/clean domain (`https://unrelated-fake.example` + `hr@unrelated-fake.example` + `company_name="Major Corp"`) → `company_verification` explicitly marks official registry/domain-age/DNS as `unverified` (never claims company is genuine).
4. Missing `company_name` and `website` → `+0` penalty, `"Incomplete / Unverified"` notice, `unverified` checklist state.
5. Legacy MongoDB analysis document missing `company_verification` → serializes and renders cleanly with zero crashes.
6. Frontend `ResultPage` renders `Unverified` / `Not Checked Externally` disclosure clearly alongside `Passed`/`Warning`/`Failed`.
7. Full regression check: existing Phase 3D.1–3D.3 calibration, ML threshold, payment safeguard, and hybrid scoring tests remain unchanged and passing.

---

## 8. Audit Integrity Confirmation

- **No source files, test files, configuration files, or production ML artifacts were modified.**
- **No paid APIs or new dependencies were added.**
- **No credentials, `.env` contents, or personal information were read or exposed.**
- **No Git commits or pushes were made.**
- Only the two requested audit report deliverables (`phase6j24_company_verification_audit.md` and `phase6j24_company_verification_audit.json`) were created inside `frontend/reports/`.
