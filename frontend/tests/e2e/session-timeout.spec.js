import { expect, test } from '@playwright/test';
import {
  API_BASE,
  backdateSession,
  cleanupTestUser,
  ephemeralPassword,
  loginViaUi,
  registerUserViaApi,
  uniqueTestEmail,
} from './support/e2eHelpers';

/**
 * NOTE ON TIMING METHODOLOGY:
 * Production timeout settings remain completely unchanged (30m idle, 8h absolute, 2m warning).
 * Tests 2-5 use the isolated harness's /__e2e__/backdate-session endpoint to mutate the
 * server-side session timestamps in the in-memory database so both real backend 401/200
 * enforcement and real frontend modal/redirect behavior are exercised WITHOUT modifying
 * production timeout constants. This is SIMULATED-TIME verification, NOT an actual
 * 30-minute or 8-hour wall-clock elapsed-time run.
 */
test.describe('Phase 6J-12: Session Timeout & Cross-Tab Synchronization (Simulated Server Time)', () => {
  const createdEmails = [];

  test.afterAll(async () => {
    for (const email of createdEmails) {
      await cleanupTestUser(email);
    }
  });

  test('1. two-tab logout synchronization clears session in second tab', async ({ context }) => {
    const email = uniqueTestEmail('sess_tabs');
    const password = ephemeralPassword();
    createdEmails.push(email);
    await registerUserViaApi({ full_name: 'Tab Sync User', email, password });

    const tab1 = await context.newPage();
    await loginViaUi(tab1, email, password);
    await expect(tab1).toHaveURL(/\/dashboard$/);

    const tab2 = await context.newPage();
    await tab2.goto('/dashboard');
    await expect(tab2).toHaveURL(/\/dashboard$/);

    // Logout in tab 1 -> navigates tab 1 to '/' and localStorage event clears tab 2 to '/login'
    await tab1.getByRole('button', { name: /Sign Out|Logout|Log Out/i }).first().click();
    await expect(tab1).toHaveURL(/\/$/);
    await expect(tab2).toHaveURL(/\/login$/, { timeout: 10000 });
  });

  test('2 & 3. 2-minute warning modal appears and Stay Signed In refreshes idle without extending 8h absolute expiry', async ({ page }) => {
    const email = uniqueTestEmail('sess_warn');
    const password = ephemeralPassword();
    createdEmails.push(email);
    await registerUserViaApi({ full_name: 'Warn User', email, password });

    // Install simulated clock BEFORE navigation so we test the real 2-minute warning window
    // without modifying production timeout settings (30m idle / 8h absolute / 2m warning)
    // and without GET /api/auth/me resetting last_activity_at on reload.
    await page.clock.install();
    await loginViaUi(page, email, password);
    await expect(page).toHaveURL(/\/dashboard$/);

    const beforeMe = await page.evaluate(async (apiBase) => {
      const tok = localStorage.getItem('jobshield_access_token');
      const r = await fetch(`${apiBase}/auth/me`, { headers: { Authorization: `Bearer ${tok}` } });
      return r.json();
    }, API_BASE);
    const originalAbsolute = beforeMe.data.session.absolute_expires_at;

    // Fast-forward client clock by 28m10s (~1m50s left before 30m idle timeout)
    await page.clock.fastForward(28 * 60 * 1000 + 10_000);

    // Real SessionTimeoutModal opens inside the 2-minute warning window
    await expect(page.getByText(/Your Session Is About to Expire/i).first()).toBeVisible({
      timeout: 10000,
    });

    // Click "Stay Signed In" -> real POST /api/auth/session/keepalive
    const keepalivePromise = page.waitForResponse(
      (r) => r.url().includes('/api/auth/session/keepalive') && r.request().method() === 'POST'
    );
    await page.getByRole('button', { name: /Stay Signed In/i }).click();
    const keepaliveResp = await keepalivePromise;
    expect(keepaliveResp.status()).toBe(200);
    const keepaliveJson = await keepaliveResp.json();

    // Crucial invariant: keepalive refreshes idle expiry but NEVER extends absolute expiry
    expect(keepaliveJson.data.session.absolute_expires_at).toBe(originalAbsolute);
    await expect(page.getByRole('button', { name: /Stay Signed In/i })).not.toBeVisible();
  });

  test('4. 30-minute idle timeout is strictly enforced by backend (401) and clears frontend session', async ({ page }) => {
    const email = uniqueTestEmail('sess_idle');
    const password = ephemeralPassword();
    createdEmails.push(email);
    await registerUserViaApi({ full_name: 'Idle User', email, password });

    await loginViaUi(page, email, password);
    await expect(page).toHaveURL(/\/dashboard$/);

    await backdateSession(email, 'expired_idle');

    // Reload hits GET /api/auth/me -> real server returns 401
    const mePromise = page.waitForResponse(
      (r) => r.url().includes('/api/auth/me') && r.request().method() === 'GET'
    );
    await page.reload();
    const meResp = await mePromise;
    expect(meResp.status()).toBe(401);
    await expect(page).toHaveURL(/\/login$/);
  });

  test('5. 8-hour absolute expiry is strictly enforced by backend (401) even with recent activity', async ({ page }) => {
    const email = uniqueTestEmail('sess_abs');
    const password = ephemeralPassword();
    createdEmails.push(email);
    await registerUserViaApi({ full_name: 'Abs User', email, password });

    await loginViaUi(page, email, password);
    await expect(page).toHaveURL(/\/dashboard$/);

    const token = await page.evaluate(() => localStorage.getItem('jobshield_access_token'));
    await backdateSession(email, 'expired_absolute');

    // Direct keepalive attempt MUST be rejected with 401
    const kaRes = await fetch(`${API_BASE}/auth/session/keepalive`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(kaRes.status).toBe(401);

    await page.reload();
    await expect(page).toHaveURL(/\/login$/);
  });
});
