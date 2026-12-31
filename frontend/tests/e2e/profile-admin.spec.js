import { expect, test } from '@playwright/test';
import {
  ADMIN_EMAIL,
  ADMIN_PASSWORD,
  API_BASE,
  cleanupTestUser,
  ephemeralPassword,
  loginViaUi,
  registerUserViaApi,
  uniqueTestEmail,
} from './support/e2eHelpers';

async function apiLoginToken(email, password) {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  const body = await res.json();
  if (!res.ok) throw new Error(`API login failed: ${res.status}`);
  return body.data.access_token;
}

test.describe('Phase 6J-12: Profile, Preferences & Admin RBAC Workflows', () => {
  const createdEmails = [];

  test.afterAll(async () => {
    for (const email of createdEmails) {
      await cleanupTestUser(email);
    }
  });

  test('profile & alert preferences update persist across refresh; validation & unsupported fields enforced', async ({ page }) => {
    const email = uniqueTestEmail('prof');
    const password = ephemeralPassword();
    createdEmails.push(email);
    await registerUserViaApi({ full_name: 'Profile Original', email, password });

    const token = await apiLoginToken(email, password);
    // Unsupported field check: sending role='admin' must NOT escalate role
    const escRes = await fetch(`${API_BASE}/users/profile`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ full_name: 'Profile Original', role: 'admin' }),
    });
    expect([200, 400]).toContain(escRes.status);
    const meCheck = await (await fetch(`${API_BASE}/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
    })).json();
    expect(meCheck.data.user.role).toBe('user');

    // Validation error on invalid phone / short name
    const badProf = await fetch(`${API_BASE}/users/profile`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ full_name: 'X' }),
    });
    expect(badProf.status).toBe(400);

    // UI profile update + refresh persistence
    await loginViaUi(page, email, password);
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.goto('/profile');
    await expect(page.locator('input[value="Profile Original"]').first()).toBeVisible();
    await page.locator('input[value="Profile Original"]').first().fill('Profile Updated E2E');

    const saveRespPromise = page.waitForResponse(
      (r) => r.url().includes('/api/users/profile') && r.request().method() === 'PUT'
    );
    await page.getByRole('button', { name: /Save Changes|Save Profile/i }).first().click();
    expect((await saveRespPromise).status()).toBe(200);

    // Update alert preferences via API (real persistence check)
    const prefRes = await fetch(`${API_BASE}/users/preferences`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ email_alerts: false, high_risk_push: true, weekly_digest: true }),
    });
    expect(prefRes.status).toBe(200);

    await page.reload();
    await expect(page.locator('input[value="Profile Updated E2E"]').first()).toBeVisible();
    const prefGet = await (await fetch(`${API_BASE}/users/preferences`, {
      headers: { Authorization: `Bearer ${token}` },
    })).json();
    expect(prefGet.data.alert_preferences.email_alerts).toBe(false);
    expect(prefGet.data.alert_preferences.weekly_digest).toBe(true);
  });

  test('ordinary user is denied admin APIs/UI; synthetic admin reviews analytics, users & report queue', async ({ page }) => {
    test.skip(!ADMIN_PASSWORD, 'BLOCKED: E2E_ADMIN_PASSWORD not provided.');

    const userEmail = uniqueTestEmail('nonadmin');
    const userPass = ephemeralPassword();
    createdEmails.push(userEmail);
    await registerUserViaApi({ full_name: 'Ordinary User', email: userEmail, password: userPass });

    const userToken = await apiLoginToken(userEmail, userPass);
    for (const path of ['/admin/analytics/overview', '/admin/users', '/admin/reports']) {
      const forbidden = await fetch(`${API_BASE}${path}`, {
        headers: { Authorization: `Bearer ${userToken}` },
      });
      expect(forbidden.status).toBe(403);
    }

    // Create a synthetic report owned by userEmail so admin reviews ONLY test-owned record
    const aRes = await fetch(`${API_BASE}/analyses`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${userToken}` },
      body: JSON.stringify({
        source_type: 'text',
        job_title: 'Admin Queue Synthetic Job',
        company_name: 'Synthetic Queue LLC',
        job_description: 'Pay upfront registration fee via crypto wallet immediately.',
      }),
    });
    const analysisId = (await aRes.json()).data.analysis.id;
    const repRes = await fetch(`${API_BASE}/reports`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${userToken}` },
      body: JSON.stringify({
        analysis_id: analysisId,
        reason: 'Upfront payment / registration fee requested',
        details: 'Admin review synthetic test.',
      }),
    });
    expect(repRes.status).toBe(201);
    const reportId = (await repRes.json()).data.report.id;

    // Ordinary user blocked from /admin UI
    await loginViaUi(page, userEmail, userPass);
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.goto('/admin');
    await expect(page.getByText(/Admin Access Required/i).first()).toBeVisible();
    await page.goto('/dashboard');
    await page.getByRole('button', { name: /Sign Out|Logout|Log Out/i }).first().click();
    await expect(page).toHaveURL(/\/$/);

    // Admin logs in -> /admin dashboard analytics, users, reports queue
    await loginViaUi(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByText(/Overview & Analytics/i).first()).toBeVisible();

    // Users Management tab
    const usersPromise = page.waitForResponse(
      (r) => r.url().includes('/api/admin/users') && r.request().method() === 'GET'
    );
    await page.getByRole('button', { name: /Users Management/i }).click();
    expect((await usersPromise).status()).toBe(200);
    await expect(page.getByText(userEmail).first()).toBeVisible();

    // Reported Jobs Queue tab (AdminDashboardPage may already prefetch /api/admin/reports for badge counts)
    await page.getByRole('button', { name: /Reported Jobs Queue/i }).click();
    await expect(page.getByText('Admin Queue Synthetic Job').first()).toBeVisible({ timeout: 10000 });

    // Update synthetic report status via real admin API -> creates notification for userEmail
    const adminToken = await apiLoginToken(ADMIN_EMAIL, ADMIN_PASSWORD);
    const patchRes = await fetch(`${API_BASE}/admin/reports/${reportId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${adminToken}` },
      body: JSON.stringify({ status: 'Reviewed', admin_notes: 'E2E synthetic review completed.' }),
    });
    expect(patchRes.status).toBe(200);
    expect((await patchRes.json()).data.report.status).toBe('Reviewed');

    const userNotifs = await (await fetch(`${API_BASE}/notifications`, {
      headers: { Authorization: `Bearer ${userToken}` },
    })).json();
    expect(userNotifs.data.items.some((n) => /Reviewed/i.test(n.message || n.title || ''))).toBe(true);
  });
});
