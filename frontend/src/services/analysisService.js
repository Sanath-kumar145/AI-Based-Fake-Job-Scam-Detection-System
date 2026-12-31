import { apiRequest } from './apiClient';

/**
 * Map a backend snake_case analysis object to the field names used by existing UI components.
 * Preserves null values honestly (never fabricates ML confidence or model versions).
 */
export function normalizeAnalysis(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const sourceType = raw.source_type || 'text';
  const entities = raw.entities || {};

  return {
    id: raw.id,
    sourceType,
    jobTitle:
      raw.job_title ||
      (sourceType === 'url' ? raw.job_url || 'URL Metadata Scan' : 'Untitled Role'),
    companyName:
      raw.company_name ||
      (sourceType === 'url' ? 'URL Metadata Only' : 'Not provided'),
    website: raw.website || raw.job_url || 'Not provided',
    contactEmail: raw.contact_email || 'Not provided',
    salaryRange: raw.salary_range || 'Not disclosed',
    requiredSkills: raw.required_skills || null,
    experience: raw.experience || null,
    applicationLink: raw.application_link || raw.job_url || 'Not provided',
    jobUrl: raw.job_url || null,
    jobDescription: raw.job_description || '',
    riskScore: Number(raw.risk_score ?? 0),
    classification: raw.classification || 'Potentially Genuine',
    confidence: raw.confidence ?? null,
    mlProbability: raw.ml_probability ?? null,
    analysisEngine: raw.analysis_engine || 'rules-only',
    modelVersion: raw.model_version ?? null,
    summary: raw.summary || '',
    flaggedKeywords: Array.isArray(raw.flagged_keywords) ? raw.flagged_keywords : [],
    warnings: Array.isArray(raw.warnings) ? raw.warnings : [],
    verification: Array.isArray(raw.verification) ? raw.verification : [],
    featureBreakdown: Array.isArray(raw.feature_breakdown)
      ? raw.feature_breakdown
      : [],
    entities: {
      title: entities.title || raw.job_title || null,
      company: entities.company || raw.company_name || null,
      salary: entities.salary || raw.salary_range || 'Not disclosed',
      experience: entities.experience || 'Not specified',
      employmentType: entities.employment_type || 'Not specified',
      skills: Array.isArray(entities.skills) ? entities.skills : [],
      responsibilities: Array.isArray(entities.responsibilities)
        ? entities.responsibilities
        : [],
    },
    reported: Boolean(raw.reported),
    analyzedAt: raw.analyzed_at || raw.created_at || null,
  };
}

export async function createAnalysis(payload) {
  const response = await apiRequest('/analyses', {
    method: 'POST',
    body: payload,
    auth: true,
  });
  return normalizeAnalysis(response?.data?.analysis);
}

export async function getAnalyses({
  page = 1,
  limit = 6,
  q = '',
  risk = 'all',
  days = 'all',
} = {}) {
  const params = new URLSearchParams();
  params.set('page', String(page));
  params.set('limit', String(limit));
  if (q && q.trim()) params.set('q', q.trim());
  if (risk && risk !== 'all') params.set('risk', risk);
  if (days && days !== 'all') params.set('days', String(days));

  const response = await apiRequest(`/analyses?${params.toString()}`, {
    method: 'GET',
    auth: true,
  });

  const data = response?.data || {};
  const pagination = data.pagination || {};
  const summary = data.summary || {};

  return {
    items: Array.isArray(data.items)
      ? data.items.map(normalizeAnalysis).filter(Boolean)
      : [],
    pagination: {
      page: Number(pagination.page ?? page),
      limit: Number(pagination.limit ?? limit),
      total: Number(pagination.total ?? 0),
      totalPages: Number(pagination.total_pages ?? 1),
    },
    summary: {
      total: Number(summary.total ?? 0),
      genuine: Number(summary.genuine ?? 0),
      suspicious: Number(summary.suspicious ?? 0),
      highRisk: Number(summary.high_risk ?? 0),
      avgRiskScore: Number(summary.avg_risk_score ?? 0),
    },
  };
}

export async function getAnalysisById(analysisId) {
  const response = await apiRequest(
    `/analyses/${encodeURIComponent(analysisId)}`,
    {
      method: 'GET',
      auth: true,
    }
  );
  return normalizeAnalysis(response?.data?.analysis);
}

export async function deleteAnalysis(analysisId) {
  return apiRequest(`/analyses/${encodeURIComponent(analysisId)}`, {
    method: 'DELETE',
    auth: true,
  });
}
