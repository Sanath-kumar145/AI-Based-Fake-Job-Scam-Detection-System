import { expect, test } from '@playwright/test';
import {
  API_BASE,
  cleanupTestUser,
  ephemeralPassword,
  trackTestUser,
  uniqueTestEmail,
} from './support/e2eHelpers';

test.describe('Phase 6J-12: Real Authentication & Browser Workflows', () => {
  const createdEmails = [];

  test.afterAll(async () => {
    for (const email of createdEmails) {
      await cleanupTestUser(email);
    }
  });

  test('register, invalid login, valid login, refresh persistence, profile, logout, re-login', async ({ page }) => {
    const email = uniqueTestEmail('auth');
    const password = ephemeralPassword();
    createdEmails.push(email);

    // 1. Unauthenticated protected route redirect
    await page.goto('/dashboard');
    await expect(page).toHaveURL(/\/login$/);

    // 2. Register via UI -> real POST /api/auth/register
    await page.goto('/register');
    const regRespPromise = page.waitForResponse(
      (r) => r.url().includes('/api/auth/register') && r.request().method() === 'POST'
    );
    await page.locator('#reg-name').fill('E2E Auth Tester');
    await page.locator('#reg-email').fill(email);
    await page.locator('#reg-phone').fill('+1 555 010 1234');
    const pwInputs = page.locator('input[type="password"]');
    await pwInputs.nth(0).fill(password);
    await pwInputs.nth(1).fill(password);
    await page.getByRole('button', { name: /Create Account|Register|Sign Up/i }).first().click();

    const regResp = await regRespPromise;
    expect(regResp.status()).toBe(201);
    await trackTestUser(email);
    await expect(page).toHaveURL(/\/login$/);

    // 3. Invalid login -> real 401 with safe error message (no stack trace / token)
    const badLoginPromise = page.waitForResponse(
      (r) => r.url().includes('/api/auth/login') && r.request().method() === 'POST'
    );
    await page.locator('input[type="email"]').first().fill(email);
    await page.locator('input[type="password"]').first().fill('WrongPass999!');
    await page.getByRole('button', { name: /Sign In|Log In/i }).first().click();
    const badLogin = await badLoginPromise;
    expect(badLogin.status()).toBe(401);
    const badBody = await badLogin.json();
    expect(badBody.success).toBe(false);
    expect(JSON.stringify(badBody)).not.toMatch(/Traceback|SECRET_KEY|MONGO_URI/i);
    await expect(page.getByText(/Invalid email or password|incorrect|failed/i).first()).toBeVisible();

    // 4. Valid login -> real 200 -> redirect to /dashboard
    const loginPromise = page.waitForResponse(
      (r) => r.url().includes('/api/auth/login') && r.request().method() === 'POST'
    );
    await page.locator('input[type="password"]').first().fill(password);
    await page.getByRole('button', { name: /Sign In|Log In/i }).first().click();
    const loginResp = await loginPromise;
    expect(loginResp.status()).toBe(200);
    await expect(page).toHaveURL(/\/dashboard$/);

    // 5. Persistence after browser refresh -> real GET /api/auth/me
    const mePromise = page.waitForResponse(
      (r) => r.url().includes('/api/auth/me') && r.request().method() === 'GET'
    );
    await page.reload();
    const meResp = await mePromise;
    expect(meResp.status()).toBe(200);
    await expect(page).toHaveURL(/\/dashboard$/);

    // 6. Profile loads from real GET /api/users/profile
    const profPromise = page.waitForResponse(
      (r) => r.url().includes('/api/users/profile') && r.request().method() === 'GET'
    );
    await page.goto('/profile');
    const profResp = await profPromise;
    expect(profResp.status()).toBe(200);
    await expect(page.locator('input[value="E2E Auth Tester"]').first()).toBeVisible();

    // 7. Logout -> real POST /api/auth/logout
    const logoutBtn = page.getByRole('button', { name: /Sign Out|Logout|Log Out/i }).first();
    const logoutPromise = page.waitForResponse(
      (r) => r.url().includes('/api/auth/logout') && r.request().method() === 'POST'
    );
    await logoutBtn.click();
    const logoutResp = await logoutPromise;
    expect(logoutResp.status()).toBe(200);
    await expect(page).toHaveURL(/\/$/);

    // 8. Re-login with same account succeeds
    await page.goto('/login');
    await page.locator('input[type="email"]').first().fill(email);
    await page.locator('input[type="password"]').first().fill(password);
    await page.getByRole('button', { name: /Sign In|Log In/i }).first().click();
    await expect(page).toHaveURL(/\/dashboard$/);
  });

  test('invalid registration input rejected by backend without leaking internals', async () => {
    const res = await fetch(`${API_BASE}/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        full_name: 'A',
        email: 'not-an-email',
        phone: '12',
        password: 'weak',
      }),
    });
    expect(res.status).toBe(400);
    const body = await res.json();
    expect(body.success).toBe(false);
    expect(JSON.stringify(body)).not.toMatch(/Traceback|ObjectId\(/i);
  });

  test('simulated network failure shows user-friendly message on login', async ({ page }) => {
    // Only network-drop negative test uses route abort; all other tests hit live Flask.
    await page.route('**/api/auth/login', (route) => route.abort('connectionfailed'));
    await page.goto('/login');
    await page.locator('input[type="email"]').first().fill('network.test@jobshield.test');
    await page.locator('input[type="password"]').first().fill('TestPass123!');
    await page.getByRole('button', { name: /Sign In|Log In/i }).first().click();
    await expect(
      page.getByText(/Unable to reach the server|verify the backend/i).first()
    ).toBeVisible();
  });
});
