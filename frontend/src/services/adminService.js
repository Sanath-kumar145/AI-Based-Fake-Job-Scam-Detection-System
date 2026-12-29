import { apiRequest } from './apiClient';

function normalizePagination(pagination, fallbackPage, fallbackLimit) {
  return {
    page: Number(pagination?.page ?? fallbackPage),
    limit: Number(pagination?.limit ?? fallbackLimit),
    total: Number(pagination?.total ?? 0),
    totalPages: Number(pagination?.total_pages ?? 0),
  };
}

export function normalizeAdminUser(raw) {
  if (!raw || typeof raw !== 'object') return null;
  return {
    id: raw.id,
    fullName: raw.full_name || 'User',
    email: raw.email || '',
    role: raw.role || 'user',
    isActive: Boolean(raw.is_active),
    scansCount: Number(raw.scans_count ?? 0),
    createdAt: raw.created_at || null,
  };
}

export async function getAdminOverview(days = 14) {
  const params = new URLSearchParams();
  params.set('days', String(days));

  const response = await apiRequest(
    `/admin/analytics/overview?${params.toString()}`,
    {
      method: 'GET',
      auth: true,
    }
  );
  const data = response?.data || {};
  const scans = data.scans || {};
  const reports = data.reports || {};
  const users = data.users || {};

  return {
    days: Number(data.days ?? days),
    scans: {
      total: Number(scans.total ?? 0),
      genuine: Number(scans.genuine ?? 0),
      suspicious: Number(scans.suspicious ?? 0),
      highRisk: Number(scans.high_risk ?? 0),
      avgRiskScore: Number(scans.avg_risk_score ?? 0),
      recentWindowTotal: Number(scans.recent_window_total ?? 0),
      previousWindowTotal: Number(scans.previous_window_total ?? 0),
      changePct:
        scans.change_pct === null || scans.change_pct === undefined
          ? null
          : Number(scans.change_pct),
    },
    reports: {
      total: Number(reports.total ?? 0),
      pending: Number(reports.pending ?? 0),
      reviewed: Number(reports.reviewed ?? 0),
      confirmedScam: Number(reports.confirmed_scam ?? 0),
      dismissed: Number(reports.dismissed ?? 0),
    },
    users: {
      total: Number(users.total ?? 0),
      active: Number(users.active ?? 0),
      inactive: Number(users.inactive ?? 0),
    },
    trend: Array.isArray(data.trend)
      ? data.trend.map((row) => ({
          date: row.date,
          genuine: Number(row.genuine ?? 0),
          suspicious: Number(row.suspicious ?? 0),
          highRisk: Number(row.high_risk ?? 0),
        }))
      : [],
    topKeywords: Array.isArray(data.top_keywords)
      ? data.top_keywords.map((row) => ({
          keyword: String(row.keyword || ''),
          count: Number(row.count ?? 0),
        }))
      : [],
  };
}

export async function getAdminUsers({ page = 1, limit = 20, q = '' } = {}) {
  const params = new URLSearchParams();
  params.set('page', String(page));
  params.set('limit', String(limit));
  if (q && q.trim()) {
    params.set('q', q.trim());
  }

  const response = await apiRequest(`/admin/users?${params.toString()}`, {
    method: 'GET',
    auth: true,
  });
  const data = response?.data || {};
  return {
    items: Array.isArray(data.items)
      ? data.items.map(normalizeAdminUser).filter(Boolean)
      : [],
    pagination: normalizePagination(data.pagination, page, limit),
  };
}

export async function updateAdminUserStatus(userId, isActive) {
  const response = await apiRequest(
    `/admin/users/${encodeURIComponent(userId)}/status`,
    {
      method: 'PATCH',
      body: { is_active: Boolean(isActive) },
      auth: true,
    }
  );
  return normalizeAdminUser(response?.data?.user);
}

export async function getAdminModelEvaluation() {
  const response = await apiRequest('/admin/model-evaluation', {
    method: 'GET',
    auth: true,
  });
  return response?.data || null;
}
