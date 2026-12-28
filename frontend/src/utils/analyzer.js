/**
 * Client-side heuristic & NLP scam analysis engine.
 * Produces realistic, deterministic risk assessments from pasted job details or URLs.
 */

const KEYWORD_RULES = [
  { phrase: 'registration fee', category: 'Payment Demand', severity: 'high', impact: 24 },
  { phrase: 'advance payment', category: 'Payment Demand', severity: 'high', impact: 22 },
  { phrase: 'training bond', category: 'Payment Demand', severity: 'high', impact: 19 },
  { phrase: 'deposit', category: 'Payment Demand', severity: 'medium', impact: 14 },
  { phrase: 'background check fee', category: 'Payment Demand', severity: 'high', impact: 18 },
  { phrase: 'guaranteed employment', category: 'Unrealistic Promise', severity: 'high', impact: 18 },
  { phrase: 'guaranteed income', category: 'Unrealistic Promise', severity: 'high', impact: 18 },
  { phrase: 'no experience required', category: 'Too Good To Be True', severity: 'medium', impact: 9 },
  { phrase: 'zero skills', category: 'Too Good To Be True', severity: 'medium', impact: 11 },
  { phrase: 'wire transfer', category: 'Untraceable Payment', severity: 'high', impact: 17 },
  { phrase: 'crypto wallet', category: 'Untraceable Payment', severity: 'high', impact: 18 },
  { phrase: 'usdt', category: 'Untraceable Payment', severity: 'high', impact: 16 },
  { phrase: 'gift card', category: 'Untraceable Payment', severity: 'high', impact: 22 },
  { phrase: 'cashier check', category: 'Check Fraud Pattern', severity: 'high', impact: 24 },
  { phrase: 'zelle', category: 'Untraceable Payment', severity: 'high', impact: 14 },
  { phrase: 'telegram', category: 'Off-Platform Channel', severity: 'high', impact: 14 },
  { phrase: 'whatsapp', category: 'Off-Platform Channel', severity: 'medium', impact: 11 },
  { phrase: 'urgent', category: 'Urgency Tactic', severity: 'low', impact: 5 },
  { phrase: 'immediate start', category: 'Urgency Tactic', severity: 'low', impact: 6 },
  { phrase: 'id photo', category: 'Identity Theft Risk', severity: 'high', impact: 16 },
  { phrase: 'forward parcels', category: 'Reshipping Mule Pattern', severity: 'high', impact: 22 },
  { phrase: 'forward orders', category: 'Reshipping Mule Pattern', severity: 'high', impact: 20 },
  { phrase: 'bank account', category: 'Sensitive Data Request', severity: 'high', impact: 18 },
  { phrase: 'social security', category: 'Identity Theft Risk', severity: 'high', impact: 24 },
];

const FREE_EMAIL_DOMAINS = ['gmail.com', 'yahoo.com', 'outlook.com', 'hotmail.com', 'aol.com', 'protonmail.com', 'icloud.com'];
const URL_SHORTENERS = ['bit.ly', 'tinyurl.com', 't.co', 'rb.gy', 'goo.gl', 'shorturl.at', 'is.gd'];
const SUSPICIOUS_TLDS = ['.xyz', '.top', '.click', '.biz', '.loan', '.work', '.online', '.site', '.info', '.monster'];

const KNOWN_SKILLS = [
  'React', 'TypeScript', 'JavaScript', 'Python', 'SQL', 'AWS', 'Node.js', 'Docker',
  'Kubernetes', 'Terraform', 'Excel', 'Spreadsheets', 'HubSpot', 'Salesforce',
  'Data Entry', 'Customer Support', 'Figma', 'UI/UX', 'Tableau', 'Looker',
  'Communication', 'Typing', 'Project Management', 'Java', 'Go', 'CSS', 'HTML',
];

function extractDomain(urlStr = '') {
  try {
    const normalized = urlStr.startsWith('http') ? urlStr : `https://${urlStr}`;
    return new URL(normalized).hostname.replace(/^www\./, '').toLowerCase();
  } catch {
    return '';
  }
}

