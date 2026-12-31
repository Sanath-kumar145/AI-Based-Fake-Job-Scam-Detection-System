import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Briefcase,
  Building2,
  CheckCircle2,
  DollarSign,
  Flag,
  Globe,
  Info,
  Loader2,
  Mail,
  Printer,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import RiskGauge from '../components/RiskGauge';
import RiskBadge from '../components/RiskBadge';
import Modal from '../components/Modal';
import { useData } from '../context/DataContext';
import { getAnalysisById } from '../services/analysisService';
import { formatDateTime, getRiskMeta, highlightKeywords } from '../utils/theme';

export default function ResultPage() {
  const { id } = useParams();
  const { submitReport, markAnalysisReported } = useData();

  const [scan, setScan] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [notFound, setNotFound] = useState(false);

  const [reportOpen, setReportOpen] = useState(false);
  const [reportReason, setReportReason] = useState('Upfront payment / registration fee requested');
  const [reportDetails, setReportDetails] = useState('');
  const [reportSubmitting, setReportSubmitting] = useState(false);
  const [reportError, setReportError] = useState('');
  const [reportToastMessage, setReportToastMessage] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError('');
    setNotFound(false);

    (async () => {
      try {
        const fetched = await getAnalysisById(id);
        if (active) {
          setScan(fetched);
          if (!fetched) setNotFound(true);
        }
      } catch (err) {
        if (!active) return;
        if (err?.status === 404) {
          setNotFound(true);
        } else {
          setLoadError(err?.message || 'Unable to load analysis report.');
        }
      } finally {
        if (active) setLoading(false);
      }
    })();

    return () => {
      active = false;
    };
  }, [id]);

  if (loading) {
    return (
      <div className="min-h-[55vh] flex flex-col items-center justify-center gap-3">
        <Loader2 className="h-8 w-8 animate-spin text-[#4F46E5]" />
        <p className="text-sm font-medium text-[#475569]">Loading analysis report...</p>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="card p-12 text-center max-w-lg mx-auto my-10">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-[#FEF2F2] text-[#EF4444]">
          <AlertTriangle className="h-7 w-7" />
        </div>
        <h2 className="mt-4 text-xl font-bold text-[#0F172A]">Unable to Load Report</h2>
        <p className="mt-2 text-sm text-[#475569]">{loadError}</p>
        <div className="mt-6 flex justify-center gap-3">
          <Link to="/history" className="btn-secondary">View History</Link>
          <Link to="/analyze" className="btn-primary">Analyze New Job</Link>
        </div>
      </div>
    );
  }

  if (notFound || !scan) {
    return (
      <div className="card p-12 text-center max-w-lg mx-auto my-10">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-[#F1F5F9] text-[#64748B]">
          <Info className="h-7 w-7" />
        </div>
        <h2 className="mt-4 text-xl font-bold text-[#0F172A]">Analysis Report Not Found</h2>
        <p className="mt-2 text-sm text-[#475569]">
          We couldn’t find a scan matching ID <code className="font-mono text-xs bg-[#F1F5F9] px-1.5 py-0.5 rounded">{id}</code>, or you do not have access to it.
        </p>
        <div className="mt-6 flex justify-center gap-3">
          <Link to="/history" className="btn-secondary">View History</Link>
          <Link to="/analyze" className="btn-primary">Analyze New Job</Link>
        </div>
      </div>
    );
  }

  const meta = getRiskMeta(scan.riskScore);
  const isHybrid = scan.analysisEngine === 'hybrid';
  const hasMlScore =
    typeof scan.mlProbability === 'number' && Number.isFinite(scan.mlProbability);
  const mlScoreValue = hasMlScore ? Math.round(scan.mlProbability * 100) : null;
  const engineLabel = isHybrid
    ? scan.modelVersion
      ? `Hybrid ML + Rules (${scan.modelVersion})`
      : 'Hybrid ML + Rules Engine'
    : scan.modelVersion
    ? `ML Model ${scan.modelVersion}`
    : 'Rules-Only Engine (No ML Model)';

  const segments = highlightKeywords(
    scan.jobDescription,
    (scan.flaggedKeywords || []).map((k) => k.phrase)
  );

  const showReportToast = (message) => {
    setReportToastMessage(message);
    setTimeout(() => setReportToastMessage(''), 4500);
  };

  const handleReportSubmit = async (e) => {
    e.preventDefault();
    if (reportSubmitting || scan.reported) return;

    setReportSubmitting(true);
    setReportError('');

    try {
      await submitReport({
        analysis_id: scan.id,
        reason: reportReason,
        details: reportDetails.trim(),
      });
      setScan((prev) => (prev ? { ...prev, reported: true } : prev));
      setReportOpen(false);
      setReportDetails('');
      showReportToast(
        'Thank you! This job listing has been queued for Trust & Safety admin review.'
      );
    } catch (err) {
      if (err?.status === 409) {
        markAnalysisReported(scan.id);
        setScan((prev) => (prev ? { ...prev, reported: true } : prev));
        setReportOpen(false);
        setReportDetails('');
        showReportToast(
          'You have already reported this analysis. It is already in the Trust & Safety review queue.'
        );
      } else {
        setReportError(
          err?.message || 'Unable to submit report right now. Please try again.'
        );
      }
    } finally {
      setReportSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Action Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 no-print">
        <div className="flex items-center gap-3">
          <Link
            to="/history"
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#E2E8F0] bg-white text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A] transition-colors"
            aria-label="Back to history"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div>
            <h1 className="text-xl sm:text-2xl font-extrabold tracking-tight text-[#0F172A]">
              Analysis Report
            </h1>
            <p className="text-xs text-[#64748B]">
              ID: <span className="font-mono font-semibold text-[#475569]">{scan.id}</span> · Scanned {formatDateTime(scan.analyzedAt)}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => window.print()}
            className="btn-secondary !py-2"
          >
            <Printer className="h-4 w-4" />
            <span>Download / Print Report</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setReportError('');
              setReportOpen(true);
            }}
            disabled={scan.reported}
            className={
              scan.reported
                ? 'inline-flex items-center gap-2 rounded-lg border border-[#A7F3D0] bg-[#ECFDF5] px-4 py-2 text-sm font-semibold text-[#047857]'
                : 'btn-danger !py-2'
            }
          >
            {scan.reported ? (
              <>
                <CheckCircle2 className="h-4 w-4" />
                <span>Reported to Admin</span>
              </>
            ) : (
              <>
                <Flag className="h-4 w-4" />
                <span>Report Suspicious Job</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Confirmation Banner */}
      {reportToastMessage && (
        <div className="flex items-center gap-2.5 rounded-xl border border-[#A7F3D0] bg-[#ECFDF5] px-4 py-3 text-sm font-medium text-[#047857] no-print">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{reportToastMessage}</span>
        </div>
      )}

      {/* Hero Verdict Card */}
      <div className="card p-6 sm:p-8">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
          <div className="lg:col-span-4 flex flex-col items-center justify-center lg:border-r lg:border-[#E2E8F0] lg:pr-8">
            <RiskGauge score={scan.riskScore} size={196} />
            <div className="mt-3">
              <RiskBadge score={scan.riskScore} size="lg" />
            </div>
            <div className="mt-2 text-center space-y-1">
              <p className="text-xs font-medium text-[#64748B]">
                {isHybrid ? (
                  <>
                    Engine: <span className="font-bold text-[#0F172A]">Hybrid ML + Rules</span>
                  </>
                ) : scan.confidence != null ? (
                  <>
                    Model confidence: <span className="font-bold text-[#0F172A]">{scan.confidence}%</span>
                  </>
                ) : (
                  <>
                    Engine: <span className="font-bold text-[#0F172A]">Rules-only heuristics</span>
                  </>
                )}
              </p>
              {mlScoreValue !== null && (
                <p className="text-[11px] text-[#64748B] leading-snug max-w-[240px] mx-auto">
                  ML model score:{' '}
                  <span className="font-bold text-[#0F172A] tabular-nums">
                    {mlScoreValue}/100
                  </span>{' '}
                  (statistical text score, not verified fraud probability)
                </p>
              )}
            </div>
          </div>

          <div className="lg:col-span-8 space-y-4">
            <div>
              <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-[#475569] uppercase tracking-wider">
                <span className="rounded bg-[#EEF2FF] px-2 py-0.5 text-[#4F46E5]">
                  {scan.sourceType === 'url' ? 'URL Metadata Inspection' : 'Text & Metadata Scan'}
                </span>
                <span>•</span>
                <span>{engineLabel}</span>
              </div>
              <h2 className="mt-2 text-2xl sm:text-3xl font-extrabold text-[#0F172A]">
                {scan.jobTitle}
              </h2>
              <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-sm text-[#475569]">
                <span className="inline-flex items-center gap-1.5">
                  <Building2 className="h-4 w-4 text-[#64748B]" />
                  {scan.companyName}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Mail className="h-4 w-4 text-[#64748B]" />
                  {scan.contactEmail}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Globe className="h-4 w-4 text-[#64748B]" />
                  <span className="truncate max-w-[240px]">{scan.website}</span>
                </span>
              </div>
            </div>

            <div
              className={`rounded-xl border p-4 ${meta.bgClass} ${meta.borderClass}`}
            >
              <p className={`text-sm font-bold ${meta.textClass}`}>
                Executive Summary
              </p>
              <p className="mt-1 text-sm text-[#0F172A] leading-relaxed">
                {scan.summary}
              </p>
            </div>

            {/* Risk Factor Breakdown Chart */}
            <div className="pt-1">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#64748B] mb-2">
                {isHybrid
                  ? 'Risk Factor Breakdown (Higher = More Risky)'
                  : 'Rule Factor Breakdown (Higher = More Risky)'}
              </p>
              <div className="h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={scan.featureBreakdown}
                    layout="vertical"
                    margin={{ top: 0, right: 20, left: 20, bottom: 0 }}
                  >
                    <XAxis type="number" domain={[0, 100]} hide />
                    <YAxis
                      type="category"
                      dataKey="factor"
                      width={156}
                      tick={{ fontSize: 12, fill: '#475569' }}
                      axisLine={false}
                      tickLine={false}
                    />
                    <Tooltip
                      formatter={(val) => [`${val} / 100 risk`, 'Score']}
                      contentStyle={{
                        borderRadius: '10px',
                        border: '1px solid #E2E8F0',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="score" radius={[0, 6, 6, 0]} barSize={16}>
                      {scan.featureBreakdown.map((entry) => (
                        <Cell
                          key={entry.factor}
                          fill={
                            entry.score >= 70
                              ? '#EF4444'
                              : entry.score >= 40
                              ? '#F59E0B'
                              : '#10B981'
                          }
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Explanation & Red Flags + Verification Checklist */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Explanation & Red Flags */}
        <div className="xl:col-span-7 card p-6 space-y-5">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#FEF2F2] text-[#EF4444]">
                <ShieldAlert className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-[#0F172A]">
                  Explanation &amp; Red Flags
                </h3>
                <p className="text-xs text-[#64748B]">
                  Highlighted scam keywords, salary anomaly warnings, and domain cues.
                </p>
              </div>
            </div>
            <span className="rounded-full bg-[#F1F5F9] px-2.5 py-1 text-xs font-bold text-[#475569]">
              {(scan.flaggedKeywords || []).length} keyword flags
            </span>
          </div>

          {/* Highlighted Job Posting Preview */}
          <div>
            <p className="label-text">Analyzed Text with Flagged Terms</p>
            {scan.jobDescription ? (
              <div className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-sm leading-relaxed text-[#334155]">
                {segments.map((seg, i) =>
                  seg.flagged ? (
                    <mark
                      key={i}
                      className="rounded bg-[#FEF2F2] px-1.5 py-0.5 font-semibold text-[#DC2626] ring-1 ring-[#FECACA]"
                      title="Flagged suspicious keyword"
                    >
                      {seg.text}
                    </mark>
                  ) : (
                    <React.Fragment key={i}>{seg.text}</React.Fragment>
                  )
                )}
              </div>
            ) : (
              <div className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-xs text-[#64748B]">
                No webpage content or job description text was submitted. Analysis reflects URL metadata only.
              </div>
            )}
          </div>

          {/* Flagged Keyword Tags */}
          {scan.flaggedKeywords && scan.flaggedKeywords.length > 0 && (
            <div>
              <p className="label-text">Detected Suspicious Phrases</p>
              <div className="flex flex-wrap gap-2">
                {scan.flaggedKeywords.map((kw, idx) => (
                  <div
                    key={`${kw.phrase}-${idx}`}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold ${
                      kw.severity === 'high'
                        ? 'bg-[#FEF2F2] border-[#FECACA] text-[#DC2626]'
                        : kw.severity === 'medium'
                        ? 'bg-[#FFFBEB] border-[#FDE68A] text-[#B45309]'
                        : 'bg-[#F1F5F9] border-[#E2E8F0] text-[#475569]'
                    }`}
                  >
                    <AlertTriangle className="h-3 w-3" />
                    <span>“{kw.phrase}”</span>
                    <span className="opacity-70 font-normal">· {kw.category}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Detailed Warnings */}
          <div className="space-y-2.5 pt-2 border-t border-[#F1F5F9]">
            <p className="label-text">Key Findings &amp; Anomaly Warnings</p>
            {(scan.warnings || []).length === 0 ? (
              <div className="rounded-xl border border-[#A7F3D0] bg-[#ECFDF5] p-4 flex items-center gap-3 text-sm text-[#047857]">
                <CheckCircle2 className="h-5 w-5 shrink-0" />
                <span>No suspicious warnings or salary anomalies were triggered for this listing.</span>
              </div>
            ) : (
              scan.warnings.map((w, idx) => (
                <div
                  key={idx}
                  className={`rounded-xl border p-3.5 flex items-start gap-3 ${
                    w.severity === 'high'
                      ? 'bg-[#FEF2F2]/70 border-[#FECACA]'
                      : w.severity === 'medium'
                      ? 'bg-[#FFFBEB]/70 border-[#FDE68A]'
                      : 'bg-[#F8FAFC] border-[#E2E8F0]'
                  }`}
                >
                  {w.severity === 'high' ? (
                    <XCircle className="h-5 w-5 text-[#EF4444] shrink-0 mt-0.5" />
                  ) : w.severity === 'medium' ? (
                    <AlertTriangle className="h-5 w-5 text-[#F59E0B] shrink-0 mt-0.5" />
                  ) : (
                    <Info className="h-5 w-5 text-[#4F46E5] shrink-0 mt-0.5" />
                  )}
                  <div>
                    <p className="text-sm font-bold text-[#0F172A]">{w.title}</p>
                    <p className="text-xs text-[#475569] mt-0.5 leading-relaxed">
                      {w.detail}
                    </p>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Right Column: Company & Link Verification + Extracted Entities */}
        <div className="xl:col-span-5 space-y-6">
          {/* Company & Link Verification Checklist */}
          <div className="card p-6 space-y-4">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#EEF2FF] text-[#4F46E5]">
                <ShieldCheck className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-[#0F172A]">
                  Company &amp; Link Verification
                </h3>
                <p className="text-xs text-[#64748B]">
                  Automated security &amp; domain trust checklist.
                </p>
              </div>
            </div>

            <div className="divide-y divide-[#F1F5F9]">
              {(scan.verification || []).map((check) => {
                const isPass = check.status === 'pass';
                const isWarn = check.status === 'warn';
                return (
                  <div key={check.label} className="py-3 flex items-start gap-3">
                    {isPass ? (
                      <CheckCircle2 className="h-5 w-5 text-[#10B981] shrink-0 mt-0.5" />
                    ) : isWarn ? (
                      <AlertTriangle className="h-5 w-5 text-[#F59E0B] shrink-0 mt-0.5" />
                    ) : (
                      <XCircle className="h-5 w-5 text-[#EF4444] shrink-0 mt-0.5" />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-sm font-semibold text-[#0F172A]">
                          {check.label}
                        </p>
                        <span
                          className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${
                            isPass
                              ? 'bg-[#ECFDF5] text-[#047857]'
                              : isWarn
                              ? 'bg-[#FFFBEB] text-[#B45309]'
                              : 'bg-[#FEF2F2] text-[#DC2626]'
                          }`}
                        >
                          {isPass ? 'Passed' : isWarn ? 'Warning' : 'Failed'}
                        </span>
                      </div>
                      <p className="text-xs text-[#475569] mt-0.5 leading-relaxed">
                        {check.detail}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Extracted Job Entities Panel */}
          <div className="card p-6 space-y-4">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#ECFDF5] text-[#10B981]">
                <Sparkles className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-[#0F172A]">
                  Extracted Job Entities
                </h3>
                <p className="text-xs text-[#64748B]">
                  Structured details parsed from submitted fields.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div className="rounded-lg bg-[#F8FAFC] border border-[#E2E8F0] p-3">
                <p className="font-semibold text-[#64748B] flex items-center gap-1">
                  <Briefcase className="h-3.5 w-3.5" /> Job Title
                </p>
                <p className="mt-1 font-bold text-[#0F172A] text-sm">
                  {scan.entities?.title || 'Not provided'}
                </p>
              </div>
              <div className="rounded-lg bg-[#F8FAFC] border border-[#E2E8F0] p-3">
                <p className="font-semibold text-[#64748B] flex items-center gap-1">
                  <Building2 className="h-3.5 w-3.5" /> Company
                </p>
                <p className="mt-1 font-bold text-[#0F172A] text-sm">
                  {scan.entities?.company || 'Not provided'}
                </p>
              </div>
              <div className="rounded-lg bg-[#F8FAFC] border border-[#E2E8F0] p-3">
                <p className="font-semibold text-[#64748B] flex items-center gap-1">
                  <DollarSign className="h-3.5 w-3.5" /> Salary
                </p>
                <p className="mt-1 font-bold text-[#0F172A] text-sm">
                  {scan.entities?.salary || 'Not disclosed'}
                </p>
              </div>
              <div className="rounded-lg bg-[#F8FAFC] border border-[#E2E8F0] p-3">
                <p className="font-semibold text-[#64748B]">Experience</p>
                <p className="mt-1 font-semibold text-[#0F172A]">
                  {scan.entities?.experience || 'Not specified'}
                </p>
              </div>
              <div className="rounded-lg bg-[#F8FAFC] border border-[#E2E8F0] p-3 sm:col-span-2">
                <p className="font-semibold text-[#64748B]">Employment Type</p>
                <p className="mt-1 font-semibold text-[#0F172A]">
                  {scan.entities?.employmentType || 'Not specified'}
                </p>
              </div>
            </div>

            <div>
              <p className="label-text">Skills &amp; Keywords</p>
              {(scan.entities?.skills || []).length > 0 ? (
                <div className="flex flex-wrap gap-1.5">
                  {scan.entities.skills.map((skill) => (
                    <span
                      key={skill}
                      className="rounded-full border border-[#C7D2FE] bg-[#EEF2FF] px-2.5 py-1 text-xs font-semibold text-[#4F46E5]"
                    >
                      {skill}
                    </span>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-[#64748B]">No skills extracted from submitted text.</p>
              )}
            </div>

            <div>
              <p className="label-text">Key Responsibilities</p>
              {(scan.entities?.responsibilities || []).length > 0 ? (
                <ul className="space-y-1.5 text-xs text-[#475569]">
                  {scan.entities.responsibilities.map((resp, idx) => (
                    <li key={idx} className="flex items-start gap-2">
                      <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-[#4F46E5] shrink-0" />
                      <span className="leading-relaxed">{resp}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-[#64748B]">No responsibilities extracted from submitted text.</p>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Report Suspicious Job Modal */}
      <Modal
        isOpen={reportOpen}
        onClose={() => {
          if (!reportSubmitting) {
            setReportOpen(false);
            setReportError('');
          }
        }}
        title="Report Suspicious Job"
        subtitle={`Submit "${scan.jobTitle}" (${scan.companyName}) to the Trust & Safety queue.`}
        footer={
          <>
            <button
              type="button"
              onClick={() => {
                setReportOpen(false);
                setReportError('');
              }}
              disabled={reportSubmitting}
              className="btn-secondary"
            >
              Cancel
            </button>
            <button
              type="submit"
              form="report-job-form"
              disabled={reportSubmitting}
              className="btn-danger"
            >
              {reportSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Submitting...</span>
                </>
              ) : (
                <>
                  <Flag className="h-4 w-4" />
                  <span>Submit Report</span>
                </>
              )}
            </button>
          </>
        }
      >
        <form id="report-job-form" onSubmit={handleReportSubmit} className="space-y-4">
          {reportError && (
            <div className="flex items-start gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-xs font-medium text-[#B91C1C]">
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{reportError}</span>
            </div>
          )}
          <div>
            <label htmlFor="report-reason" className="label-text">
              Primary Reason
            </label>
            <select
              id="report-reason"
              value={reportReason}
              onChange={(e) => setReportReason(e.target.value)}
              disabled={reportSubmitting}
              className="input-field"
            >
              <option>Upfront payment / registration fee requested</option>
              <option>Fake check / equipment purchase scam</option>
              <option>Brand / company impersonation</option>
              <option>Off-platform interview (Telegram / WhatsApp)</option>
              <option>Phishing URL or malicious redirect</option>
              <option>Identity theft / premature ID request</option>
            </select>
          </div>
          <div>
            <label htmlFor="report-details" className="label-text">
              Additional Details
            </label>
            <textarea
              id="report-details"
              rows={4}
              value={reportDetails}
              onChange={(e) => setReportDetails(e.target.value)}
              disabled={reportSubmitting}
              placeholder="Share any recruiter messages, payment instructions, or suspicious links you encountered..."
              className="input-field resize-none"
            />
          </div>
        </form>
      </Modal>
    </div>
  );
}
