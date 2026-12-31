import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Cpu,
  ExternalLink,
  FileWarning,
  Flag,
  Loader2,
  MessageSquareText,
  Search,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  Users,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import StatCard from '../components/StatCard';
import RiskBadge from '../components/RiskBadge';
import Modal from '../components/Modal';
import { useAuth } from '../context/AuthContext';
import {
  getAdminModelEvaluation,
  getAdminOverview,
  getAdminUsers,
  updateAdminUserStatus,
} from '../services/adminService';
import {
  getAdminReports,
  REPORT_STATUSES,
  updateAdminReport,
} from '../services/reportService';
import { formatDate, formatDateTime } from '../utils/theme';

const TABS = [
  { id: 'overview', label: 'Overview & Analytics', icon: BarChart3 },
  { id: 'reports', label: 'Reported Jobs Queue', icon: Flag },
  { id: 'users', label: 'Users Management', icon: Users },
  { id: 'evaluation', label: 'Model Evaluation', icon: Cpu },
];

const REPORT_STATUS_STYLE = {
  Pending: 'bg-[#FFFBEB] text-[#B45309] border-[#FDE68A]',
  Reviewed: 'bg-[#EEF2FF] text-[#4F46E5] border-[#C7D2FE]',
  'Confirmed Scam': 'bg-[#FEF2F2] text-[#DC2626] border-[#FECACA]',
  Dismissed: 'bg-[#F1F5F9] text-[#475569] border-[#E2E8F0]',
};

const ADMIN_REPORT_PAGE_SIZE = 10;
const ADMIN_USER_PAGE_SIZE = 20;
const OVERVIEW_DAYS = 14;

function isSafeHttpUrl(url) {
  if (!url || typeof url !== 'string') return false;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

function formatPct(value, digits = 1) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'N/A';
  return `${(value * 100).toFixed(digits)}%`;
}

