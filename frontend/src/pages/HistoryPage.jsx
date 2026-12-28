import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Filter,
  RotateCcw,
  ScanSearch,
  Search,
} from 'lucide-react';
import RiskBadge from '../components/RiskBadge';
import { useData } from '../context/DataContext';
import { formatDate, getRiskMeta } from '../utils/theme';

const PAGE_SIZE = 6;

export default function HistoryPage() {
  const { analyses } = useData();
  const [searchQuery, setSearchQuery] = useState('');
  const [riskFilter, setRiskFilter] = useState('all');
  const [dateFilter, setDateFilter] = useState('all');
  const [page, setPage] = useState(1);

  const filtered = useMemo(() => {
    const now = new Date('2026-12-28T15:30:00+05:30').getTime();
    return analyses.filter((item) => {
      const q = searchQuery.trim().toLowerCase();
      const matchesSearch =
        !q ||
        item.jobTitle.toLowerCase().includes(q) ||
        item.companyName.toLowerCase().includes(q) ||
        item.contactEmail.toLowerCase().includes(q) ||
        item.id.toLowerCase().includes(q);

      const matchesRisk =
        riskFilter === 'all' ||
        (riskFilter === 'genuine' && item.riskScore < 40) ||
        (riskFilter === 'suspicious' && item.riskScore >= 40 && item.riskScore < 70) ||
        (riskFilter === 'high' && item.riskScore >= 70);

      let matchesDate = true;
      if (dateFilter !== 'all') {
        const days = Number(dateFilter);
        const itemTime = new Date(item.analyzedAt).getTime();
        matchesDate = now - itemTime <= days * 24 * 60 * 60 * 1000;
      }

      return matchesSearch && matchesRisk && matchesDate;
    });
  }, [analyses, searchQuery, riskFilter, dateFilter]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const paginated = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const resetFilters = () => {
    setSearchQuery('');
    setRiskFilter('all');
    setDateFilter('all');
    setPage(1);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-[#0F172A]">
            Analysis History &amp; Search
          </h1>
          <p className="mt-1 text-sm text-[#475569]">
            Search, filter, and revisit all past job scam inspections stored in your workspace.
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
            Showing <strong className="text-[#0F172A]">{filtered.length}</strong> of {analyses.length} records
          </span>
          <span>
            Page <strong className="text-[#0F172A]">{safePage}</strong> of {totalPages}
          </span>
        </div>
      </div>

      {/* Table */}
      <div className="card overflow-hidden">
        {paginated.length === 0 ? (
          <div className="p-12 text-center">
            <p className="text-base font-bold text-[#0F172A]">No matching analyses found</p>
            <p className="mt-1 text-sm text-[#475569]">
              Try adjusting your search query or clearing filters.
            </p>
            <button type="button" onClick={resetFilters} className="btn-secondary mt-4">
              Reset Filters
            </button>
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
                  <th className="py-3 px-6 text-right">Report</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F1F5F9] text-sm">
                {paginated.map((scan) => {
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
                        {scan.id}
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
                        <Link
                          to={`/results/${scan.id}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#0F172A] hover:border-[#C7D2FE] hover:bg-[#EEF2FF] hover:text-[#4F46E5] transition-colors"
                        >
                          Inspect
                          <ArrowRight className="h-3 w-3" />
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Controls */}
        {filtered.length > PAGE_SIZE && (
          <div className="flex items-center justify-between border-t border-[#E2E8F0] bg-[#F8FAFC] px-6 py-3">
            <p className="text-xs text-[#64748B]">
              Rows {(safePage - 1) * PAGE_SIZE + 1}–
              {Math.min(safePage * PAGE_SIZE, filtered.length)} of {filtered.length}
            </p>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={safePage === 1}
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
                disabled={safePage === totalPages}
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
