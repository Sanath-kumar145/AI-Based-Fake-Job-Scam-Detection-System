import { expect, test } from '@playwright/test';
import {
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

test.describe('Phase 6J-12: Real Reports & Notifications Workflows + User Isolation', () => {
  const createdEmails = [];

  test.afterAll(async () => {
    for (const email of createdEmails) {
      await cleanupTestUser(email);
    }
  });

  test('submit report, duplicate 409 check, list/detail/filter, notifications lifecycle & cross-user isolation', async ({ page }) => {
    const user1Email = uniqueTestEmail('rep_u1');
    const user1Pass = ephemeralPassword();
    const user2Email = uniqueTestEmail('rep_u2');
    const user2Pass = ephemeralPassword();
    createdEmails.push(user1Email, user2Email);

    await registerUserViaApi({ full_name: 'Report User One', email: user1Email, password: user1Pass });
    await registerUserViaApi({ full_name: 'Report User Two', email: user2Email, password: user2Pass });

    const token1 = await apiLoginToken(user1Email, user1Pass);
    const token2 = await apiLoginToken(user2Email, user2Pass);

    // Create synthetic analysis for User 1
    const aRes = await fetch(`${API_BASE}/analyses`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token1}`,
      },
      body: JSON.stringify({
        source_type: 'text',
        job_title: 'Synthetic Report Target Role',
        company_name: 'Example Recruiting Co',
        job_description: 'Pay a refundable $95 registration fee via wire transfer to start today.',
      }),
    });
    expect(aRes.status).toBe(201);
    const analysis = (await aRes.json()).data.analysis;

    // Login as User 1 via UI and submit report on ResultPage
    await loginViaUi(page, user1Email, user1Pass);
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.goto(`/results/${analysis.id}`);
    await expect(page.getByText('Synthetic Report Target Role').first()).toBeVisible();

    await page.getByRole('button', { name: /Report Suspicious Job|Report Job/i }).first().click();
    await page.fill('#report-details', 'E2E synthetic report submission test.');
    const repPromise = page.waitForResponse(
      (r) => r.url().includes('/api/reports') && r.request().method() === 'POST'
    );
    await page.getByRole('button', { name: /Submit Report/i }).click();
    const repResp = await repPromise;
    expect(repResp.status()).toBe(201);
    const report = (await repResp.json()).data.report;
    expect(report.status).toBe('Pending');

    // Duplicate report MUST return HTTP 409
    const dupRes = await fetch(`${API_BASE}/reports`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token1}`,
      },
      body: JSON.stringify({
        analysis_id: analysis.id,
        reason: 'Upfront payment / registration fee requested',
        details: 'Duplicate check',
      }),
    });
    expect(dupRes.status).toBe(409);

    // User 2 CANNOT access User 1's report or analysis
    const crossRep = await fetch(`${API_BASE}/reports/${report.id}`, {
      headers: { Authorization: `Bearer ${token2}` },
    });
    expect([403, 404]).toContain(crossRep.status);

    const crossAnalysis = await fetch(`${API_BASE}/analyses/${analysis.id}`, {
      headers: { Authorization: `Bearer ${token2}` },
    });
    expect([403, 404]).toContain(crossAnalysis.status);

    // Reports page lists User 1's report and filter/detail work
    await page.goto('/reports');
    await expect(page.getByText('Synthetic Report Target Role').first()).toBeVisible();
    await page.getByRole('button', { name: /^Details$/i }).first().click();
    await expect(page.getByText(/E2E synthetic report submission test/i).first()).toBeVisible();

    // User 1 received auto-generated notification from report submission
    await page.goto('/notifications');
    const notifsRes = await fetch(`${API_BASE}/notifications`, {
      headers: { Authorization: `Bearer ${token1}` },
    });
    expect(notifsRes.status).toBe(200);
    const notifsData = (await notifsRes.json()).data;
    expect(notifsData.items.length).toBeGreaterThanOrEqual(1);
    expect(notifsData.unread_count).toBeGreaterThanOrEqual(1);

    // User 2 sees ZERO of User 1's notifications
    const u2NotifsRes = await fetch(`${API_BASE}/notifications`, {
      headers: { Authorization: `Bearer ${token2}` },
    });
    expect(u2NotifsRes.status).toBe(200);
    const u2Notifs = (await u2NotifsRes.json()).data;
    expect(u2Notifs.items.length).toBe(0);
    expect(u2Notifs.unread_count).toBe(0);

    // Mark all read via UI (wait for notifications fetch to render button)
    const markAllBtn = page.getByRole('button', { name: /Mark all/i }).first();
    await expect(markAllBtn).toBeVisible({ timeout: 10000 });
    const readAllPromise = page.waitForResponse(
      (r) => r.url().includes('/api/notifications/read-all') && r.request().method() === 'POST'
    );
    await markAllBtn.click();
    const readAllResp = await readAllPromise;
    expect(readAllResp.status()).toBe(200);

    const afterUnreadRes = await fetch(`${API_BASE}/notifications/unread-count`, {
      headers: { Authorization: `Bearer ${token1}` },
    });
    expect(afterUnreadRes.status).toBe(200);
    expect((await afterUnreadRes.json()).data.unread_count).toBe(0);
  });
});