function formatShortDay(isoDay) {
  if (!isoDay) return '';
  const dt = new Date(`${isoDay}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return isoDay;
  return dt.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  });
}

function formatChangeSubtext(changePct, days) {
  if (changePct === null || changePct === undefined) {
    return `New activity vs prior ${days} days`;
  }
  if (changePct === 0) {
    return `No change vs last ${days} days`;
  }
  return `${changePct > 0 ? '+' : ''}${changePct}% vs last ${days} days`;
}

export default function AdminDashboardPage() {
  const { user } = useAuth();
  const currentUserId = user?.id || null;

  const [activeTab, setActiveTab] = useState('overview');

  // Live backend-backed Overview & Analytics state
  const [overview, setOverview] = useState(null);
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [overviewError, setOverviewError] = useState('');

  // Live backend-backed Users Management state
  const [adminUsers, setAdminUsers] = useState([]);
  const [usersPagination, setUsersPagination] = useState({
    page: 1,
    limit: ADMIN_USER_PAGE_SIZE,
    total: 0,
    totalPages: 0,
  });
  const [userSearch, setUserSearch] = useState('');
  const [debouncedUserSearch, setDebouncedUserSearch] = useState('');
  const [userPage, setUserPage] = useState(1);
  const [usersLoading, setUsersLoading] = useState(false);
  const [usersError, setUsersError] = useState('');
  const [usersActionMessage, setUsersActionMessage] = useState('');
  const [updatingUserId, setUpdatingUserId] = useState(null);

  // Live backend-backed Model Evaluation state
  const [modelEval, setModelEval] = useState(null);
  const [modelEvalLoading, setModelEvalLoading] = useState(false);
  const [modelEvalError, setModelEvalError] = useState('');

  // Live backend-backed admin report state
  const [adminReports, setAdminReports] = useState([]);
  const [reportsPagination, setReportsPagination] = useState({
    page: 1,
    limit: ADMIN_REPORT_PAGE_SIZE,
    total: 0,
    totalPages: 0,
  });
  const [pendingReportsCount, setPendingReportsCount] = useState(0);
  const [totalReportsCount, setTotalReportsCount] = useState(0);
  const [reportsLoading, setReportsLoading] = useState(false);
  const [reportsError, setReportsError] = useState('');
  const [reportsActionMessage, setReportsActionMessage] = useState('');
  const [reportStatusFilter, setReportStatusFilter] = useState('all');
  const [reportSearch, setReportSearch] = useState('');
  const [debouncedReportSearch, setDebouncedReportSearch] = useState('');
  const [reportPage, setReportPage] = useState(1);
  const [updatingReportId, setUpdatingReportId] = useState(null);

  const [notesModalReport, setNotesModalReport] = useState(null);
  const [notesDraft, setNotesDraft] = useState('');
  const [notesSaving, setNotesSaving] = useState(false);
  const [notesError, setNotesError] = useState('');

  const overviewSeqRef = useRef(0);
  const usersSeqRef = useRef(0);
  const evalSeqRef = useRef(0);
  const reportsSeqRef = useRef(0);
  const countsSeqRef = useRef(0);

  // Debounce admin report search input
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedReportSearch(reportSearch.trim());
      setReportPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [reportSearch]);

  // Debounce admin user search input
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedUserSearch(userSearch.trim());
      setUserPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [userSearch]);

  // Clear admin state immediately on account change
  useEffect(() => {
    overviewSeqRef.current += 1;
    usersSeqRef.current += 1;
    evalSeqRef.current += 1;
    reportsSeqRef.current += 1;
    countsSeqRef.current += 1;
    setOverview(null);
    setOverviewError('');
    setAdminUsers([]);
    setUsersPagination({
      page: 1,
      limit: ADMIN_USER_PAGE_SIZE,
      total: 0,
      totalPages: 0,
    });
    setUsersError('');
    setUsersActionMessage('');
    setModelEval(null);
    setModelEvalError('');
    setAdminReports([]);
    setReportsPagination({
      page: 1,
      limit: ADMIN_REPORT_PAGE_SIZE,
      total: 0,
      totalPages: 0,
    });
    setPendingReportsCount(0);
    setTotalReportsCount(0);
    setReportsError('');
    setReportsActionMessage('');
    setNotesModalReport(null);
    setNotesError('');
  }, [currentUserId]);

  const loadOverview = useCallback(async () => {
    const seq = ++overviewSeqRef.current;
    setOverviewLoading(true);
    setOverviewError('');
    try {
      const data = await getAdminOverview(OVERVIEW_DAYS);
      if (seq === overviewSeqRef.current) {
        setOverview(data);
        setPendingReportsCount(data.reports.pending);
        setTotalReportsCount(data.reports.total);
      }
    } catch (err) {
      if (seq === overviewSeqRef.current) {
        setOverviewError(
          err?.message || 'Unable to load administrative analytics.'
        );
      }
    } finally {
      if (seq === overviewSeqRef.current) {
        setOverviewLoading(false);
      }
    }
  }, []);

  const loadAdminUsers = useCallback(async () => {
    const seq = ++usersSeqRef.current;
    setUsersLoading(true);
    setUsersError('');
    try {
      const result = await getAdminUsers({
        page: userPage,
        limit: ADMIN_USER_PAGE_SIZE,
        q: debouncedUserSearch,
      });
      if (seq === usersSeqRef.current) {
        setAdminUsers(result.items);
        setUsersPagination(result.pagination);
      }
    } catch (err) {
      if (seq === usersSeqRef.current) {
        setUsersError(err?.message || 'Unable to load user accounts.');
      }
    } finally {
      if (seq === usersSeqRef.current) {
        setUsersLoading(false);
      }
    }
  }, [userPage, debouncedUserSearch]);

  const loadModelEvaluation = useCallback(async () => {
    const seq = ++evalSeqRef.current;
    setModelEvalLoading(true);
    setModelEvalError('');
    try {
      const data = await getAdminModelEvaluation();
      if (seq === evalSeqRef.current) {
        setModelEval(data);
      }
    } catch (err) {
      if (seq === evalSeqRef.current) {
        setModelEvalError(
          err?.message || 'Unable to load model evaluation metadata.'
        );
      }
    } finally {
      if (seq === evalSeqRef.current) {
        setModelEvalLoading(false);
      }
    }
  }, []);

  const loadReportCounts = useCallback(async () => {
    const seq = ++countsSeqRef.current;
    try {
      const [pendingRes, totalRes] = await Promise.all([
        getAdminReports({ page: 1, limit: 1, status: 'Pending' }),
        getAdminReports({ page: 1, limit: 1, status: 'all' }),
      ]);
      if (seq === countsSeqRef.current) {
        setPendingReportsCount(pendingRes.pagination.total);
        setTotalReportsCount(totalRes.pagination.total);
      }
    } catch {
      // Errors are surfaced via the primary queue fetch banner.
    }
  }, []);

  const loadAdminReports = useCallback(async () => {
    const seq = ++reportsSeqRef.current;
    setReportsLoading(true);
    setReportsError('');
    try {
      const result = await getAdminReports({
        page: reportPage,
        limit: ADMIN_REPORT_PAGE_SIZE,
        status: reportStatusFilter,
        q: debouncedReportSearch,
      });
      if (seq === reportsSeqRef.current) {
        setAdminReports(result.items);
        setReportsPagination(result.pagination);
        if (reportStatusFilter === 'all' && !debouncedReportSearch) {
          setTotalReportsCount(result.pagination.total);
        }
      }
    } catch (err) {
      if (seq === reportsSeqRef.current) {
        setReportsError(err?.message || 'Unable to load reported jobs queue.');
      }
    } finally {
      if (seq === reportsSeqRef.current) {
        setReportsLoading(false);
      }
    }
  }, [reportPage, reportStatusFilter, debouncedReportSearch]);

  useEffect(() => {
    loadOverview();
  }, [currentUserId, loadOverview]);

  useEffect(() => {
    if (activeTab === 'users') {
      loadAdminUsers();
    }
  }, [activeTab, currentUserId, loadAdminUsers]);

  useEffect(() => {
    if (activeTab === 'evaluation' && !modelEval && !modelEvalLoading && !modelEvalError) {
      loadModelEvaluation();
    }
  }, [activeTab, modelEval, modelEvalLoading, modelEvalError, loadModelEvaluation]);

  useEffect(() => {
    loadReportCounts();
  }, [currentUserId, loadReportCounts]);

  useEffect(() => {
    loadAdminReports();
  }, [currentUserId, loadAdminReports]);

  const showReportsBanner = (msg) => {
    setReportsActionMessage(msg);
    setTimeout(() => setReportsActionMessage(''), 4000);
  };

  const showUsersBanner = (msg) => {
    setUsersActionMessage(msg);
    setTimeout(() => setUsersActionMessage(''), 4000);
  };

  const riskCounts = useMemo(() => {
    const scans = overview?.scans;
    return {
      total: scans?.total ?? 0,
      genuine: scans?.genuine ?? 0,
      suspicious: scans?.suspicious ?? 0,
      highRisk: scans?.highRisk ?? 0,
    };
  }, [overview]);

  const pieData = [
    { name: 'Potentially Genuine', value: riskCounts.genuine, color: '#10B981' },
    { name: 'Suspicious', value: riskCounts.suspicious, color: '#F59E0B' },
    { name: 'High Risk Scam', value: riskCounts.highRisk, color: '#EF4444' },
  ];

  const trendChartData = useMemo(
    () =>
      (overview?.trend || []).map((row) => ({
        ...row,
        label: formatShortDay(row.date),
      })),
    [overview]
  );

  const topKeywordsData = overview?.topKeywords || [];

  const handleToggleUserStatus = async (targetUser) => {
    if (!targetUser || updatingUserId) return;
    if (targetUser.id === currentUserId && targetUser.isActive) {
      setUsersError('Administrators cannot deactivate their own account.');
      return;
    }
    const nextActive = !targetUser.isActive;
    setUpdatingUserId(targetUser.id);
    setUsersError('');
    try {
      await updateAdminUserStatus(targetUser.id, nextActive);
      await Promise.all([loadAdminUsers(), loadOverview()]);
      showUsersBanner(
        nextActive
          ? `${targetUser.fullName} has been reactivated.`
          : `${targetUser.fullName} has been suspended.`
      );
    } catch (err) {
      setUsersError(
        err?.message || 'Unable to update user status. Please try again.'
      );
    } finally {
      setUpdatingUserId(null);
    }
  };

  const handleStatusChange = async (report, nextStatus) => {
    if (!report || updatingReportId || report.status === nextStatus) return;
    setUpdatingReportId(report.id);
    setReportsError('');
    try {
      const updated = await updateAdminReport(report.id, { status: nextStatus });
      if (updated) {
        setAdminReports((prev) =>
          prev.map((item) => (item.id === updated.id ? updated : item))
        );
        setNotesModalReport((prev) =>
          prev && prev.id === updated.id ? updated : prev
        );
      }
      await loadReportCounts();
      if (reportStatusFilter !== 'all') {
        await loadAdminReports();
      }
      showReportsBanner(`Report status updated to "${nextStatus}".`);
    } catch (err) {
      setReportsError(
        err?.message || 'Unable to update report status. Please try again.'
      );
    } finally {
      setUpdatingReportId(null);
    }
  };

  const openNotesModal = (report) => {
    setNotesModalReport(report);
    setNotesDraft(report.adminNotes || '');
    setNotesError('');
  };

  const handleSaveNotes = async () => {
    if (!notesModalReport || notesSaving) return;
    setNotesSaving(true);
    setNotesError('');
    try {
      const updated = await updateAdminReport(notesModalReport.id, {
        admin_notes: notesDraft.trim(),
      });
      if (updated) {
        setAdminReports((prev) =>
          prev.map((item) => (item.id === updated.id ? updated : item))
        );
      }
      setNotesModalReport(null);
      showReportsBanner('Investigation notes saved.');
    } catch (err) {
      setNotesError(
        err?.message || 'Unable to save investigation notes. Please try again.'
      );
    } finally {
      setNotesSaving(false);
    }
  };

  const servingModel = modelEval?.serving_aligned_model || null;
  const servingMetrics = servingModel?.test_metrics || null;
  const cm = servingMetrics?.confusion_matrix || null;
  const hasCm = Boolean(
    cm &&
      typeof cm.tp === 'number' &&
      typeof cm.fn === 'number' &&
      typeof cm.fp === 'number' &&
      typeof cm.tn === 'number'
  );
  const cmTp = hasCm ? Number(cm.tp ?? 0) : 0;
  const cmFn = hasCm ? Number(cm.fn ?? 0) : 0;
  const cmFp = hasCm ? Number(cm.fp ?? 0) : 0;
  const cmTn = hasCm ? Number(cm.tn ?? 0) : 0;
  const totalCm = cmTp + cmFn + cmFp + cmTn;

  const actualFraudCount = cmTp + cmFn;
  const actualGenuineCount = cmTn + cmFp;
  const genuinePrecision = cmTn + cmFn > 0 ? cmTn / (cmTn + cmFn) : null;
  const genuineRecall = actualGenuineCount > 0 ? cmTn / actualGenuineCount : null;
  const genuineF1 =
    genuinePrecision !== null &&
    genuineRecall !== null &&
    genuinePrecision + genuineRecall > 0
      ? (2 * genuinePrecision * genuineRecall) / (genuinePrecision + genuineRecall)
      : null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-1.5 rounded-full border border-[#C7D2FE] bg-[#EEF2FF] px-3 py-1 text-[11px] font-bold uppercase tracking-wide text-[#4F46E5]">
            <ShieldCheck className="h-3.5 w-3.5" />
            <span>Administrator Console</span>
          </div>
          <h1 className="mt-2 text-2xl font-extrabold tracking-tight text-[#0F172A]">
            Threat Intelligence &amp; Operations
          </h1>
          <p className="mt-1 text-sm text-[#475569]">
            Monitor platform scam trends, triage reported postings, manage users, and inspect ML evaluation metrics.
          </p>
        </div>
      </div>

      {/* Tab Bar */}
      <div className="border-b border-[#E2E8F0] overflow-x-auto">
        <nav className="flex gap-1 min-w-max" aria-label="Admin tabs">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex items-center gap-2 border-b-2 px-4 py-3 text-sm font-semibold transition-all whitespace-nowrap ${
                  isActive
                    ? 'border-[#4F46E5] text-[#4F46E5]'
                    : 'border-transparent text-[#475569] hover:text-[#0F172A] hover:border-[#CBD5E1]'
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{tab.label}</span>
                {tab.id === 'reports' && pendingReportsCount > 0 && (
                  <span className="rounded-full bg-[#EF4444] px-2 py-0.5 text-[10px] font-bold text-white leading-none">
                    {pendingReportsCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* TAB 1: OVERVIEW & ANALYTICS */}
      {activeTab === 'overview' && (
        <div className="space-y-6">
          {overviewError && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#B91C1C]">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{overviewError}</span>
              </div>
              <button
                type="button"
                onClick={loadOverview}
                className="rounded-lg border border-[#FECACA] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#B91C1C] hover:bg-[#FEF2F2]"
              >
                Retry
              </button>
            </div>
          )}

          {overviewLoading && !overview ? (
            <div className="card py-14 flex flex-col items-center justify-center gap-2 text-sm text-[#475569]">
              <Loader2 className="h-6 w-6 animate-spin text-[#4F46E5]" />
              <span>Loading platform analytics...</span>
            </div>
          ) : (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
                <StatCard
                  label="Total Platform Scans"
                  value={riskCounts.total.toLocaleString()}
                  subtext={formatChangeSubtext(
                    overview?.scans?.changePct,
                    overview?.days ?? OVERVIEW_DAYS
                  )}
                  icon={Activity}
                  accent="indigo"
                  badge="Live"
                />
                <StatCard
                  label="High-Risk Scams Caught"
                  value={riskCounts.highRisk.toLocaleString()}
                  subtext={`${
                    riskCounts.total > 0
                      ? Math.round((riskCounts.highRisk / riskCounts.total) * 100)
                      : 0
                  }% of total volume`}
                  icon={ShieldAlert}
                  accent="red"
                />
                <StatCard
                  label="Pending Report Queue"
                  value={pendingReportsCount}
                  subtext={`${totalReportsCount} total community reports`}
                  icon={FileWarning}
                  accent="amber"
                />
                <StatCard
                  label="Registered Users"
                  value={(overview?.users?.total ?? 0).toLocaleString()}
                  subtext={`${(overview?.users?.active ?? 0).toLocaleString()} active accounts`}
                  icon={Users}
                  accent="emerald"
                />
              </div>

              {/* Line Chart + Pie Chart */}
              <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
                <div className="xl:col-span-8 card p-6">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                    <div>
                      <h2 className="text-base font-bold text-[#0F172A]">
                        Daily Scam Detection Trend
                      </h2>
                      <p className="text-xs text-[#64748B]">
                        Volume by risk tier over the last {overview?.days ?? OVERVIEW_DAYS} days
                      </p>
                    </div>
                    <span className="inline-flex items-center gap-1 rounded-full bg-[#ECFDF5] px-2.5 py-1 text-xs font-semibold text-[#047857]">
                      <TrendingUp className="h-3.5 w-3.5" />
                      {overview?.days ?? OVERVIEW_DAYS}-day window
                    </span>
                  </div>
                  <div className="h-72">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={trendChartData} margin={{ top: 5, right: 12, left: -12, bottom: 5 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                        <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                        <Tooltip
                          labelFormatter={(_label, payload) => payload?.[0]?.payload?.date || _label}
                          contentStyle={{
                            borderRadius: '10px',
                            border: '1px solid #E2E8F0',
                            fontSize: '12px',
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: '12px' }} />
                        <Line
                          type="monotone"
                          dataKey="genuine"
                          name="Genuine"
                          stroke="#10B981"
                          strokeWidth={2.5}
                          dot={{ r: 3 }}
                          activeDot={{ r: 5 }}
                        />
                        <Line
                          type="monotone"
                          dataKey="suspicious"
                          name="Suspicious"
                          stroke="#F59E0B"
                          strokeWidth={2.5}
                          dot={{ r: 3 }}
                          activeDot={{ r: 5 }}
                        />
                        <Line
                          type="monotone"
                          dataKey="highRisk"
                          name="High Risk Scam"
                          stroke="#EF4444"
                          strokeWidth={2.5}
                          dot={{ r: 3 }}
                          activeDot={{ r: 5 }}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="xl:col-span-4 card p-6 flex flex-col">
                  <h2 className="text-base font-bold text-[#0F172A]">
                    Risk Distribution
                  </h2>
                  <p className="text-xs text-[#64748B]">
                    Share of scanned listings by verdict
                  </p>
                  {riskCounts.total === 0 ? (
                    <div className="h-56 mt-2 flex items-center justify-center text-xs text-[#64748B] text-center px-4">
                      No job analyses recorded yet. Distribution will populate once users run scans.
                    </div>
                  ) : (
                    <div className="h-56 mt-2">
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie
                            data={pieData}
                            cx="50%"
                            cy="50%"
                            innerRadius={52}
                            outerRadius={80}
                            paddingAngle={3}
                            dataKey="value"
                          >
                            {pieData.map((entry) => (
                              <Cell key={entry.name} fill={entry.color} strokeWidth={0} />
                            ))}
                          </Pie>
                          <Tooltip
                            formatter={(val, name) => [val.toLocaleString(), name]}
                            contentStyle={{
                              borderRadius: '10px',
                              border: '1px solid #E2E8F0',
                              fontSize: '12px',
                            }}
                          />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                  <div className="mt-auto space-y-2 pt-3 border-t border-[#F1F5F9]">
                    {pieData.map((item) => (
                      <div key={item.name} className="flex items-center justify-between text-xs">
                        <span className="inline-flex items-center gap-2 text-[#475569]">
                          <span
                            className="h-2.5 w-2.5 rounded-full"
                            style={{ backgroundColor: item.color }}
                          />
                          {item.name}
                        </span>
                        <span className="font-bold text-[#0F172A] tabular-nums">
                          {item.value.toLocaleString()} (
                          {riskCounts.total > 0
                            ? Math.round((item.value / riskCounts.total) * 100)
                            : 0}
                          %)
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {/* Top Flagged Keywords Bar Chart */}
              <div className="card p-6">
                <div className="mb-4">
                  <h2 className="text-base font-bold text-[#0F172A]">
                    Top Flagged Scam Keywords
                  </h2>
                  <p className="text-xs text-[#64748B]">
                    Most frequently matched phrases across analyzed job postings
                  </p>
                </div>
                {topKeywordsData.length === 0 ? (
                  <div className="h-40 flex items-center justify-center text-xs text-[#64748B] text-center">
                    No flagged scam keywords recorded yet.
                  </div>
                ) : (
                  <div className="h-72">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart
                        data={topKeywordsData}
                        layout="vertical"
                        margin={{ top: 0, right: 24, left: 20, bottom: 0 }}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" horizontal={false} />
                        <XAxis allowDecimals={false} type="number" tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                        <YAxis
                          type="category"
                          dataKey="keyword"
                          width={145}
                          tick={{ fontSize: 12, fill: '#334155', fontWeight: 500 }}
                          axisLine={false}
                          tickLine={false}
                        />
                        <Tooltip
                          formatter={(val) => [`${val} detections`, 'Frequency']}
                          contentStyle={{
                            borderRadius: '10px',
                            border: '1px solid #E2E8F0',
                            fontSize: '12px',
                          }}
                        />
                        <Bar dataKey="count" fill="#4F46E5" radius={[0, 6, 6, 0]} barSize={20} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* TAB 2: REPORTED JOBS QUEUE */}
      {activeTab === 'reports' && (
        <div className="card overflow-hidden">
          <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 border-b border-[#E2E8F0] px-6 py-4">
            <div>
              <h2 className="text-base font-bold text-[#0F172A]">
                Reported Jobs Queue
              </h2>
              <p className="text-xs text-[#64748B]">
                Review snapshotted reports, update triage status, or attach analyst investigation notes.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="relative w-full sm:w-56">
                <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                <input
                  type="text"
                  value={reportSearch}
                  onChange={(e) => setReportSearch(e.target.value)}
                  placeholder="Search title, company, reporter..."
                  className="input-field pl-9 !py-1.5 text-xs"
                />
              </div>
              <select
                aria-label="Filter reports by status"
                value={reportStatusFilter}
                onChange={(e) => {
                  setReportStatusFilter(e.target.value);
                  setReportPage(1);
                }}
                className="input-field !w-auto !py-1.5 text-xs"
              >
                <option value="all">All Statuses</option>
                {REPORT_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {status}
                  </option>
                ))}
              </select>
              <span className="rounded-full bg-[#F1F5F9] px-3 py-1 text-xs font-semibold text-[#475569]">
                {reportsPagination.total} reports
              </span>
            </div>
          </div>

          {reportsActionMessage && (
            <div className="mx-6 mt-4 flex items-center gap-2 rounded-xl border border-[#A7F3D0] bg-[#ECFDF5] px-4 py-2.5 text-xs font-medium text-[#047857]">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{reportsActionMessage}</span>
            </div>
          )}

          {reportsError && (
            <div className="mx-6 mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-xs font-medium text-[#B91C1C]">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{reportsError}</span>
              </div>
              <button
                type="button"
                onClick={loadAdminReports}
                className="rounded-lg border border-[#FECACA] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#B91C1C] hover:bg-[#FEF2F2]"
              >
                Retry
              </button>
            </div>
          )}

          <div className="overflow-x-auto">
            {reportsLoading ? (
              <div className="flex flex-col items-center justify-center gap-2 py-14 text-sm text-[#475569]">
                <Loader2 className="h-6 w-6 animate-spin text-[#4F46E5]" />
                <span>Loading reported jobs...</span>
              </div>
            ) : adminReports.length === 0 ? (
              <div className="py-14 px-6 text-center">
                <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-[#F1F5F9] text-[#94A3B8]">
                  <Flag className="h-5 w-5" />
                </div>
                <p className="mt-3 text-sm font-bold text-[#0F172A]">
                  No reports found
                </p>
                <p className="mt-1 text-xs text-[#64748B]">
                  {debouncedReportSearch || reportStatusFilter !== 'all'
                    ? 'Try adjusting your search query or status filter.'
                    : 'Community-submitted scam reports will appear here for review.'}
                </p>
              </div>
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                    <th className="py-3 px-6">Reported Job</th>
                    <th className="py-3 px-4">Reporter &amp; Reason</th>
                    <th className="py-3 px-4">Risk Score</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Date</th>
                    <th className="py-3 px-6 text-right">Details &amp; Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F1F5F9] text-sm">
                  {adminReports.map((rep) => (
                    <tr key={rep.id} className="hover:bg-[#F8FAFC] transition-colors">
                      <td className="py-3.5 px-6">
                        <button
                          type="button"
                          onClick={() => openNotesModal(rep)}
                          className="text-left font-semibold text-[#0F172A] hover:text-[#4F46E5] block"
                        >
                          {rep.jobTitle}
                        </button>
                        <span className="text-xs text-[#64748B]">
                          {rep.companyName} · <span className="font-mono">{rep.id}</span>
                        </span>
                      </td>
                      <td className="py-3.5 px-4 max-w-[260px]">
                        <p className="text-xs font-semibold text-[#0F172A]">
                          {rep.reportedBy || 'JobShield User'}
                        </p>
                        <p className="text-xs text-[#475569] truncate" title={rep.reason}>
                          {rep.reason}
                        </p>
                      </td>
                      <td className="py-3.5 px-4">
                        {rep.riskScore != null ? (
                          <RiskBadge score={rep.riskScore} showScore size="xs" />
                        ) : (
                          <span className="inline-flex items-center rounded-full border border-[#E2E8F0] bg-[#F1F5F9] px-2 py-0.5 text-[11px] font-semibold text-[#64748B]">
                            N/A
                          </span>
                        )}
                      </td>
                      <td className="py-3.5 px-4">
                        <select
                          aria-label={`Status for ${rep.jobTitle}`}
                          value={rep.status}
                          disabled={updatingReportId === rep.id}
                          onChange={(e) => handleStatusChange(rep, e.target.value)}
                          className={`rounded-lg border px-2.5 py-1.5 text-xs font-bold focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/25 disabled:opacity-60 ${
                            REPORT_STATUS_STYLE[rep.status] || 'bg-white border-[#E2E8F0]'
                          }`}
                        >
                          {REPORT_STATUSES.map((status) => (
                            <option key={status} value={status}>
                              {status}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="py-3.5 px-4 text-xs text-[#64748B] whitespace-nowrap">
                        {formatDate(rep.submittedAt)}
                      </td>
                      <td className="py-3.5 px-6 text-right">
                        <button
                          type="button"
                          onClick={() => openNotesModal(rep)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#0F172A] hover:border-[#C7D2FE] hover:bg-[#EEF2FF] hover:text-[#4F46E5] transition-colors"
                        >
                          <MessageSquareText className="h-3.5 w-3.5" />
                          {rep.adminNotes ? 'View / Edit' : 'View / Note'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {!reportsLoading && reportsPagination.totalPages > 1 && (
            <div className="flex items-center justify-between border-t border-[#E2E8F0] bg-[#F8FAFC] px-6 py-3 text-xs text-[#475569]">
              <span>
                Page <span className="font-semibold text-[#0F172A]">{reportsPagination.page}</span> of{' '}
                <span className="font-semibold text-[#0F172A]">{reportsPagination.totalPages}</span>
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={reportPage <= 1}
                  onClick={() => setReportPage((p) => Math.max(1, p - 1))}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 font-semibold text-[#0F172A] hover:bg-[#F1F5F9] disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  Prev
                </button>
                <button
                  type="button"
                  disabled={reportPage >= reportsPagination.totalPages}
                  onClick={() =>
                    setReportPage((p) =>
                      Math.min(reportsPagination.totalPages, p + 1)
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 font-semibold text-[#0F172A] hover:bg-[#F1F5F9] disabled:opacity-40"
                >
                  Next
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 3: USERS MANAGEMENT */}
      {activeTab === 'users' && (
        <div className="card overflow-hidden">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-b border-[#E2E8F0] px-6 py-4">
            <div>
              <h2 className="text-base font-bold text-[#0F172A]">
                Users Management
              </h2>
              <p className="text-xs text-[#64748B]">
                Search registered accounts, inspect roles, and manage access status.
              </p>
            </div>
            <div className="flex items-center gap-2.5">
              <div className="relative w-full sm:w-72">
                <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                <input
                  type="text"
                  value={userSearch}
                  onChange={(e) => setUserSearch(e.target.value)}
                  placeholder="Search name, email, role..."
                  className="input-field pl-9 !py-2"
                />
              </div>
              <span className="rounded-full bg-[#F1F5F9] px-3 py-1 text-xs font-semibold text-[#475569] whitespace-nowrap">
                {usersPagination.total} users
              </span>
            </div>
          </div>

          {usersActionMessage && (
            <div className="mx-6 mt-4 flex items-center gap-2 rounded-xl border border-[#A7F3D0] bg-[#ECFDF5] px-4 py-2.5 text-xs font-medium text-[#047857]">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{usersActionMessage}</span>
            </div>
          )}

          {usersError && (
            <div className="mx-6 mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-xs font-medium text-[#B91C1C]">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{usersError}</span>
              </div>
              <button
                type="button"
                onClick={loadAdminUsers}
                className="rounded-lg border border-[#FECACA] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#B91C1C] hover:bg-[#FEF2F2]"
              >
                Retry
              </button>
            </div>
          )}

          <div className="overflow-x-auto">
            {usersLoading ? (
              <div className="flex flex-col items-center justify-center gap-2 py-14 text-sm text-[#475569]">
                <Loader2 className="h-6 w-6 animate-spin text-[#4F46E5]" />
                <span>Loading user accounts...</span>
              </div>
            ) : adminUsers.length === 0 ? (
              <div className="py-14 px-6 text-center">
                <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-[#F1F5F9] text-[#94A3B8]">
                  <Users className="h-5 w-5" />
                </div>
                <p className="mt-3 text-sm font-bold text-[#0F172A]">
                  No users found
                </p>
                <p className="mt-1 text-xs text-[#64748B]">
                  {debouncedUserSearch
                    ? 'Try adjusting your search query.'
                    : 'Registered accounts will appear here.'}
                </p>
              </div>
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                    <th className="py-3 px-6">User</th>
                    <th className="py-3 px-4">Role</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Scans</th>
                    <th className="py-3 px-4">Joined</th>
                    <th className="py-3 px-6 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F1F5F9] text-sm">
                  {adminUsers.map((u) => {
                    const initials = u.fullName
                      .split(' ')
                      .filter(Boolean)
                      .map((p) => p[0])
                      .join('')
                      .slice(0, 2)
                      .toUpperCase();
                    const isSelf = u.id === currentUserId;
                    const isBusy = updatingUserId === u.id;
                    return (
                      <tr key={u.id} className="hover:bg-[#F8FAFC] transition-colors">
                        <td className="py-3.5 px-6">
                          <div className="flex items-center gap-3">
                            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#EEF2FF] text-xs font-bold text-[#4F46E5]">
                              {initials || 'U'}
                            </div>
                            <div>
                              <p className="font-semibold text-[#0F172A]">
                                {u.fullName}
                                {isSelf && (
                                  <span className="ml-1.5 text-[10px] font-semibold text-[#4F46E5]">
                                    (You)
                                  </span>
                                )}
                              </p>
                              <p className="text-xs text-[#64748B]">{u.email}</p>
                            </div>
                          </div>
                        </td>
                        <td className="py-3.5 px-4">
                          <span
                            className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                              u.role === 'admin'
                                ? 'bg-[#EEF2FF] border-[#C7D2FE] text-[#4F46E5]'
                                : 'bg-[#F8FAFC] border-[#E2E8F0] text-[#475569]'
                            }`}
                          >
                            {u.role}
                          </span>
                        </td>
                        <td className="py-3.5 px-4">
                          <span
                            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                              u.isActive
                                ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#047857]'
                                : 'bg-[#FEF2F2] border-[#FECACA] text-[#DC2626]'
                            }`}
                          >
                            <span
                              className={`h-1.5 w-1.5 rounded-full ${
                                u.isActive ? 'bg-[#10B981]' : 'bg-[#EF4444]'
                              }`}
                            />
                            {u.isActive ? 'Active' : 'Suspended'}
                          </span>
                        </td>
                        <td className="py-3.5 px-4 text-xs font-semibold text-[#0F172A] tabular-nums">
                          {u.scansCount} scans
                        </td>
                        <td className="py-3.5 px-4 text-xs text-[#64748B] whitespace-nowrap">
                          {formatDate(u.createdAt)}
                        </td>
                        <td className="py-3.5 px-6 text-right">
                          <button
                            type="button"
                            disabled={isBusy || (isSelf && u.isActive)}
                            title={
                              isSelf && u.isActive
                                ? 'You cannot suspend your own account'
                                : undefined
                            }
                            onClick={() => handleToggleUserStatus(u)}
                            className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors disabled:opacity-50 ${
                              !u.isActive
                                ? 'border-[#A7F3D0] bg-[#ECFDF5] text-[#047857] hover:bg-[#D1FAE5]'
                                : 'border-[#E2E8F0] bg-white text-[#475569] hover:border-[#FECACA] hover:bg-[#FEF2F2] hover:text-[#DC2626]'
                            }`}
                          >
                            {isBusy
                              ? 'Updating...'
                              : u.isActive
                              ? 'Suspend'
                              : 'Reactivate'}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>

          {!usersLoading && usersPagination.totalPages > 1 && (
            <div className="flex items-center justify-between border-t border-[#E2E8F0] bg-[#F8FAFC] px-6 py-3 text-xs text-[#475569]">
              <span>
                Page <span className="font-semibold text-[#0F172A]">{usersPagination.page}</span> of{' '}
                <span className="font-semibold text-[#0F172A]">{usersPagination.totalPages}</span>
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={userPage <= 1}
                  onClick={() => setUserPage((p) => Math.max(1, p - 1))}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 font-semibold text-[#0F172A] hover:bg-[#F1F5F9] disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  Prev
                </button>
                <button
                  type="button"
                  disabled={userPage >= usersPagination.totalPages}
                  onClick={() =>
                    setUserPage((p) => Math.min(usersPagination.totalPages, p + 1))
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 font-semibold text-[#0F172A] hover:bg-[#F1F5F9] disabled:opacity-40"
                >
                  Next
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 4: MODEL EVALUATION */}
      {activeTab === 'evaluation' && (
        <div className="space-y-6">
          {modelEvalError && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#B91C1C]">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{modelEvalError}</span>
              </div>
              <button
                type="button"
                onClick={loadModelEvaluation}
                className="rounded-lg border border-[#FECACA] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#B91C1C] hover:bg-[#FEF2F2]"
              >
                Retry
              </button>
            </div>
          )}

          {modelEvalLoading && !modelEval ? (
            <div className="card py-14 flex flex-col items-center justify-center gap-2 text-sm text-[#475569]">
              <Loader2 className="h-6 w-6 animate-spin text-[#4F46E5]" />
              <span>Loading model evaluation metadata...</span>
            </div>
          ) : !modelEval || !servingModel ? (
            <div className="card py-14 px-6 text-center text-sm text-[#64748B]">
              Model evaluation metadata is currently unavailable.
            </div>
          ) : (
            <>
              <div className="card p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 bg-[#F8FAFC]">
                <div>
                  <p className="text-xs font-bold uppercase tracking-wider text-[#4F46E5]">
                    Active Serving-Aligned Model (Binary)
                  </p>
                  <h2 className="text-lg font-extrabold text-[#0F172A] mt-0.5">
                    {modelEval.model_version || 'Unavailable'} · {servingModel.model_name || 'N/A'}
                  </h2>
                  <p className="text-xs text-[#64748B] mt-0.5">
                    Dataset: {modelEval.dataset || 'N/A'} · Generated{' '}
                    {modelEval.generated_at ? formatDate(modelEval.generated_at) : 'N/A'} ·
                    Val F1 threshold: {servingModel.threshold ?? 'N/A'}
                  </p>
                </div>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-[#EEF2FF] border border-[#C7D2FE] px-3 py-1 text-xs font-bold text-[#4F46E5] self-start sm:self-auto">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Binary Classifier
                </span>
              </div>

              {/* Evaluation KPI Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
                <StatCard
                  label="Test Accuracy"
                  value={formatPct(servingMetrics?.accuracy)}
                  subtext="Overall held-out test set accuracy"
                  icon={Cpu}
                  accent="indigo"
                />
                <StatCard
                  label="Precision (Fraudulent)"
                  value={formatPct(servingMetrics?.precision)}
                  subtext={`PR-AUC: ${servingMetrics?.pr_auc != null ? servingMetrics.pr_auc.toFixed(4) : 'N/A'}`}
                  icon={Cpu}
                  accent="indigo"
                />
                <StatCard
                  label="Recall (Fraudulent)"
                  value={formatPct(servingMetrics?.recall)}
                  subtext={`ROC-AUC: ${servingMetrics?.roc_auc != null ? servingMetrics.roc_auc.toFixed(4) : 'N/A'}`}
                  icon={Cpu}
                  accent="indigo"
                />
                <StatCard
                  label="F1-Score (Fraudulent)"
                  value={formatPct(servingMetrics?.f1)}
                  subtext={`Macro F1: ${formatPct(servingMetrics?.macro_f1)}`}
                  icon={Cpu}
                  accent="indigo"
                />
              </div>

              {/* Binary Confusion Matrix Heatmap + Per-Class Table */}
              <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
                <div className="xl:col-span-6 card p-6 space-y-5">
                  <div>
                    <h3 className="text-base font-bold text-[#0F172A]">
                      Binary Confusion Matrix
                    </h3>
                    <p className="text-xs text-[#64748B]">
                      Evaluated on {totalCm.toLocaleString()} held-out test samples (Fraudulent vs. Genuine)
                    </p>
                  </div>

                  {!hasCm ? (
                    <div className="py-10 text-center text-xs text-[#64748B]">
                      Confusion matrix data is unavailable in model metadata.
                    </div>
                  ) : (
                    <div className="space-y-2">
                      <div className="grid grid-cols-12 gap-2 text-center text-[11px] font-bold uppercase tracking-wider text-[#64748B]">
                        <div className="col-span-4" />
                        <div className="col-span-4">Predicted: Fraudulent</div>
                        <div className="col-span-4">Predicted: Genuine</div>
                      </div>

                      {/* Row 1: Actual Fraudulent */}
                      <div className="grid grid-cols-12 gap-2 items-stretch">
                        <div className="col-span-4 flex flex-col justify-center pr-2 text-right">
                          <span className="text-xs font-bold text-[#0F172A]">Actual: Fraudulent</span>
                          <span className="text-[11px] text-[#64748B]">
                            n = {actualFraudCount.toLocaleString()}
                          </span>
                        </div>
                        <div className="col-span-4 rounded-xl border border-[#4F46E5] bg-[#4F46E5] p-5 text-center text-white shadow-sm">
                          <p className="text-[10px] font-bold uppercase tracking-wider text-indigo-200">
                            True Positive
                          </p>
                          <p className="mt-1 text-2xl sm:text-3xl font-extrabold tabular-nums">
                            {cmTp.toLocaleString()}
                          </p>
                          <p className="mt-1 text-xs text-indigo-100">
                            {actualFraudCount > 0
                              ? `${((cmTp / actualFraudCount) * 100).toFixed(1)}% Recall`
                              : 'N/A'}
                          </p>
                        </div>
                        <div className="col-span-4 rounded-xl border border-[#FECACA] bg-[#FEF2F2] p-5 text-center">
                          <p className="text-[10px] font-bold uppercase tracking-wider text-[#DC2626]">
                            False Negative
                          </p>
                          <p className="mt-1 text-2xl sm:text-3xl font-extrabold text-[#DC2626] tabular-nums">
                            {cmFn.toLocaleString()}
                          </p>
                          <p className="mt-1 text-xs text-[#B91C1C]">
                            {actualFraudCount > 0
                              ? `${((cmFn / actualFraudCount) * 100).toFixed(1)}% Missed`
                              : 'N/A'}
                          </p>
                        </div>
                      </div>

                      {/* Row 2: Actual Genuine */}
                      <div className="grid grid-cols-12 gap-2 items-stretch">
                        <div className="col-span-4 flex flex-col justify-center pr-2 text-right">
                          <span className="text-xs font-bold text-[#0F172A]">Actual: Genuine</span>
                          <span className="text-[11px] text-[#64748B]">
                            n = {actualGenuineCount.toLocaleString()}
                          </span>
                        </div>
                        <div className="col-span-4 rounded-xl border border-[#FDE68A] bg-[#FFFBEB] p-5 text-center">
                          <p className="text-[10px] font-bold uppercase tracking-wider text-[#B45309]">
                            False Positive
                          </p>
                          <p className="mt-1 text-2xl sm:text-3xl font-extrabold text-[#B45309] tabular-nums">
                            {cmFp.toLocaleString()}
                          </p>
                          <p className="mt-1 text-xs text-[#92400E]">
                            {actualGenuineCount > 0
                              ? `${((cmFp / actualGenuineCount) * 100).toFixed(1)}% FPR`
                              : 'N/A'}
                          </p>
                        </div>
                        <div className="col-span-4 rounded-xl border border-[#059669] bg-[#10B981] p-5 text-center text-white shadow-sm">
                          <p className="text-[10px] font-bold uppercase tracking-wider text-emerald-100">
                            True Negative
                          </p>
                          <p className="mt-1 text-2xl sm:text-3xl font-extrabold tabular-nums">
                            {cmTn.toLocaleString()}
                          </p>
                          <p className="mt-1 text-xs text-emerald-50">
                            {actualGenuineCount > 0
                              ? `${((cmTn / actualGenuineCount) * 100).toFixed(1)}% Specificity`
                              : 'N/A'}
                          </p>
                        </div>
                      </div>
                    </div>
                  )}
                </div>

                {/* Binary Per-Class Performance Table */}
                <div className="xl:col-span-6 card overflow-hidden flex flex-col">
                  <div className="px-6 py-5 border-b border-[#E2E8F0]">
                    <h3 className="text-base font-bold text-[#0F172A]">
                      Binary Class Breakdown
                    </h3>
                    <p className="text-xs text-[#64748B]">
                      Real test-set metrics for Genuine (0) and Fraudulent (1) classes.
                    </p>
                  </div>
                  <div className="overflow-x-auto flex-1">
                    <table className="w-full text-left border-collapse">
                      <thead>
                        <tr className="bg-[#F8FAFC] border-b border-[#E2E8F0] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                          <th className="py-3 px-6">Class</th>
                          <th className="py-3 px-4">Precision</th>
                          <th className="py-3 px-4">Recall</th>
                          <th className="py-3 px-4">F1-Score</th>
                          <th className="py-3 px-6 text-right">Support</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#F1F5F9] text-sm">
                        <tr className="hover:bg-[#F8FAFC]">
                          <td className="py-4 px-6 font-semibold text-[#0F172A]">
                            Genuine (0)
                          </td>
                          <td className="py-4 px-4 font-semibold text-[#475569] tabular-nums">
                            {formatPct(genuinePrecision)}
                          </td>
                          <td className="py-4 px-4 font-semibold text-[#475569] tabular-nums">
                            {formatPct(genuineRecall)}
                          </td>
                          <td className="py-4 px-4 font-bold text-[#4F46E5] tabular-nums">
                            {formatPct(genuineF1)}
                          </td>
                          <td className="py-4 px-6 text-right text-xs text-[#64748B] tabular-nums">
                            {hasCm ? actualGenuineCount.toLocaleString() : 'N/A'}
                          </td>
                        </tr>
                        <tr className="hover:bg-[#F8FAFC]">
                          <td className="py-4 px-6 font-semibold text-[#0F172A]">
                            Fraudulent (1)
                          </td>
                          <td className="py-4 px-4 font-semibold text-[#475569] tabular-nums">
                            {formatPct(servingMetrics?.precision)}
                          </td>
                          <td className="py-4 px-4 font-semibold text-[#475569] tabular-nums">
                            {formatPct(servingMetrics?.recall)}
                          </td>
                          <td className="py-4 px-4 font-bold text-[#4F46E5] tabular-nums">
                            {formatPct(servingMetrics?.f1)}
                          </td>
                          <td className="py-4 px-6 text-right text-xs text-[#64748B] tabular-nums">
                            {hasCm ? actualFraudCount.toLocaleString() : 'N/A'}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <div className="bg-[#F8FAFC] border-t border-[#E2E8F0] px-6 py-3.5 text-xs text-[#64748B]">
                    Metrics loaded from saved EMSCAD evaluation artifact (binary classification only; no fabricated third class). Historical dataset limitation: EMSCAD originates from 2012–2014; synthetic diagnostic benchmarks and experimental V2 shadow models are kept separate and are not included here. Input columns:{' '}
                    {Array.isArray(servingModel.input_columns)
                      ? servingModel.input_columns.join(', ')
                      : 'N/A'}
                    .
                  </div>
                </div>
              </div>
            </>
          )}
        </div>
      )}

      {/* Admin Notes & Report Snapshot Modal */}
      <Modal
        isOpen={Boolean(notesModalReport)}
        onClose={() => {
          if (!notesSaving) {
            setNotesModalReport(null);
            setNotesError('');
          }
        }}
        title="Report Details & Investigation Notes"
        subtitle={
          notesModalReport
            ? `${notesModalReport.jobTitle} · ${notesModalReport.companyName} (${notesModalReport.id})`
            : ''
        }
        footer={
          <>
            <button
              type="button"
              onClick={() => {
                setNotesModalReport(null);
                setNotesError('');
              }}
              disabled={notesSaving}
              className="btn-secondary"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleSaveNotes}
              disabled={notesSaving}
              className="btn-primary"
            >
              {notesSaving ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Saving...</span>
                </>
              ) : (
                <span>Save Notes</span>
              )}
            </button>
          </>
        }
      >
        {notesModalReport && (
          <div className="space-y-4">
            {notesError && (
              <div className="flex items-start gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-xs font-medium text-[#B91C1C]">
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                <span>{notesError}</span>
              </div>
            )}
            <div className="rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] p-3.5 text-xs space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold text-[#0F172A]">
                  Reporter:{' '}
                  <span className="font-normal text-[#475569]">
                    {notesModalReport.reportedBy || 'JobShield User'}
                    {notesModalReport.reporterEmail
                      ? ` (${notesModalReport.reporterEmail})`
                      : ''}
                  </span>
                </p>
                {notesModalReport.riskScore != null ? (
                  <RiskBadge score={notesModalReport.riskScore} showScore size="xs" />
                ) : (
                  <span className="rounded-full border border-[#E2E8F0] bg-white px-2 py-0.5 text-[11px] font-semibold text-[#64748B]">
                    Score: N/A
                  </span>
                )}
              </div>
              <p className="font-semibold text-[#0F172A]">
                Status:{' '}
                <span className="font-normal text-[#475569]">{notesModalReport.status}</span>
                {notesModalReport.scanId && (
                  <>
                    {' · '}Linked Scan:{' '}
                    <span className="font-mono font-normal text-[#64748B]">
                      {notesModalReport.scanId}
                    </span>
                  </>
                )}
              </p>
              <p className="text-[#64748B]">
                Submitted: {formatDateTime(notesModalReport.submittedAt)}
                {notesModalReport.reviewedAt
                  ? ` · Reviewed: ${formatDateTime(notesModalReport.reviewedAt)}`
                  : ''}
              </p>
              <p className="font-semibold text-[#0F172A]">
                Reporter Reason:{' '}
                <span className="font-normal text-[#475569]">{notesModalReport.reason}</span>
              </p>
              {notesModalReport.details && (
                <p className="text-[#64748B] whitespace-pre-wrap">{notesModalReport.details}</p>
              )}
              {isSafeHttpUrl(notesModalReport.jobUrl) && (
                <a
                  href={notesModalReport.jobUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-semibold text-[#4F46E5] hover:underline break-all"
                >
                  {notesModalReport.jobUrl}
                  <ExternalLink className="h-3 w-3 shrink-0" />
                </a>
              )}
              {notesModalReport.jobDescription && (
                <div className="pt-1">
                  <p className="font-semibold text-[#0F172A] mb-1">
                    Snapshotted Job Description
                  </p>
                  <div className="max-h-36 overflow-y-auto rounded-lg border border-[#E2E8F0] bg-white p-2.5 text-[#475569] whitespace-pre-wrap leading-relaxed">
                    {notesModalReport.jobDescription}
                  </div>
                </div>
              )}
            </div>
            <div>
              <label htmlFor="admin-notes" className="label-text">
                Analyst Notes
              </label>
              <textarea
                id="admin-notes"
                rows={4}
                value={notesDraft}
                onChange={(e) => setNotesDraft(e.target.value)}
                disabled={notesSaving}
                placeholder="Document WHOIS lookup findings, blocklist actions, or recruiter verification notes..."
                className="input-field resize-none"
              />
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
