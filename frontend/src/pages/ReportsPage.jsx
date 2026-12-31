import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  ExternalLink,
  Eye,
  Flag,
  Loader2,
  MessageSquareText,
  RefreshCw,
  ScanSearch,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import Modal from '../components/Modal';
import RiskBadge from '../components/RiskBadge';
import { useAuth } from '../context/AuthContext';
import { useData } from '../context/DataContext';
import { getReportById, REPORT_STATUSES } from '../services/reportService';
import { formatDate, formatDateTime } from '../utils/theme';

const REPORTS_PAGE_SIZE = 10;

const STATUS_META = {
  Pending: {
    label: 'Pending',
    className: 'bg-[#FFFBEB] text-[#B45309] border-[#FDE68A]',
    icon: Clock,
  },
  Reviewed: {
    label: 'Reviewed',
    className: 'bg-[#EEF2FF] text-[#4F46E5] border-[#C7D2FE]',
    icon: Eye,
  },
  'Confirmed Scam': {
    label: 'Confirmed Scam',
    className: 'bg-[#FEF2F2] text-[#DC2626] border-[#FECACA]',
    icon: ShieldAlert,
  },
  Dismissed: {
    label: 'Dismissed',
    className: 'bg-[#F1F5F9] text-[#475569] border-[#E2E8F0]',
    icon: XCircle,
  },
};

