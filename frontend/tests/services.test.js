import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  ApiError,
  apiRequest,
  clearAccessToken,
  getAccessToken,
  registerUnauthorizedHandler,
  setAccessToken,
} from '../src/services/apiClient';
import * as authService from '../src/services/authService';
import * as userService from '../src/services/userService';
import * as analysisService from '../src/services/analysisService';
import * as reportService from '../src/services/reportService';
import * as notificationService from '../src/services/notificationService';
import * as adminService from '../src/services/adminService';

function mockJsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => 'application/json' },
    json: async () => body,
  };
}

describe('Frontend API Services', () => {
  beforeEach(() => {
    localStorage.clear();
    registerUnauthorizedHandler(null);
    globalThis.fetch = vi.fn();
  });

  it('apiClient attaches Bearer token and handles 400/401/403/404/409/500 & network errors', async () => {
    setAccessToken('tok_synthetic');
    globalThis.fetch.mockResolvedValueOnce(mockJsonResponse(200, { success: true, data: { ok: 1 } }));
    const ok = await apiRequest('/health', { auth: true });
    expect(ok.success).toBe(true);
    expect(globalThis.fetch.mock.calls[0][1].headers.Authorization).toBe('Bearer tok_synthetic');

    for (const status of [400, 403, 404, 409, 500]) {
      globalThis.fetch.mockResolvedValueOnce(
        mockJsonResponse(status, { success: false, error: `E_${status}`, message: `Err ${status}` })
      );
      await expect(apiRequest('/test', { auth: true })).rejects.toMatchObject({
        name: 'ApiError',
        status,
        message: `Err ${status}`,
      });
    }

    const on401 = vi.fn();
    registerUnauthorizedHandler(on401);
    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(401, { success: false, error: 'Unauthorized', message: 'Expired' })
    );
    await expect(apiRequest('/auth/me', { auth: true })).rejects.toBeInstanceOf(ApiError);
    expect(getAccessToken()).toBe('');
    expect(on401).toHaveBeenCalledWith('Expired');

    // Network failure
    globalThis.fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await expect(apiRequest('/health')).rejects.toMatchObject({
      status: 0,
      code: 'NETWORK_ERROR',
    });
    clearAccessToken();
  });

  it('authService calls expected endpoints and never sends role on register', async () => {
    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(201, {
        success: true,
        data: { user: { id: 'u1', full_name: 'Synth User', email: 's@example.test', role: 'user', is_active: true } },
      })
    );
    const reg = await authService.register({
      full_name: 'Synth User',
      email: 's@example.test',
      phone: '',
      password: 'Password123!',
    });
    const sentBody = JSON.parse(globalThis.fetch.mock.calls[0][1].body);
    expect(sentBody.role).toBeUndefined();
    expect(reg.user.name).toBe('Synth User');

    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(200, {
        success: true,
        data: {
          access_token: 'jwt_tok',
          user: { id: 'u1', full_name: 'Synth User', email: 's@example.test', role: 'user', is_active: true },
          session: { sid: 'sid1' },
        },
      })
    );
    const loginRes = await authService.login({ email: 's@example.test', password: 'Password123!' });
    expect(loginRes.accessToken).toBe('jwt_tok');
    expect(loginRes.session.sid).toBe('sid1');

    globalThis.fetch.mockResolvedValueOnce(mockJsonResponse(200, { success: true, data: { session: { sid: 'sid1' } } }));
    await authService.keepAliveSession();
    expect(globalThis.fetch.mock.calls[2][0]).toContain('/auth/session/keepalive');
    expect(globalThis.fetch.mock.calls[2][1].method).toBe('POST');

    globalThis.fetch.mockResolvedValueOnce(mockJsonResponse(200, { success: true }));
    await authService.forgotPassword('s@example.test');
    expect(globalThis.fetch.mock.calls[3][0]).toContain('/auth/forgot-password');

    globalThis.fetch.mockResolvedValueOnce(mockJsonResponse(200, { success: true }));
    await authService.resetPassword({ token: 'tok', new_password: 'NewPassword1!' });
    expect(globalThis.fetch.mock.calls[4][0]).toContain('/auth/reset-password');
  });

  it('userService handles profile, preferences, change-password 401 safely, and admin-check 403', async () => {
    setAccessToken('tok');
    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(200, { success: true, data: { user: { id: 'u1', full_name: 'Updated', is_active: true } } })
    );
    const upd = await userService.updateProfile({ full_name: 'Updated', bio: 'QA' });
    expect(upd.user.full_name).toBe('Updated');
    expect(globalThis.fetch.mock.calls[0][1].method).toBe('PUT');

    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(200, {
        success: true,
        data: { alert_preferences: { email_alerts: false, high_risk_push: true, weekly_digest: true } },
      })
    );
    const pref = await userService.updatePreferences({ email_alerts: false, weekly_digest: true });
    expect(pref.alert_preferences.email_alerts).toBe(false);

    // 401 on wrong current password must NOT clear token
    const on401 = vi.fn();
    registerUnauthorizedHandler(on401);
    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(401, { success: false, message: 'Current password incorrect' })
    );
    await expect(
      userService.changePassword({ current_password: 'bad', new_password: 'NewPassword1!' })
    ).rejects.toMatchObject({ status: 401 });
    expect(getAccessToken()).toBe('tok');
    expect(on401).not.toHaveBeenCalled();

    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(403, { success: false, message: 'Forbidden' })
    );
    await expect(userService.checkAdminAccess()).rejects.toMatchObject({ status: 403 });
  });

  it('analysisService normalizes snake_case fields and preserves null confidence', async () => {
    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(201, {
        success: true,
        data: {
          analysis: {
            id: 'a1',
            source_type: 'text',
            job_title: 'Analyst',
            risk_score: 64,
            classification: 'Suspicious',
            confidence: null,
            ml_probability: 0.62,
            analysis_engine: 'hybrid',
          },
        },
      })
    );
    const created = await analysisService.createAnalysis({ source_type: 'text', job_description: 'Test role' });
    expect(created.riskScore).toBe(64);
    expect(created.confidence).toBeNull();
    expect(created.analysisEngine).toBe('hybrid');

    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(200, {
        success: true,
        data: {
          items: [{ id: 'a1', risk_score: 12, classification: 'Potentially Genuine' }],
          pagination: { page: 2, limit: 6, total: 8, total_pages: 2 },
          summary: { total: 8, genuine: 5, suspicious: 2, high_risk: 1, avg_risk_score: 28 },
        },
      })
    );
    const list = await analysisService.getAnalyses({ page: 2, limit: 6, q: 'dev', risk: 'genuine', days: '30' });
    expect(list.pagination.totalPages).toBe(2);
    expect(list.summary.highRisk).toBe(1);
    expect(globalThis.fetch.mock.calls[1][0]).toContain('risk=genuine');
  });

  it('reportService, notificationService, and adminService call correct routes and normalize payloads', async () => {
    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(201, {
        success: true,
        data: { report: { id: 'r1', analysis_id: 'a1', job_title: 'Role', status: 'Pending' } },
      })
    );
    const rep = await reportService.submitReport({ analysis_id: 'a1', reason: 'Payment request' });
    expect(rep.scanId).toBe('a1');
    expect(rep.status).toBe('Pending');

    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(200, {
        success: true,
        data: {
          items: [{ id: 'n1', title: 'Update', message: 'Status changed', read: false }],
          unread_count: 1,
          pagination: { page: 1, limit: 20, total: 1, total_pages: 1 },
        },
      })
    );
    const notifs = await notificationService.getNotifications({ filter: 'unread' });
    expect(notifs.unreadCount).toBe(1);
    expect(globalThis.fetch.mock.calls[1][0]).toContain('filter=unread');

    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(200, { success: true, data: { modified_count: 3, unread_count: 0 } })
    );
    const readAll = await notificationService.markAllNotificationsRead();
    expect(readAll.modifiedCount).toBe(3);

    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(200, {
        success: true,
        data: {
          days: 14,
          scans: { total: 10, genuine: 6, suspicious: 3, high_risk: 1, avg_risk_score: 32 },
          reports: { total: 2, pending: 1, reviewed: 1, confirmed_scam: 0, dismissed: 0 },
          users: { total: 4, active: 3, inactive: 1 },
          trend: [],
          top_keywords: [{ keyword: 'deposit', count: 2 }],
        },
      })
    );
    const overview = await adminService.getAdminOverview(14);
    expect(overview.scans.highRisk).toBe(1);
    expect(overview.topKeywords[0].keyword).toBe('deposit');

    globalThis.fetch.mockResolvedValueOnce(
      mockJsonResponse(200, {
        success: true,
        data: { user: { id: 'u2', full_name: 'Member', is_active: false, role: 'user' } },
      })
    );
    const toggled = await adminService.updateAdminUserStatus('u2', false);
    expect(toggled.isActive).toBe(false);
    expect(globalThis.fetch.mock.calls[4][1].method).toBe('PATCH');
  });
});
