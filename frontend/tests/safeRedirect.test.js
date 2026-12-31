import { describe, expect, it } from 'vitest';
import { getSafeRedirectPath } from '../src/utils/safeRedirect';

describe('getSafeRedirectPath (Login Redirect Security)', () => {
  it('allows explicitly allowlisted internal workspace routes', () => {
    for (const path of [
      '/dashboard',
      '/analyze',
      '/history',
      '/reports',
      '/notifications',
      '/profile',
    ]) {
      expect(getSafeRedirectPath(path)).toBe(path);
    }
  });

  it('allows valid analysis result paths', () => {
    expect(getSafeRedirectPath('/results/67f1a2b3c4d5e6f708192a3b')).toBe(
      '/results/67f1a2b3c4d5e6f708192a3b'
    );
    expect(getSafeRedirectPath('/results/abc_123-xyz')).toBe('/results/abc_123-xyz');
  });

  it('rejects external URLs, protocol-relative paths, backslashes, and schemes', () => {
    const unsafe = [
      'https://evil.example',
      'http://evil.example/dashboard',
      '//evil.example',
      '///evil.example',
      '/\\evil.example',
      '\\evil.example',
      '/dashboard\\evil',
      'javascript:alert(1)',
      'data:text/html,<script>alert(1)</script>',
      'dashboard',
    ];
    for (const candidate of unsafe) {
      expect(getSafeRedirectPath(candidate)).toBe('/dashboard');
    }
  });

  it('rejects control characters, tabs, newlines, and whitespace', () => {
    const unsafe = [
      '/dashboard\tfoo',
      '/dashboard\n/evil',
      '/dashboard\r\n/evil',
      '/dashboard\u0000',
      '/dashboard\u007F',
      '/results/abc 123',
    ];
    for (const candidate of unsafe) {
      expect(getSafeRedirectPath(candidate)).toBe('/dashboard');
    }
  });

  it('rejects /admin, unknown routes, path traversal, and non-string values', () => {
    const unsafe = [
      '/admin',
      '/results/../../admin',
      '/results/foo/bar',
      '/unknown',
      '/?next=https://evil.example',
      '',
      null,
      undefined,
      { pathname: '/dashboard' },
    ];
    for (const candidate of unsafe) {
      expect(getSafeRedirectPath(candidate)).toBe('/dashboard');
    }
  });
});
