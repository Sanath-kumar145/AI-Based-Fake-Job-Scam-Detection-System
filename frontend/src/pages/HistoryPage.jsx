import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Filter,
  Loader2,
  RotateCcw,
  ScanSearch,
  Search,
  Trash2,
} from 'lucide-react';
import RiskBadge from '../components/RiskBadge';
import { useAuth } from '../context/AuthContext';
import { useData } from '../context/DataContext';
import { getAnalyses } from '../services/analysisService';
import { formatDate, getRiskMeta } from '../utils/theme';

const PAGE_SIZE = 6;

export default function HistoryPage() {
  const { user } = useAuth();
  const { deleteAnalysis } = useData();

  const [items, setItems] = useState([]);
  const [pagination, setPagination] = useState({
    page: 1,
    limit: PAGE_SIZE,
    total: 0,
    totalPages: 1,
  });
  const [totalAll, setTotalAll] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [deletingId, setDeletingId] = useState('');

  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [riskFilter, setRiskFilter] = useState('all');
  const [dateFilter, setDateFilter] = useState('all');
  const [page, setPage] = useState(1);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchQuery.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  const fetchHistory = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const result = await getAnalyses({
        page,
        limit: PAGE_SIZE,
        q: debouncedQuery,
        risk: riskFilter,
        days: dateFilter,
      });
      setItems(result.items);
      setPagination(result.pagination);
      setTotalAll(result.summary.total);
    } catch (err) {
      setError(err?.message || 'Unable to load analysis history.');
    } finally {
      setLoading(false);
    }
  }, [page, debouncedQuery, riskFilter, dateFilter, user?.id]);

  useEffect(() => {
    fetchHistory();
  }, [fetchHistory]);

  const resetFilters = () => {
    setSearchQuery('');
    setDebouncedQuery('');
    setRiskFilter('all');
    setDateFilter('all');
    setPage(1);
  };

  const handleDelete = async (analysisId) => {
    if (deletingId) return;
    setDeletingId(analysisId);
    setError('');
    try {
      await deleteAnalysis(analysisId);
      if (items.length === 1 && page > 1) {
        setPage((p) => p - 1);
      } else {
        await fetchHistory();
      }
    } catch (err) {
      setError(err?.message || 'Unable to delete analysis.');
    } finally {
      setDeletingId('');
    }
  };

  const totalPages = Math.max(1, pagination.totalPages);
  const safePage = Math.min(page, totalPages);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-[#0F172A]">
            Analysis History &amp; Search
          </h1>
          <p className="mt-1 text-sm text-[#475569]">
            Search, filter, revisit, or delete past job scam analyses saved to your account.
          </p>
        </div>
        <Link to="/analyze" className="btn-primary self-start sm:self-auto">
          <ScanSearch className="h-4 w-4" />
          <span>New Analysis</span>
        </Link>
      </div>

      {/* Filters Toolbar */}
      <div className="card p-4 sm:p-5">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <div className="md:col-span-5 relative">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setPage(1);
              }}
              placeholder="Search title, company, email, or scan ID..."
              className="input-field pl-10"
            />
          </div>

          <div className="md:col-span-3">
            <select
              aria-label="Filter by Risk Level"
              value={riskFilter}
              onChange={(e) => {
                setRiskFilter(e.target.value);
                setPage(1);
              }}
              className="input-field"
            >
              <option value="all">All Risk Levels</option>
              <option value="genuine">Potentially Genuine (0–39)</option>
              <option value="suspicious">Suspicious (40–69)</option>
              <option value="high">High Risk (70–100)</option>
            </select>
          </div>

          <div className="md:col-span-2">
            <select
              aria-label="Filter by Date Range"
              value={dateFilter}
              onChange={(e) => {
                setDateFilter(e.target.value);
                setPage(1);
              }}
              className="input-field"
            >
              <option value="all">All Time</option>
              <option value="7">Last 7 Days</option>
              <option value="14">Last 14 Days</option>
              <option value="30">Last 30 Days</option>
            </select>
          </div>

          <div className="md:col-span-2">
            <button
              type="button"
              onClick={resetFilters}
              className="btn-secondary w-full"
            >
              <RotateCcw className="h-4 w-4" />
              Reset
            </button>
          </div>
        </div>

        <div className="mt-3 flex items-center justify-between text-xs text-[#64748B] pt-3 border-t border-[#F1F5F9]">
          <span className="inline-flex items-center gap-1.5">
            <Filter className="h-3.5 w-3.5" />
            Showing <strong className="text-[#0F172A]">{pagination.total}</strong> of {totalAll} records
          </span>
          <span>
            Page <strong className="text-[#0F172A]">{safePage}</strong> of {totalPages}
          </span>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-sm text-[#DC2626]">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Table */}
      <div className="card overflow-hidden">
        {loading ? (
          <div className="p-12 flex flex-col items-center justify-center gap-3">
            <Loader2 className="h-6 w-6 animate-spin text-[#4F46E5]" />
            <p className="text-sm text-[#475569]">Loading analysis history...</p>
          </div>
        ) : items.length === 0 ? (
          <div className="p-12 text-center">
            <p className="text-base font-bold text-[#0F172A]">
              {totalAll === 0 ? 'No analyses saved yet' : 'No matching analyses found'}
            </p>
            <p className="mt-1 text-sm text-[#475569]">
              {totalAll === 0
                ? 'Submit your first job posting or URL to start building your scan history.'
                : 'Try adjusting your search query or clearing filters.'}
            </p>
            {totalAll === 0 ? (
              <Link to="/analyze" className="btn-primary mt-4 inline-flex">
                <ScanSearch className="h-4 w-4" />
                Analyze a Job
              </Link>
            ) : (
              <button type="button" onClick={resetFilters} className="btn-secondary mt-4">
                Reset Filters
              </button>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                  <th className="py-3 px-6">Job Posting</th>
                  <th className="py-3 px-4">ID</th>
                  <th className="py-3 px-4">Risk Score</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Flags</th>
                  <th className="py-3 px-4">Date</th>
                  <th className="py-3 px-6 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F1F5F9] text-sm">
                {items.map((scan) => {
                  const meta = getRiskMeta(scan.riskScore);
                  return (
                    <tr key={scan.id} className="hover:bg-[#F8FAFC] transition-colors">
                      <td className="py-3.5 px-6">
                        <Link
                          to={`/results/${scan.id}`}
                          className="font-semibold text-[#0F172A] hover:text-[#4F46E5] transition-colors block"
                        >
                          {scan.jobTitle}
                        </Link>
                        <span className="text-xs text-[#64748B]">
                          {scan.companyName}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 font-mono text-xs text-[#64748B] whitespace-nowrap">
                        {scan.id.slice(-8)}
                      </td>
                      <td className="py-3.5 px-4">
                        <span
                          className="font-bold tabular-nums"
                          style={{ color: meta.color }}
                        >
                          {scan.riskScore}/100
                        </span>
                      </td>
                      <td className="py-3.5 px-4">
                        <RiskBadge score={scan.riskScore} />
                      </td>
                      <td className="py-3.5 px-4 text-xs text-[#475569] tabular-nums">
                        {(scan.flaggedKeywords || []).length} keywords
                      </td>
                      <td className="py-3.5 px-4 text-xs text-[#64748B] whitespace-nowrap">
                        {formatDate(scan.analyzedAt)}
                      </td>
                      <td className="py-3.5 px-6 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            to={`/results/${scan.id}`}
                            className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#0F172A] hover:border-[#C7D2FE] hover:bg-[#EEF2FF] hover:text-[#4F46E5] transition-colors"
                          >
                            Inspect
                            <ArrowRight className="h-3 w-3" />
                          </Link>
                          <button
                            type="button"
                            disabled={deletingId === scan.id}
                            onClick={() => handleDelete(scan.id)}
                            aria-label={`Delete analysis ${scan.jobTitle}`}
                            className="inline-flex items-center justify-center rounded-lg border border-[#E2E8F0] bg-white p-1.5 text-[#94A3B8] hover:border-[#FECACA] hover:bg-[#FEF2F2] hover:text-[#DC2626] transition-colors disabled:opacity-50"
                          >
                            {deletingId === scan.id ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <Trash2 className="h-3.5 w-3.5" />
                            )}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Controls */}
        {pagination.total > PAGE_SIZE && (
          <div className="flex items-center justify-between border-t border-[#E2E8F0] bg-[#F8FAFC] px-6 py-3">
            <p className="text-xs text-[#64748B]">
              Rows {(safePage - 1) * PAGE_SIZE + 1}–
              {Math.min(safePage * PAGE_SIZE, pagination.total)} of {pagination.total}
            </p>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={safePage === 1 || loading}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#475569] hover:bg-[#F8FAFC] disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              {Array.from({ length: totalPages }).map((_, i) => {
                const pageNum = i + 1;
                return (
                  <button
                    key={pageNum}
                    type="button"
                    disabled={loading}
                    onClick={() => setPage(pageNum)}
                    className={`h-8 w-8 rounded-lg text-xs font-bold transition-colors ${
                      safePage === pageNum
                        ? 'bg-[#4F46E5] text-white'
                        : 'border border-[#E2E8F0] bg-white text-[#475569] hover:bg-[#EEF2FF]'
                    }`}
                  >
                    {pageNum}
                  </button>
                );
              })}
              <button
                type="button"
                disabled={safePage === totalPages || loading}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#475569] hover:bg-[#F8FAFC] disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
