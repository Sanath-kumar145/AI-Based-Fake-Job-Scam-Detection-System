import crypto from 'node:crypto';

export const BACKEND_ORIGIN = (process.env.E2E_BACKEND_ORIGIN || 'http://127.0.0.1:5055').replace(/\/+$/, '');
export const API_BASE = `${BACKEND_ORIGIN}/api`;
export const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL || 'e2e.admin@jobshield.test';
export const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD || '';

export function uniqueTestEmail(prefix) {
  const slug = crypto.randomBytes(4).toString('hex');
  return `${prefix}.${slug}@jobshield.test`;
}

export function ephemeralPassword() {
  // Meets >=8 chars, letter + number policy, generated per run (never printed).
  return `E2ePass${crypto.randomBytes(6).toString('hex')}9`;
}

export async function getBackendStatus() {
  const res = await fetch(`${BACKEND_ORIGIN}/__e2e__/status`);
  if (!res.ok) throw new Error(`Backend status failed: ${res.status}`);
  return res.json();
}

export async function trackTestUser(email) {
  const res = await fetch(`${BACKEND_ORIGIN}/__e2e__/track-user`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  });
  return res.ok;
}

export async function cleanupTestUser(email) {
  const res = await fetch(`${BACKEND_ORIGIN}/__e2e__/cleanup-user`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  });
  return res.ok;
}

export async function backdateSession(email, mode) {
  const res = await fetch(`${BACKEND_ORIGIN}/__e2e__/backdate-session`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, mode }),
  });
  if (!res.ok) {
    throw new Error(`backdate-session failed (${res.status}) for mode=${mode}`);
  }
  return res.json();
}

export async function registerUserViaApi({ full_name, email, phone = '+1 555 010 9999', password }) {
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ full_name, email, phone, password }),
  });
  const body = await res.json();
  if (!res.ok) {
    throw new Error(`register failed (${res.status}): ${body?.message || body?.error}`);
  }
  await trackTestUser(email);
  return body.data.user;
}

export async function loginViaUi(page, email, password) {
  await page.goto('/login');
  await page.getByLabel(/Email/i).first().fill(email);
  await page.locator('input[type="password"]').first().fill(password);
  await page.getByRole('button', { name: /Sign In|Log In/i }).first().click();
}
