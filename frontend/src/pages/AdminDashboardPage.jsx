import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  CheckCircle2,
  Cpu,
  FileWarning,
  Flag,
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
import { useData } from '../context/DataContext';
import {
  MODEL_EVALUATION,
  SCAM_TREND_DATA,
  TOP_FLAGGED_KEYWORDS,
} from '../data/mockData';
import { formatDate } from '../utils/theme';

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

export default function AdminDashboardPage() {
  const {
    analyses,
    reports,
    users,
    updateReportStatus,
    updateReportNotes,
    toggleUserStatus,
  } = useData();

  const [activeTab, setActiveTab] = useState('overview');
  const [userSearch, setUserSearch] = useState('');
  const [notesModalReport, setNotesModalReport] = useState(null);
  const [notesDraft, setNotesDraft] = useState('');

  // Aggregated platform-wide numbers (scaled with mock historical baseline + live user scans)
  const riskCounts = useMemo(() => {
    const genuine = 998 + analyses.filter((a) => a.riskScore < 40).length;
    const suspicious = 412 + analyses.filter((a) => a.riskScore >= 40 && a.riskScore < 70).length;
    const highRisk = 438 + analyses.filter((a) => a.riskScore >= 70).length;
    return {
      total: genuine + suspicious + highRisk,
      genuine,
      suspicious,
      highRisk,
    };
  }, [analyses]);

  const pieData = [
    { name: 'Potentially Genuine', value: riskCounts.genuine, color: '#10B981' },
    { name: 'Suspicious', value: riskCounts.suspicious, color: '#F59E0B' },
    { name: 'High Risk Scam', value: riskCounts.highRisk, color: '#EF4444' },
  ];

  const pendingReportsCount = reports.filter((r) => r.status === 'Pending').length;

  const filteredUsers = useMemo(() => {
    const q = userSearch.trim().toLowerCase();
    if (!q) return users;
    return users.filter(
      (u) =>
        u.name.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        u.role.toLowerCase().includes(q) ||
        u.status.toLowerCase().includes(q)
    );
  }, [users, userSearch]);

  const openNotesModal = (report) => {
    setNotesModalReport(report);
    setNotesDraft(report.adminNotes || '');
  };

  const handleSaveNotes = () => {
    if (!notesModalReport) return;
    updateReportNotes(notesModalReport.id, notesDraft.trim());
    setNotesModalReport(null);
  };

  const cm = MODEL_EVALUATION.confusionMatrix;
  const totalCm = cm.truePositive + cm.falseNegative + cm.falsePositive + cm.trueNegative;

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
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <StatCard
              label="Total Platform Scans"
              value={riskCounts.total.toLocaleString()}
              subtext="+14.2% vs last 14 days"
              icon={Activity}
              accent="indigo"
              badge="Live"
            />
            <StatCard
              label="High-Risk Scams Caught"
              value={riskCounts.highRisk.toLocaleString()}
              subtext={`${Math.round((riskCounts.highRisk / riskCounts.total) * 100)}% of total volume`}
              icon={ShieldAlert}
              accent="red"
            />
            <StatCard
              label="Pending Report Queue"
              value={pendingReportsCount}
              subtext={`${reports.length} total community reports`}
              icon={FileWarning}
              accent="amber"
            />
            <StatCard
              label="Registered Users"
              value={users.length}
              subtext={`${users.filter((u) => u.status === 'Active').length} active accounts`}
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
                    Volume by risk tier over the last 14 days
                  </p>
                </div>
                <span className="inline-flex items-center gap-1 rounded-full bg-[#ECFDF5] px-2.5 py-1 text-xs font-semibold text-[#047857]">
                  <TrendingUp className="h-3.5 w-3.5" />
                  14-day window
                </span>
              </div>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={SCAM_TREND_DATA} margin={{ top: 5, right: 12, left: -12, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                    <Tooltip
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
                      {Math.round((item.value / riskCounts.total) * 100)}%)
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
                Most frequently matched phrases across high-risk job postings
              </p>
            </div>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={TOP_FLAGGED_KEYWORDS}
                  layout="vertical"
                  margin={{ top: 0, right: 24, left: 20, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" horizontal={false} />
                  <XAxis type="number" tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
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
          </div>
        </div>
      )}

      {/* TAB 2: REPORTED JOBS QUEUE */}
      {activeTab === 'reports' && (
        <div className="card overflow-hidden">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-[#E2E8F0] px-6 py-4">
            <div>
              <h2 className="text-base font-bold text-[#0F172A]">
                Reported Jobs Queue
              </h2>
              <p className="text-xs text-[#64748B]">
                Update triage status or attach analyst investigation notes to any report.
              </p>
            </div>
            <span className="rounded-full bg-[#F1F5F9] px-3 py-1 text-xs font-semibold text-[#475569] self-start">
              {reports.length} reports
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                  <th className="py-3 px-6">Reported Job</th>
                  <th className="py-3 px-4">Reporter &amp; Reason</th>
                  <th className="py-3 px-4">Risk Score</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Date</th>
                  <th className="py-3 px-6 text-right">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F1F5F9] text-sm">
                {reports.map((rep) => (
                  <tr key={rep.id} className="hover:bg-[#F8FAFC] transition-colors">
                    <td className="py-3.5 px-6">
                      <Link
                        to={`/results/${rep.scanId}`}
                        className="font-semibold text-[#0F172A] hover:text-[#4F46E5] block"
                      >
                        {rep.jobTitle}
                      </Link>
                      <span className="text-xs text-[#64748B]">
                        {rep.companyName} · <span className="font-mono">{rep.id}</span>
                      </span>
                    </td>
                    <td className="py-3.5 px-4 max-w-[260px]">
                      <p className="text-xs font-semibold text-[#0F172A]">{rep.reportedBy}</p>
                      <p className="text-xs text-[#475569] truncate" title={rep.reason}>
                        {rep.reason}
                      </p>
                    </td>
                    <td className="py-3.5 px-4">
                      <RiskBadge score={rep.riskScore} showScore size="xs" />
                    </td>
                    <td className="py-3.5 px-4">
                      <select
                        aria-label={`Status for ${rep.jobTitle}`}
                        value={rep.status}
                        onChange={(e) => updateReportStatus(rep.id, e.target.value)}
                        className={`rounded-lg border px-2.5 py-1.5 text-xs font-bold focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/25 ${
                          REPORT_STATUS_STYLE[rep.status] || 'bg-white border-[#E2E8F0]'
                        }`}
                      >
                        <option value="Pending">Pending</option>
                        <option value="Reviewed">Reviewed</option>
                        <option value="Confirmed Scam">Confirmed Scam</option>
                        <option value="Dismissed">Dismissed</option>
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
                        {rep.adminNotes ? 'Edit Note' : 'Add Note'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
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
          </div>

          <div className="overflow-x-auto">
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
                {filteredUsers.map((u) => {
                  const initials = u.name
                    .split(' ')
                    .map((p) => p[0])
                    .join('')
                    .slice(0, 2)
                    .toUpperCase();
                  return (
                    <tr key={u.id} className="hover:bg-[#F8FAFC] transition-colors">
                      <td className="py-3.5 px-6">
                        <div className="flex items-center gap-3">
                          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#EEF2FF] text-xs font-bold text-[#4F46E5]">
                            {initials}
                          </div>
                          <div>
                            <p className="font-semibold text-[#0F172A]">{u.name}</p>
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
                            u.status === 'Active'
                              ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#047857]'
                              : u.status === 'Pending'
                              ? 'bg-[#FFFBEB] border-[#FDE68A] text-[#B45309]'
                              : 'bg-[#FEF2F2] border-[#FECACA] text-[#DC2626]'
                          }`}
                        >
                          <span
                            className={`h-1.5 w-1.5 rounded-full ${
                              u.status === 'Active'
                                ? 'bg-[#10B981]'
                                : u.status === 'Pending'
                                ? 'bg-[#F59E0B]'
                                : 'bg-[#EF4444]'
                            }`}
                          />
                          {u.status}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-xs font-semibold text-[#0F172A] tabular-nums">
                        {u.scansCount} scans
                      </td>
                      <td className="py-3.5 px-4 text-xs text-[#64748B] whitespace-nowrap">
                        {formatDate(u.joinedAt)}
                      </td>
                      <td className="py-3.5 px-6 text-right">
                        <button
                          type="button"
                          onClick={() => toggleUserStatus(u.id)}
                          className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                            u.status === 'Suspended'
                              ? 'border-[#A7F3D0] bg-[#ECFDF5] text-[#047857] hover:bg-[#D1FAE5]'
                              : 'border-[#E2E8F0] bg-white text-[#475569] hover:border-[#FECACA] hover:bg-[#FEF2F2] hover:text-[#DC2626]'
                          }`}
                        >
                          {u.status === 'Suspended' ? 'Reactivate' : 'Suspend'}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 4: MODEL EVALUATION */}
      {activeTab === 'evaluation' && (
        <div className="space-y-6">
          <div className="card p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 bg-[#F8FAFC]">
            <div>
              <p className="text-xs font-bold uppercase tracking-wider text-[#4F46E5]">
                Active Production Model
              </p>
              <h2 className="text-lg font-extrabold text-[#0F172A] mt-0.5">
                {MODEL_EVALUATION.modelVersion}
              </h2>
              <p className="text-xs text-[#64748B] mt-0.5">
                Dataset: {MODEL_EVALUATION.dataset} · Last trained {MODEL_EVALUATION.lastTrained}
              </p>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[#ECFDF5] border border-[#A7F3D0] px-3 py-1 text-xs font-bold text-[#047857] self-start sm:self-auto">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Healthy Benchmark
            </span>
          </div>

          {/* Evaluation KPI Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            {MODEL_EVALUATION.metrics.map((m) => (
              <StatCard
                key={m.label}
                label={m.label}
                value={`${m.value}%`}
                subtext={m.description}
                badge={m.delta}
                icon={Cpu}
                accent="indigo"
              />
            ))}
          </div>

          {/* Confusion Matrix Heatmap + Per-Class Table */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
            <div className="xl:col-span-6 card p-6 space-y-5">
              <div>
                <h3 className="text-base font-bold text-[#0F172A]">
                  Confusion Matrix Heatmap
                </h3>
                <p className="text-xs text-[#64748B]">
                  Evaluated on {totalCm.toLocaleString()} held-out validation samples (Scam vs. Genuine)
                </p>
              </div>

              <div className="space-y-2">
                <div className="grid grid-cols-12 gap-2 text-center text-[11px] font-bold uppercase tracking-wider text-[#64748B]">
                  <div className="col-span-4" />
                  <div className="col-span-4">Predicted: Scam</div>
                  <div className="col-span-4">Predicted: Genuine</div>
                </div>

                {/* Row 1: Actual Scam */}
                <div className="grid grid-cols-12 gap-2 items-stretch">
                  <div className="col-span-4 flex flex-col justify-center pr-2 text-right">
                    <span className="text-xs font-bold text-[#0F172A]">Actual: Scam</span>
                    <span className="text-[11px] text-[#64748B]">
                      n = {(cm.truePositive + cm.falseNegative).toLocaleString()}
                    </span>
                  </div>
                  <div className="col-span-4 rounded-xl border border-[#4F46E5] bg-[#4F46E5] p-5 text-center text-white shadow-sm">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-indigo-200">
                      True Positive
                    </p>
                    <p className="mt-1 text-2xl sm:text-3xl font-extrabold tabular-nums">
                      {cm.truePositive.toLocaleString()}
                    </p>
                    <p className="mt-1 text-xs text-indigo-100">
                      {((cm.truePositive / (cm.truePositive + cm.falseNegative)) * 100).toFixed(1)}% Recall
                    </p>
                  </div>
                  <div className="col-span-4 rounded-xl border border-[#FECACA] bg-[#FEF2F2] p-5 text-center">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-[#DC2626]">
                      False Negative
                    </p>
                    <p className="mt-1 text-2xl sm:text-3xl font-extrabold text-[#DC2626] tabular-nums">
                      {cm.falseNegative}
                    </p>
                    <p className="mt-1 text-xs text-[#B91C1C]">
                      {((cm.falseNegative / (cm.truePositive + cm.falseNegative)) * 100).toFixed(1)}% Missed
                    </p>
                  </div>
                </div>

                {/* Row 2: Actual Genuine */}
                <div className="grid grid-cols-12 gap-2 items-stretch">
                  <div className="col-span-4 flex flex-col justify-center pr-2 text-right">
                    <span className="text-xs font-bold text-[#0F172A]">Actual: Genuine</span>
                    <span className="text-[11px] text-[#64748B]">
                      n = {(cm.falsePositive + cm.trueNegative).toLocaleString()}
                    </span>
                  </div>
                  <div className="col-span-4 rounded-xl border border-[#FDE68A] bg-[#FFFBEB] p-5 text-center">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-[#B45309]">
                      False Positive
                    </p>
                    <p className="mt-1 text-2xl sm:text-3xl font-extrabold text-[#B45309] tabular-nums">
                      {cm.falsePositive}
                    </p>
                    <p className="mt-1 text-xs text-[#92400E]">
                      {((cm.falsePositive / (cm.falsePositive + cm.trueNegative)) * 100).toFixed(1)}% FPR
                    </p>
                  </div>
                  <div className="col-span-4 rounded-xl border border-[#059669] bg-[#10B981] p-5 text-center text-white shadow-sm">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-emerald-100">
                      True Negative
                    </p>
                    <p className="mt-1 text-2xl sm:text-3xl font-extrabold tabular-nums">
                      {cm.trueNegative.toLocaleString()}
                    </p>
                    <p className="mt-1 text-xs text-emerald-50">
                      {((cm.trueNegative / (cm.falsePositive + cm.trueNegative)) * 100).toFixed(1)}% Specificity
                    </p>
                  </div>
                </div>
              </div>
            </div>

            {/* Per-Class Performance Table */}
            <div className="xl:col-span-6 card overflow-hidden flex flex-col">
              <div className="px-6 py-5 border-b border-[#E2E8F0]">
                <h3 className="text-base font-bold text-[#0F172A]">
                  Per-Class Evaluation Breakdown
                </h3>
                <p className="text-xs text-[#64748B]">
                  Precision, recall, F1-score, and validation support across all 3 risk tiers.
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
                    {MODEL_EVALUATION.perClassMetrics.map((row) => (
                      <tr key={row.className} className="hover:bg-[#F8FAFC]">
                        <td className="py-4 px-6 font-semibold text-[#0F172A]">
                          {row.className}
                        </td>
                        <td className="py-4 px-4 font-semibold text-[#475569] tabular-nums">
                          {row.precision}%
                        </td>
                        <td className="py-4 px-4 font-semibold text-[#475569] tabular-nums">
                          {row.recall}%
                        </td>
                        <td className="py-4 px-4 font-bold text-[#4F46E5] tabular-nums">
                          {row.f1}%
                        </td>
                        <td className="py-4 px-6 text-right text-xs text-[#64748B] tabular-nums">
                          {row.support.toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="bg-[#F8FAFC] border-t border-[#E2E8F0] px-6 py-3.5 text-xs text-[#64748B]">
                Mock evaluation metrics generated from synthetic EMSCAD-style validation benchmarks for UI demonstration.
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Admin Notes Modal */}
      <Modal
        isOpen={Boolean(notesModalReport)}
        onClose={() => setNotesModalReport(null)}
        title="Admin Investigation Notes"
        subtitle={
          notesModalReport
            ? `${notesModalReport.jobTitle} · ${notesModalReport.companyName} (${notesModalReport.id})`
            : ''
        }
        footer={
          <>
            <button
              type="button"
              onClick={() => setNotesModalReport(null)}
              className="btn-secondary"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleSaveNotes}
              className="btn-primary"
            >
              Save Notes
            </button>
          </>
        }
      >
        {notesModalReport && (
          <div className="space-y-4">
            <div className="rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] p-3.5 text-xs space-y-1">
              <p className="font-semibold text-[#0F172A]">
                Reporter Reason: <span className="font-normal text-[#475569]">{notesModalReport.reason}</span>
              </p>
              <p className="text-[#64748B]">{notesModalReport.details}</p>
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