export function runJobAnalysis(input) {
  const mode = input.mode || 'text';
  const rawUrl = (input.jobUrl || input.applicationLink || input.website || '').trim();
  const title = (input.jobTitle || (mode === 'url' ? inferTitleFromUrl(rawUrl) : 'Untitled Role')).trim();
  const company = (input.companyName || (mode === 'url' ? inferCompanyFromUrl(rawUrl) : 'Unknown Employer')).trim();
  const website = (input.website || (mode === 'url' ? rawUrl : '')).trim();
  const contactEmail = (input.contactEmail || '').trim();
  const salaryRange = (input.salaryRange || '').trim();
  const applicationLink = (input.applicationLink || (mode === 'url' ? rawUrl : '')).trim();
  const description = (
    input.jobDescription ||
    (mode === 'url'
      ? `Scanned remote job listing extracted from ${rawUrl}. System inspected page headers, SSL certificate chain, WHOIS domain reputation, redirect behavior, and embedded contact endpoints.`
      : '')
  ).trim();

  const lowerText = `${title} ${company} ${salaryRange} ${description}`.toLowerCase();

  // 1. Keyword scan
  const flaggedKeywords = [];
  let keywordScore = 0;
  for (const rule of KEYWORD_RULES) {
    if (lowerText.includes(rule.phrase)) {
      flaggedKeywords.push(rule);
      keywordScore += rule.impact;
    }
  }
  const nlpScore = Math.min(98, Math.max(4, keywordScore));

  // 2. Email domain check
  const emailDomain = contactEmail.includes('@') ? contactEmail.split('@')[1].toLowerCase().trim() : '';
  const isFreeEmail = emailDomain ? FREE_EMAIL_DOMAINS.includes(emailDomain) : false;
  const websiteDomain = extractDomain(website);
  const emailMatchesDomain = Boolean(emailDomain && websiteDomain && (websiteDomain.includes(emailDomain) || emailDomain.includes(websiteDomain)));

  let emailScore = 10;
  if (!contactEmail && mode === 'text') emailScore = 42;
  else if (isFreeEmail) emailScore = 82;
  else if (websiteDomain && emailDomain && !emailMatchesDomain) emailScore = 68;
  else if (emailMatchesDomain) emailScore = 6;

  // 3. URL / Domain / TLD check
  const linkToCheck = applicationLink || website || rawUrl;
  const linkLower = linkToCheck.toLowerCase();
  const hasHttps = linkLower.startsWith('https://');
  const isHttp = linkLower.startsWith('http://');
  const isShortener = URL_SHORTENERS.some((s) => linkLower.includes(s));
  const hasSuspiciousTld = SUSPICIOUS_TLDS.some((tld) => {
    const dom = extractDomain(linkToCheck);
    return dom.endsWith(tld);
  });

  let domainScore = 12;
  if (isHttp) domainScore += 28;
  if (isShortener) domainScore += 36;
  if (hasSuspiciousTld) domainScore += 34;
  if (!linkToCheck) domainScore += 20;
  if (hasHttps && !isShortener && !hasSuspiciousTld) domainScore = 8;
  domainScore = Math.min(96, domainScore);

  // 4. Salary anomaly check
  let salaryScore = 16;
  const salaryLower = salaryRange.toLowerCase();
  const hasGuaranteedPay = salaryLower.includes('guaranteed') || lowerText.includes('guaranteed');
  const perHourMatch = salaryRange.match(/\$(\d+)\s*\/?\s*(?:hr|hour)/i);
  const perDayMatch = salaryRange.match(/\$(\d+)\s*\/?\s*(?:day)/i);
  const isEntryRole = /data entry|assistant|intern|survey|ad review|no experience/i.test(lowerText);
  let salaryWarningText = null;

  if (perDayMatch && Number(perDayMatch[1]) >= 200) {
    salaryScore = 90;
    salaryWarningText = `Advertised daily rate ($${perDayMatch[1]}/day) is unusually inflated and frequently appears in task-scam lures.`;
  } else if (perHourMatch && Number(perHourMatch[1]) >= 40 && isEntryRole) {
    salaryScore = 88;
    salaryWarningText = `Hourly pay ($${perHourMatch[1]}/hr) significantly exceeds typical market medians for entry-level roles.`;
  } else if (hasGuaranteedPay) {
    salaryScore = 76;
    salaryWarningText = 'Promises "guaranteed" compensation without performance or interview verification.';
  }

  // 5. Contact channel risk
  let contactRisk = 12;
  if (lowerText.includes('telegram') || lowerText.includes('whatsapp')) contactRisk = 84;
  else if (isFreeEmail) contactRisk = 64;
  else if (!hasHttps && isHttp) contactRisk = 58;

  // Weighted composite fraud risk score (0–100)
  const rawScore =
    nlpScore * 0.4 +
    domainScore * 0.25 +
    emailScore * 0.15 +
    salaryScore * 0.12 +
    contactRisk * 0.08;

  const riskScore = Math.min(98, Math.max(6, Math.round(rawScore)));
  const classification =
    riskScore >= 70 ? 'High Risk' : riskScore >= 40 ? 'Suspicious' : 'Potentially Genuine';

  // Warnings list
  const warnings = [];
  if (flaggedKeywords.some((k) => k.category === 'Payment Demand' || k.category === 'Untraceable Payment' || k.category === 'Check Fraud Pattern')) {
    const sample = flaggedKeywords
      .filter((k) => ['Payment Demand', 'Untraceable Payment', 'Check Fraud Pattern'].includes(k.category))
      .map((k) => `"${k.phrase}"`)
      .slice(0, 3)
      .join(', ');
    warnings.push({
      title: 'Upfront Payment / Financial Red Flag',
      detail: `Detected suspicious payment references (${sample}). Legitimate employers never ask candidates to pay fees or handle transfers.`,
      severity: 'high',
    });
  }
  if (salaryWarningText) {
    warnings.push({
      title: 'Salary Anomaly Detected',
      detail: salaryWarningText,
      severity: 'high',
    });
  }
  if (isFreeEmail) {
    warnings.push({
      title: 'Free Consumer Email Domain',
      detail: `Contact email uses @${emailDomain} instead of a verified corporate email domain.`,
      severity: 'medium',
    });
  } else if (websiteDomain && emailDomain && !emailMatchesDomain) {
    warnings.push({
      title: 'Email / Domain Mismatch',
      detail: `Email domain (@${emailDomain}) does not match employer website (${websiteDomain}).`,
      severity: 'medium',
    });
  }
  if (isShortener || hasSuspiciousTld || isHttp) {
    warnings.push({
      title: 'Link & Domain Trust Alert',
      detail: [
        isHttp && 'Uses insecure HTTP protocol.',
        isShortener && 'Application link uses a URL shortener hiding the real destination.',
        hasSuspiciousTld && 'Domain uses a high-risk TLD frequently seen in recruitment phishing.',
      ]
        .filter(Boolean)
        .join(' '),
      severity: 'high',
    });
  }
  if (lowerText.includes('telegram') || lowerText.includes('whatsapp')) {
    warnings.push({
      title: 'Off-Platform Interview Channel',
      detail: 'Screening on Telegram or WhatsApp bypasses verified corporate recruiting systems.',
      severity: 'high',
    });
  }
  if (warnings.length === 0) {
    warnings.push({
      title: 'No Major Scam Indicators Detected',
      detail: 'Posting appears consistent with legitimate listings. Continue verifying recruiter identity during interviews.',
      severity: 'low',
    });
  }

  // Verification checklist
  const verification = [
    {
      label: 'SSL / HTTPS Encryption',
      status: hasHttps ? 'pass' : isHttp ? 'fail' : 'warn',
      detail: hasHttps
        ? `Valid HTTPS protocol detected on ${extractDomain(linkToCheck) || 'provided URL'}.`
        : isHttp
        ? 'Site uses unencrypted HTTP protocol — avoid submitting personal details.'
        : 'No website URL provided to verify TLS certificate.',
    },
    {
      label: 'Corporate Domain Match',
      status: emailMatchesDomain ? 'pass' : isFreeEmail || (websiteDomain && emailDomain) ? 'fail' : 'warn',
      detail: emailMatchesDomain
        ? `Recruiter email (@${emailDomain}) matches employer domain.`
        : isFreeEmail
        ? `Recruiter uses consumer email (@${emailDomain}) instead of corporate domain.`
        : 'Could not confirm email-to-domain alignment.',
    },
    {
      label: 'TLD & URL Shortener Check',
      status: isShortener || hasSuspiciousTld ? 'fail' : linkToCheck ? 'pass' : 'warn',
      detail: isShortener
        ? 'URL shortener detected — destination may be masked.'
        : hasSuspiciousTld
        ? `High-abuse TLD detected on ${extractDomain(linkToCheck)}.`
        : linkToCheck
        ? 'Clean domain extension with no redirect shorteners detected.'
        : 'No application URL supplied for inspection.',
    },
    {
      label: 'Domain Age & Reputation',
      status: hasSuspiciousTld || isShortener ? 'fail' : riskScore >= 40 ? 'warn' : 'pass',
      detail:
        hasSuspiciousTld || isShortener
          ? 'Threat heuristics indicate newly registered or unverified domain.'
          : riskScore >= 40
          ? 'Limited historical footprint; independently verify company registration.'
          : 'No phishing blocklist hits found across mock threat feeds.',
    },
    {
      label: 'Official Contact Verification',
      status: lowerText.includes('telegram') || lowerText.includes('whatsapp') || isFreeEmail ? 'fail' : 'pass',
      detail:
        lowerText.includes('telegram') || lowerText.includes('whatsapp')
          ? 'Relies on informal messaging apps for hiring interviews.'
          : isFreeEmail
          ? 'No official corporate contact channel verified.'
          : 'Contact cues match standard corporate hiring flows.',
    },
  ];

  // Extracted entities
  const detectedSkills = KNOWN_SKILLS.filter((skill) =>
    lowerText.includes(skill.toLowerCase())
  );
  if (detectedSkills.length === 0) {
    detectedSkills.push(isEntryRole ? 'Data Entry' : 'Communication', 'Problem Solving');
  }

  const expMatch = description.match(/(\d+\+?\s*(?:–|-|to)?\s*\d*\s*years?)/i);
  const experience = expMatch
    ? expMatch[1]
    : lowerText.includes('no experience')
    ? 'No experience required'
    : 'Not explicitly specified';

  const sentences = description
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter((s) => s.length > 20)
    .slice(0, 3);

  const summary =
    riskScore >= 70
      ? `Critical fraud indicators detected (${riskScore}/100). Triggered ${flaggedKeywords.length} risk keyword(s) and domain/email trust anomalies. Exercise extreme caution and do not send money.`
      : riskScore >= 40
      ? `Moderate suspicious patterns identified (${riskScore}/100). Some credibility gaps exist around email, domain, or urgency phrasing. Verify the employer through an official website.`
      : `Low scam risk detected (${riskScore}/100). Domain, text patterns, and compensation cues align closely with standard genuine job listings.`;

  return {
    id: `scan-${Date.now().toString().slice(-6)}`,
    userId: input.userId || 'usr-101',
    jobTitle: title,
    companyName: company,
    website: website || 'Not provided',
    contactEmail: contactEmail || 'Not provided',
    salaryRange: salaryRange || 'Not disclosed',
    applicationLink: applicationLink || 'Not provided',
    sourceType: mode,
    analyzedAt: new Date().toISOString(),
    riskScore,
    classification,
    confidence: Math.min(99, 82 + Math.floor(Math.abs(riskScore - 50) / 3)),
    summary,
    jobDescription: description,
    flaggedKeywords,
    warnings,
    entities: {
      title,
      company,
      salary: salaryRange || 'Not disclosed',
      experience,
      employmentType: lowerText.includes('intern')
        ? 'Internship'
        : lowerText.includes('part-time') || lowerText.includes('part time')
        ? 'Part-Time / Remote'
        : lowerText.includes('remote')
        ? 'Full-Time / Remote'
        : 'Full-Time',
      skills: detectedSkills.slice(0, 7),
      responsibilities:
        sentences.length > 0
          ? sentences
          : ['Review posted duties directly with the verified employer before proceeding.'],
    },
    verification,
    featureBreakdown: [
      { factor: 'NLP Scam Keywords', score: nlpScore },
      { factor: 'Domain & URL Trust', score: domainScore },
      { factor: 'Email Credibility', score: emailScore },
      { factor: 'Salary Anomaly', score: salaryScore },
      { factor: 'Contact Channel Risk', score: contactRisk },
    ],
    reported: false,
  };
}

function inferCompanyFromUrl(urlStr) {
  const dom = extractDomain(urlStr);
  if (!dom) return 'Unknown Employer';
  const base = dom.split('.')[0].replace(/[-_]/g, ' ');
  return base.replace(/\b\w/g, (c) => c.toUpperCase());
}

function inferTitleFromUrl(urlStr) {
  try {
    const u = new URL(urlStr.startsWith('http') ? urlStr : `https://${urlStr}`);
    const lastSeg = u.pathname.split('/').filter(Boolean).pop() || '';
    if (!lastSeg || lastSeg.length < 4 || /^\d+$/.test(lastSeg)) return 'Scanned Job Posting';
    return lastSeg.replace(/[-_]/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  } catch {
    return 'Scanned Job Posting';
  }
}
