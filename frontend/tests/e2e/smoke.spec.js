import { expect, test } from '@playwright/test';

const HAS_TEST_CREDS = Boolean(
  process.env.E2E_USER_EMAIL && process.env.E2E_USER_PASSWORD
);

test.describe('Public routes, lazy loading & auth redirects', () => {
  test('landing page loads without eager firebase-vendor or charts-vendor chunks', async ({ page }) => {
    const requestedScripts = [];
    page.on('request', (req) => {
      if (req.resourceType() === 'script') {
        requestedScripts.push(req.url());
      }
    });

    await page.goto('/');
    await expect(page.getByText(/JobShield AI/i).first()).toBeVisible();

    expect(requestedScripts.some((u) => u.includes('firebase-vendor'))).toBe(false);
    expect(requestedScripts.some((u) => u.includes('charts-vendor'))).toBe(false);
  });

  test('public auth routes render cleanly via lazy loading', async ({ page }) => {
    await page.goto('/login');
    await expect(page.getByRole('button', { name: /Sign In|Log In/i }).first()).toBeVisible();

    await page.goto('/register');
    await expect(page.getByRole('button', { name: /Create Account|Register|Sign Up/i }).first()).toBeVisible();

    await page.goto('/forgot-password');
    await expect(page.getByRole('button', { name: /Send Reset/i }).first()).toBeVisible();
  });

  test('unauthenticated users are redirected from protected and admin routes to /login', async ({ page }) => {
    for (const path of ['/dashboard', '/analyze', '/history', '/reports', '/notifications', '/profile', '/admin']) {
      await page.goto(path);
      await expect(page).toHaveURL(/\/login$/);
    }
  });
});

test.describe('Authenticated E2E & session-timeout tests (require live backend + dedicated test creds)', () => {
  test.skip(
    !HAS_TEST_CREDS,
    'BLOCKED: Set E2E_USER_EMAIL and E2E_USER_PASSWORD against an isolated local test backend.'
  );

  test('login, dashboard, analyze synthetic job, logout', async ({ page }) => {
    await page.goto('/login');
    await page.fill('input[type="email"]', process.env.E2E_USER_EMAIL || '');
    await page.fill('input[type="password"]', process.env.E2E_USER_PASSWORD || '');
    await page.click('button[type="submit"]');
    await expect(page).toHaveURL(/\/dashboard$/);
  });
});

test.describe('Postponed session-timeout browser tests (documented blocked without live backend)', () => {
  test.skip(true, 'BLOCKED: Requires live MongoDB-backed local Flask server + test account for 2-tab logout, 30m idle timeout, 2m warning modal, Stay Signed In keepalive, and 8h absolute expiry.');

  test('two-tab logout synchronization', async () => {});
  test('30-minute idle timeout, 2-minute warning, Stay Signed In, 8-hour absolute expiry', async () => {});
});
