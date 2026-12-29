import { apiRequest } from './apiClient';

export const REPORT_STATUSES = [
  'Pending',
  'Reviewed',
  'Confirmed Scam',
  'Dismissed',
];

/**
 * Map a backend snake_case report object to the camelCase shape used by UI components.
 * Preserves null values honestly (e.g. standalone reports have null scanId and riskScore).
 */
export function normalizeReport(raw) {
  if (!raw || typeof raw !== 'object') return null;

  const report = {
    id: raw.id,
    scanId: raw.analysis_id ?? null,
    jobTitle: raw.job_title || 'Reported Listing',
    companyName: raw.company_name || 'Unknown Company',
    jobDescription: raw.job_description ?? null,
    jobUrl: raw.job_url ?? null,
    riskScore: raw.risk_score != null ? Number(raw.risk_score) : null,
    reason: raw.reason || '',
    details: raw.details || '',
    status: raw.status || 'Pending',
    adminNotes: raw.admin_notes || '',
    submittedAt: raw.submitted_at || null,
    updatedAt: raw.updated_at || null,
  };

  // Admin-only fields returned exclusively by /api/admin/reports*
  if ('reported_by' in raw) report.reportedBy = raw.reported_by || '';
  if ('reporter_email' in raw) report.reporterEmail = raw.reporter_email || '';
  if ('reviewed_by' in raw) report.reviewedBy = raw.reviewed_by ?? null;
  if ('reviewed_at' in raw) report.reviewedAt = raw.reviewed_at ?? null;

  return report;
}

function normalizePagination(pagination, fallbackPage, fallbackLimit) {
  const page = Number(pagination?.page ?? fallbackPage);
  const limit = Number(pagination?.limit ?? fallbackLimit);
  const total = Number(pagination?.total ?? 0);
  const totalPages = Number(pagination?.total_pages ?? 0);
  return { page, limit, total, totalPages };
}

export async function submitReport({
  analysis_id,
  job_title,
  company_name,
  job_description,
  job_url,
  reason,
  details,
} = {}) {
  const body = { reason };

  if (analysis_id) body.analysis_id = analysis_id;
  if (job_title !== undefined && job_title !== null && String(job_title).trim()) {
    body.job_title = String(job_title).trim();
  }
  if (company_name !== undefined && company_name !== null && String(company_name).trim()) {
    body.company_name = String(company_name).trim();
  }
  if (job_description !== undefined && job_description !== null && String(job_description).trim()) {
    body.job_description = String(job_description).trim();
  }
  if (job_url !== undefined && job_url !== null && String(job_url).trim()) {
    body.job_url = String(job_url).trim();
  }
  if (details !== undefined && details !== null) {
    body.details = String(details).trim();
  }

  const response = await apiRequest('/reports', {
    method: 'POST',
    body,
    auth: true,
  });

  return normalizeReport(response?.data?.report);
}

export async function getMyReports({
  page = 1,
  limit = 10,
  status = 'all',
} = {}) {
  const params = new URLSearchParams();
  params.set('page', String(page));
  params.set('limit', String(limit));
  if (status && status !== 'all') {
    params.set('status', status);
  }

  const response = await apiRequest(`/reports?${params.toString()}`, {
    method: 'GET',
    auth: true,
  });

  const data = response?.data || {};
  return {
    items: Array.isArray(data.items)
      ? data.items.map(normalizeReport).filter(Boolean)
      : [],
    pagination: normalizePagination(data.pagination, page, limit),
  };
}

export async function getReportById(reportId) {
  const response = await apiRequest(
    `/reports/${encodeURIComponent(reportId)}`,
    {
      method: 'GET',
      auth: true,
    }
  );
  return normalizeReport(response?.data?.report);
}

export async function getAdminReports({
  page = 1,
  limit = 20,
  status = 'all',
  q = '',
} = {}) {
  const params = new URLSearchParams();
  params.set('page', String(page));
  params.set('limit', String(limit));
  if (status && status !== 'all') {
    params.set('status', status);
  }
  if (q && q.trim()) {
    params.set('q', q.trim());
  }

  const response = await apiRequest(`/admin/reports?${params.toString()}`, {
    method: 'GET',
    auth: true,
  });

  const data = response?.data || {};
  return {
    items: Array.isArray(data.items)
      ? data.items.map(normalizeReport).filter(Boolean)
      : [],
    pagination: normalizePagination(data.pagination, page, limit),
  };
}

export async function updateAdminReport(reportId, updates = {}) {
  const body = {};
  if (updates.status !== undefined) body.status = updates.status;
  if (updates.admin_notes !== undefined) body.admin_notes = updates.admin_notes;

  const response = await apiRequest(
    `/admin/reports/${encodeURIComponent(reportId)}`,
    {
      method: 'PATCH',
      body,
      auth: true,
    }
  );

  return normalizeReport(response?.data?.report);
}