function isSafeHttpUrl(url) {
  if (!url || typeof url !== 'string') return false;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

function StatusBadge({ status }) {
  const meta = STATUS_META[status] || STATUS_META.Pending;
  const Icon = meta.icon;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-bold whitespace-nowrap ${meta.className}`}
    >
      <Icon className="h-3 w-3 shrink-0" />
      <span>{meta.label}</span>
    </span>
  );
}

export default function ReportsPage() {
  const { user, loading: authLoading, isAuthenticated } = useAuth();
  const { reports, reportsLoading, reportsError, refreshMyReports } = useData();
  const currentUserId = user?.id || null;

  const [statusFilter, setStatusFilter] = useState('all');
  const [page, setPage] = useState(1);
  const [pagination, setPagination] = useState({
    page: 1,
    limit: REPORTS_PAGE_SIZE,
    total: 0,
    totalPages: 0,
  });

  const [selectedReport, setSelectedReport] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');
  const detailSeqRef = useRef(0);

  // Reset local modal & pagination state immediately on logout or account switch.
  useEffect(() => {
    detailSeqRef.current += 1;
    setSelectedReport(null);
    setDetailError('');
    setDetailLoading(false);
    setPage(1);
    setPagination({
      page: 1,
      limit: REPORTS_PAGE_SIZE,
      total: 0,
      totalPages: 0,
    });
  }, [currentUserId]);

  const loadReports = useCallback(async () => {
    if (authLoading || !isAuthenticated) return;
    try {
      const result = await refreshMyReports({
        page,
        limit: REPORTS_PAGE_SIZE,
        status: statusFilter,
      });
      if (result?.pagination) {
        setPagination(result.pagination);
      }
    } catch {
      // Error surfaced via reportsError in DataContext.
    }
  }, [authLoading, isAuthenticated, page, statusFilter, refreshMyReports]);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const handleStatusFilter = (nextStatus) => {
    if (nextStatus === statusFilter) return;
    setStatusFilter(nextStatus);
    setPage(1);
  };

  const openReportDetails = async (summaryReport) => {
    if (!summaryReport?.id) return;
    const seq = ++detailSeqRef.current;
    setSelectedReport(summaryReport);
    setDetailError('');
    setDetailLoading(true);
    try {
      const fresh = await getReportById(summaryReport.id);
      if (seq === detailSeqRef.current && fresh) {
        setSelectedReport(fresh);
      }
    } catch (err) {
      if (seq === detailSeqRef.current) {
        setDetailError(
          err?.message || 'Unable to load the latest report details.'
        );
      }
    } finally {
      if (seq === detailSeqRef.current) {
        setDetailLoading(false);
      }
    }
  };

  const closeReportDetails = () => {
    detailSeqRef.current += 1;
    setSelectedReport(null);
    setDetailError('');
    setDetailLoading(false);
  };

  const totalPages = Math.max(1, pagination.totalPages || 1);
  const safePage = Math.min(page, totalPages);

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-[#0F172A]">
            My Reports
          </h1>
          <p className="mt-1 text-sm text-[#475569]">
            Track scam reports you have submitted, review their status, and read administrator investigation notes.
          </p>
        </div>

        <button
          type="button"
          onClick={loadReports}
          disabled={reportsLoading}
          className="btn-secondary self-start sm:self-auto"
        >
          {reportsLoading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <RefreshCw className="h-4 w-4" />
          )}
          <span>{reportsLoading ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      </div>

      {/* Status Filter Pills */}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => handleStatusFilter('all')}
          className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
            statusFilter === 'all'
              ? 'bg-[#4F46E5] text-white'
              : 'bg-white border border-[#E2E8F0] text-[#475569] hover:bg-[#F8FAFC]'
          }`}
        >
          All{statusFilter === 'all' ? ` (${pagination.total})` : ''}
        </button>
        {REPORT_STATUSES.map((status) => (
          <button
            key={status}
            type="button"
            onClick={() => handleStatusFilter(status)}
            className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
              statusFilter === status
                ? 'bg-[#4F46E5] text-white'
                : 'bg-white border border-[#E2E8F0] text-[#475569] hover:bg-[#F8FAFC]'
            }`}
          >
            {status}
            {statusFilter === status ? ` (${pagination.total})` : ''}
          </button>
        ))}
      </div>

      {/* Error State */}
      {reportsError && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#B91C1C]">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{reportsError}</span>
          </div>
          <button
            type="button"
            onClick={loadReports}
            className="rounded-lg border border-[#FECACA] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#B91C1C] hover:bg-[#FEF2F2]"
          >
            Retry
          </button>
        </div>
      )}

      {/* Report List */}
      <div className="space-y-4">
        {reportsLoading && reports.length === 0 ? (
          <div className="card p-12 flex flex-col items-center justify-center gap-2 text-sm text-[#475569]">
            <Loader2 className="h-6 w-6 animate-spin text-[#4F46E5]" />
            <span>Loading your submitted reports...</span>
          </div>
        ) : reports.length === 0 ? (
          <div className="card p-12 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#F1F5F9] text-[#94A3B8]">
              <Flag className="h-6 w-6" />
            </div>
            <p className="mt-3 text-base font-bold text-[#0F172A]">
              {statusFilter === 'all'
                ? 'No reports submitted yet'
                : `No ${statusFilter} reports found`}
            </p>
            <p className="mt-1 text-sm text-[#475569] max-w-md mx-auto">
              {statusFilter === 'all'
                ? 'When you analyze a suspicious job listing and report it from the results page, it will appear here so you can track its review status.'
                : 'Try selecting another status filter or viewing all submitted reports.'}
            </p>
            {statusFilter === 'all' ? (
              <Link to="/analyze" className="btn-primary mt-5 inline-flex">
                <ScanSearch className="h-4 w-4" />
                <span>Analyze a Job</span>
              </Link>
            ) : (
              <button
                type="button"
                onClick={() => handleStatusFilter('all')}
                className="btn-secondary mt-5"
              >
                Show All Reports
              </button>
            )}
          </div>
        ) : (
          reports.map((report) => (
            <div
              key={report.id}
              className="card p-5 sm:p-6 transition-colors hover:border-[#C7D2FE]"
            >
              <div className="flex flex-col md:flex-row md:items-start md:justify-between gap-4">
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={report.status} />
                    {report.riskScore != null && (
                      <RiskBadge score={report.riskScore} showScore size="xs" />
                    )}
                    <span className="text-xs text-[#64748B]">
                      Submitted {formatDate(report.submittedAt)}
                    </span>
                  </div>

                  <div>
                    <h2 className="text-base font-bold text-[#0F172A] truncate">
                      {report.jobTitle}
                    </h2>
                    <p className="text-xs text-[#64748B] mt-0.5">
                      {report.companyName} · ID{' '}
                      <span className="font-mono text-[#475569]">
                        {String(report.id).slice(-8)}
                      </span>
                    </p>
                  </div>

                  <p className="text-sm text-[#334155]">
                    <span className="font-semibold text-[#0F172A]">Reason:</span>{' '}
                    {report.reason}
                  </p>

                  {report.adminNotes && (
                    <div className="rounded-xl border border-[#C7D2FE] bg-[#EEF2FF]/50 px-3.5 py-2.5 text-xs text-[#334155] flex items-start gap-2">
                      <MessageSquareText className="h-4 w-4 shrink-0 text-[#4F46E5] mt-0.5" />
                      <div className="min-w-0">
                        <p className="font-bold text-[#4F46E5]">Analyst Note</p>
                        <p className="mt-0.5 whitespace-pre-wrap leading-relaxed">
                          {report.adminNotes}
                        </p>
                      </div>
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2 shrink-0 md:pt-1">
                  {report.scanId && (
                    <Link
                      to={`/results/${report.scanId}`}
                      className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-[#475569] hover:border-[#C7D2FE] hover:bg-[#EEF2FF] hover:text-[#4F46E5] transition-colors"
                    >
                      <span>View Analysis</span>
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  )}
                  <button
                    type="button"
                    onClick={() => openReportDetails(report)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-[#0F172A] hover:border-[#C7D2FE] hover:bg-[#EEF2FF] hover:text-[#4F46E5] transition-colors"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    <span>Details</span>
                  </button>
                </div>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Pagination */}
      {!reportsLoading && pagination.totalPages > 1 && (
        <div className="flex items-center justify-between text-xs text-[#475569] pt-1">
          <span>
            Page <span className="font-semibold text-[#0F172A]">{safePage}</span> of{' '}
            <span className="font-semibold text-[#0F172A]">{totalPages}</span> ·{' '}
            {pagination.total} total reports
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={safePage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 font-semibold text-[#0F172A] hover:bg-[#F1F5F9] disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={safePage >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 font-semibold text-[#0F172A] hover:bg-[#F1F5F9] disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Report Details Modal */}
      <Modal
        isOpen={Boolean(selectedReport)}
        onClose={closeReportDetails}
        title="Report Details"
        subtitle={
          selectedReport
            ? `${selectedReport.jobTitle} · ${selectedReport.companyName}`
            : ''
        }
        footer={
          <div className="flex items-center justify-end gap-2.5 w-full">
            {selectedReport?.scanId && (
              <Link
                to={`/results/${selectedReport.scanId}`}
                className="btn-secondary"
              >
                <span>Open Analysis</span>
                <ArrowRight className="h-4 w-4" />
              </Link>
            )}
            <button
              type="button"
              onClick={closeReportDetails}
              className="btn-primary"
            >
              Close
            </button>
          </div>
        }
      >
        {selectedReport && (
          <div className="space-y-4">
            {detailLoading && (
              <div className="flex items-center gap-2 text-xs text-[#64748B]">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-[#4F46E5]" />
                <span>Refreshing latest status from server...</span>
              </div>
            )}

            {detailError && (
              <div className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs font-medium text-[#B91C1C]">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{detailError}</span>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={selectedReport.status} />
              {selectedReport.riskScore != null ? (
                <RiskBadge score={selectedReport.riskScore} showScore size="xs" />
              ) : (
                <span className="rounded-full border border-[#E2E8F0] bg-[#F1F5F9] px-2 py-0.5 text-[11px] font-semibold text-[#64748B]">
                  No linked risk score
                </span>
              )}
            </div>

            <div className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-xs space-y-2">
              <p className="text-[#475569]">
                <span className="font-semibold text-[#0F172A]">Report ID:</span>{' '}
                <span className="font-mono">{selectedReport.id}</span>
              </p>
              <p className="text-[#475569]">
                <span className="font-semibold text-[#0F172A]">Submitted:</span>{' '}
                {formatDateTime(selectedReport.submittedAt)}
              </p>
              {selectedReport.updatedAt && (
                <p className="text-[#475569]">
                  <span className="font-semibold text-[#0F172A]">Last Updated:</span>{' '}
                  {formatDateTime(selectedReport.updatedAt)}
                </p>
              )}
              <p className="text-[#475569]">
                <span className="font-semibold text-[#0F172A]">Primary Reason:</span>{' '}
                {selectedReport.reason}
              </p>
              {selectedReport.details && (
                <div className="pt-1">
                  <p className="font-semibold text-[#0F172A] mb-1">
                    Your Additional Details
                  </p>
                  <p className="whitespace-pre-wrap text-[#475569] leading-relaxed">
                    {selectedReport.details}
                  </p>
                </div>
              )}
              {isSafeHttpUrl(selectedReport.jobUrl) && (
                <div className="pt-1">
                  <p className="font-semibold text-[#0F172A] mb-1">Job URL</p>
                  <a
                    href={selectedReport.jobUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 font-semibold text-[#4F46E5] hover:underline break-all"
                  >
                    {selectedReport.jobUrl}
                    <ExternalLink className="h-3 w-3 shrink-0" />
                  </a>
                </div>
              )}
              {selectedReport.jobDescription && (
                <div className="pt-1">
                  <p className="font-semibold text-[#0F172A] mb-1">
                    Reported Job Snapshot
                  </p>
                  <div className="max-h-40 overflow-y-auto rounded-lg border border-[#E2E8F0] bg-white p-2.5 text-[#475569] whitespace-pre-wrap leading-relaxed">
                    {selectedReport.jobDescription}
                  </div>
                </div>
              )}
            </div>

            {selectedReport.adminNotes ? (
              <div className="rounded-xl border border-[#C7D2FE] bg-[#EEF2FF]/60 p-4 text-xs space-y-1">
                <p className="font-bold text-[#4F46E5] flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Administrator Investigation Notes
                </p>
                <p className="whitespace-pre-wrap text-[#334155] leading-relaxed">
                  {selectedReport.adminNotes}
                </p>
              </div>
            ) : (
              <p className="text-xs text-[#64748B]">
                No administrator investigation notes have been added yet.
              </p>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}
