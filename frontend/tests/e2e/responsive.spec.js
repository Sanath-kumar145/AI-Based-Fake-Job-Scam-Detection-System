import { expect, test } from '@playwright/test';
import {
  ADMIN_EMAIL,
  ADMIN_PASSWORD,
  cleanupTestUser,
  ephemeralPassword,
  loginViaUi,
  registerUserViaApi,
  uniqueTestEmail,
} from './support/e2eHelpers';

const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'mobile', width: 390, height: 844 },
];

const PUBLIC_ROUTES = ['/', '/login', '/register', '/forgot-password', '/reset-password'];
const USER_ROUTES = ['/dashboard', '/analyze', '/history', '/reports', '/notifications', '/profile'];

async function assertNoHorizontalOverflow(page, route, vpName) {
  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(
    metrics.scrollWidth,
    `Horizontal overflow on ${route} at ${vpName} (${metrics.scrollWidth} > ${metrics.innerWidth})`
  ).toBeLessThanOrEqual(metrics.innerWidth + 1);
}

test.describe('Phase 6J-22: Responsive Design Audit (Desktop, Tablet, Mobile)', () => {
  const createdEmails = [];

  test.afterAll(async () => {
    for (const email of createdEmails) {
      await cleanupTestUser(email);
    }
  });

  for (const vp of VIEWPORTS) {
    test(`public routes have no horizontal overflow at ${vp.name} (${vp.width}x${vp.height})`, async ({ page }) => {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      for (const route of PUBLIC_ROUTES) {
        await page.goto(route);
        await page.waitForTimeout(300);
        await assertNoHorizontalOverflow(page, route, vp.name);
      }
    });

    test(`authenticated user & admin pages have no horizontal overflow at ${vp.name} (${vp.width}x${vp.height})`, async ({ page }) => {
      await page.setViewportSize({ width: vp.width, height: vp.height });

      const email = uniqueTestEmail(`resp_${vp.name}`);
      const password = ephemeralPassword();
      createdEmails.push(email);
      await registerUserViaApi({ full_name: `Resp ${vp.name}`, email, password });

      await loginViaUi(page, email, password);
      await expect(page).toHaveURL(/\/dashboard$/);

      for (const route of USER_ROUTES) {
        await page.goto(route);
        await page.waitForTimeout(350);
        await assertNoHorizontalOverflow(page, route, vp.name);
      }

      // Check mobile sidebar menu button opens cleanly on mobile
      if (vp.name === 'mobile') {
        const menuBtn = page.getByRole('button', { name: /Open navigation menu|menu/i }).first();
        if (await menuBtn.isVisible()) {
          await menuBtn.click();
          await expect(page.getByRole('link', { name: /Dashboard/i }).first()).toBeVisible();
        }
      }

      // Logout and check /admin + Model Evaluation tab
      if (ADMIN_PASSWORD) {
        await page.goto('/dashboard');
        if (vp.name === 'mobile') {
          const menuBtn = page.getByRole('button', { name: /Open navigation menu|menu/i }).first();
          if (await menuBtn.isVisible()) await menuBtn.click();
        }
        await page.getByRole('button', { name: /Sign Out|Logout|Log Out/i }).first().click();
        await expect(page).toHaveURL(/\/$/);
        await loginViaUi(page, ADMIN_EMAIL, ADMIN_PASSWORD);
        await expect(page).toHaveURL(/\/admin$/);
        await page.waitForTimeout(400);
        await assertNoHorizontalOverflow(page, '/admin (overview)', vp.name);

        await page.getByRole('button', { name: /Model Evaluation/i }).click();
        await page.waitForTimeout(400);
        await assertNoHorizontalOverflow(page, '/admin (evaluation)', vp.name);
        await expect(page.getByText(/2012–2014|2012-2014/i).first()).toBeVisible();
      }
    });
  }
});
