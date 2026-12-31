import { expect, test } from '@playwright/test';
import {
  API_BASE,
  cleanupTestUser,
  ephemeralPassword,
  loginViaUi,
  registerUserViaApi,
  uniqueTestEmail,
} from './support/e2eHelpers';

test.describe('Phase 6J-12: Real Job Analysis Workflow (Production V1 Hybrid Engine)', () => {
  const createdEmails = [];

  test.afterAll(async () => {
    for (const email of createdEmails) {
      await cleanupTestUser(email);
    }
  });

  test('submits genuine & suspicious synthetic jobs, verifies V1 hybrid response, result page & history', async ({ page }) => {
    const email = uniqueTestEmail('analysis');
    const password = ephemeralPassword();
    createdEmails.push(email);
    await registerUserViaApi({ full_name: 'E2E Analyst', email, password });

    await loginViaUi(page, email, password);
    await expect(page).toHaveURL(/\/dashboard$/);

    // 1. Genuine synthetic job via UI -> real POST /api/analyses
    await page.goto('/analyze');
    await page.fill('#jobTitle', 'Associate Software Engineer');
    await page.fill('#companyName', 'Northwind Systems');
    await page.fill('#website', 'https://northwind.example/careers');
    await page.fill('#contactEmail', 'recruiting@northwind.example');
    await page.fill('#salaryRange', '$105,000 - $125,000/yr');
    await page.fill('#applicationLink', 'https://northwind.example/careers/swe');
    await page.fill(
      '#jobDescription',
      'Join our engineering team to build and maintain web APIs, write automated tests, review pull requests, and collaborate with product designers. Requirements: 2 years experience in Python or JavaScript and familiarity with SQL. We never charge application or registration fees.'
    );

    const genuineRespPromise = page.waitForResponse(
      (r) => r.url().includes('/api/analyses') && r.request().method() === 'POST'
    );
    await page.getByRole('button', { name: /Run Scam Analysis/i }).click();
    const genuineResp = await genuineRespPromise;
    expect(genuineResp.status()).toBe(201);
    const genuinePayload = await genuineResp.json();
    const genuineAnalysis = genuinePayload.data.analysis;

    // Verify production V1 hybrid engine invariants (do not hardcode expected class beyond schema/consistency)
    expect(genuineAnalysis.analysis_engine).toBe('hybrid');
    expect(genuineAnalysis.confidence).toBeNull();
    expect(typeof genuineAnalysis.ml_probability).toBe('number');
    expect(genuineAnalysis.risk_score).toBeGreaterThanOrEqual(0);
    expect(genuineAnalysis.risk_score).toBeLessThanOrEqual(100);

    await expect(page).toHaveURL(new RegExp(`/results/${genuineAnalysis.id}$`));
    await expect(page.getByText('Associate Software Engineer').first()).toBeVisible();
    await expect(page.getByText(new RegExp(genuineAnalysis.classification, 'i')).first()).toBeVisible();
    await expect(page.getByText(/Hybrid ML \+ Rules/i).first()).toBeVisible();

    // 2. Suspicious synthetic job via UI -> real POST /api/analyses
    await page.goto('/analyze');
    await page.fill('#jobTitle', 'Urgent Remote Data Processor');
    await page.fill('#companyName', 'FastPay Global');
    await page.fill('#website', 'http://fastpay-hiring-careers.xyz');
    await page.fill('#contactEmail', 'urgent.hr@gmail.com');
    await page.fill('#salaryRange', '$55/hr guaranteed');
    await page.fill('#applicationLink', 'https://bit.ly/instant-offer-apply');
    await page.fill(
      '#jobDescription',
      'Urgent hiring! Guaranteed employment with no experience needed. Selected candidates must pay a $120 refundable registration fee via crypto wallet or wire transfer before training. Immediate interview via Telegram only.'
    );

    const scamRespPromise = page.waitForResponse(
      (r) => r.url().includes('/api/analyses') && r.request().method() === 'POST'
    );
    await page.getByRole('button', { name: /Run Scam Analysis/i }).click();
    const scamResp = await scamRespPromise;
    expect(scamResp.status()).toBe(201);
    const scamAnalysis = (await scamResp.json()).data.analysis;

    expect(scamAnalysis.analysis_engine).toBe('hybrid');
    expect(scamAnalysis.confidence).toBeNull();
    expect(typeof scamAnalysis.ml_probability).toBe('number');
    expect(scamAnalysis.risk_score).toBeGreaterThanOrEqual(40); // critical payment + scam cues
    await expect(page).toHaveURL(new RegExp(`/results/${scamAnalysis.id}$`));
    await expect(page.getByText('Urgent Remote Data Processor').first()).toBeVisible();
    await expect(page.getByText(new RegExp(scamAnalysis.classification, 'i')).first()).toBeVisible();

    // 3. History contains both newly created analyses
    await page.goto('/history');
    await expect(page.getByText('Associate Software Engineer').first()).toBeVisible();
    await expect(page.getByText('Urgent Remote Data Processor').first()).toBeVisible();
  });

  test('invalid analysis input and unauthorized API access return 400/401 safely', async ({ page }) => {
    const email = uniqueTestEmail('analysis_err');
    const password = ephemeralPassword();
    createdEmails.push(email);
    await registerUserViaApi({ full_name: 'E2E Err User', email, password });

    // Unauthorized API call
    const unauth = await fetch(`${API_BASE}/analyses`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_type: 'text', job_description: 'test' }),
    });
    expect(unauth.status).toBe(401);

    // Client-side empty submission prevented
    await loginViaUi(page, email, password);
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.goto('/analyze');
    await page.getByRole('button', { name: /Run Scam Analysis/i }).click();
    await expect(page.getByText(/Please enter at least a job title or paste/i)).toBeVisible();
  });

  test('demo journey verifies explicit skills/experience inputs and URL metadata-only mode', async ({ page }) => {
    const email = uniqueTestEmail('demo_flow');
    const password = ephemeralPassword();
    createdEmails.push(email);
    await registerUserViaApi({ full_name: 'Demo Student', email, password });

    await loginViaUi(page, email, password);
    await expect(page).toHaveURL(/\/dashboard$/);

    // 1. Submit text job with explicit required_skills & experience
    await page.goto('/analyze');
    await page.fill('#jobTitle', 'Frontend QA Analyst');
    await page.fill('#companyName', 'Bluejay Software');
    await page.fill('#salaryRange', '$70,000 - $85,000/yr');
    await page.fill('#requiredSkills', 'Playwright, Vitest, SQL');
    await page.fill('#experience', '1-3 years');
    await page.fill(
      '#jobDescription',
      'Collaborate with engineering to execute regression tests and track defects.'
    );

    const textPromise = page.waitForResponse(
      (r) => r.url().includes('/api/analyses') && r.request().method() === 'POST'
    );
    await page.getByRole('button', { name: /Run Scam Analysis/i }).click();
    const textResp = await textPromise;
    expect(textResp.status()).toBe(201);
    const textAnalysis = (await textResp.json()).data.analysis;
    expect(textAnalysis.required_skills).toBe('Playwright, Vitest, SQL');
    expect(textAnalysis.experience).toBe('1-3 years');
    expect(textAnalysis.entities.skills.slice(0, 3)).toEqual(['Playwright', 'Vitest', 'SQL']);
    expect(textAnalysis.entities.experience).toBe('1-3 years');
    await expect(page.getByText('Playwright').first()).toBeVisible();
    await expect(page.getByText('1-3 years').first()).toBeVisible();

    // 2. Submit URL analysis -> verify documented metadata-only behavior
    await page.goto('/analyze');
    await page.getByRole('button', { name: /Analyze Job URL/i }).click();
    await page.fill('#jobUrl', 'https://bit.ly/demo-job-offer');
    const urlPromise = page.waitForResponse(
      (r) => r.url().includes('/api/analyses') && r.request().method() === 'POST'
    );
    await page.getByRole('button', { name: /Run Scam Analysis/i }).click();
    const urlResp = await urlPromise;
    expect(urlResp.status()).toBe(201);
    const urlAnalysis = (await urlResp.json()).data.analysis;
    expect(urlAnalysis.source_type).toBe('url');
    expect(urlAnalysis.analysis_engine).toBe('rules-only');
    expect(urlAnalysis.job_description).toBe('');
    expect(urlAnalysis.entities.skills).toEqual([]);
    expect(urlAnalysis.entities.experience).toBeNull();
    await expect(page).toHaveURL(new RegExp(`/results/${urlAnalysis.id}$`));

    // 3. Re-open earlier analysis from History
    await page.goto('/history');
    await expect(page.getByText('Frontend QA Analyst').first()).toBeVisible();
    await page.getByText('Frontend QA Analyst').first().click();
    await expect(page).toHaveURL(new RegExp(`/results/${textAnalysis.id}$`));
  });
});
