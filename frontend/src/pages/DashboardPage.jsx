import React, { useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FileCheck2,
  History,
  Loader2,
  ScanSearch,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import StatCard from '../components/StatCard';
import RiskBadge from '../components/RiskBadge';
import { useAuth } from '../context/AuthContext';
import { useData } from '../context/DataContext';
import { formatDate, getRiskMeta } from '../utils/theme';

export default function DashboardPage() {
  const { user } = useAuth();
  const {
    analyses,
    analysisSummary,
    analysesLoading,
    analysesError,
    refreshAnalyses,
  } = useData();

  useEffect(() => {
    refreshAnalyses({ page: 1, limit: 6 }).catch(() => {
      // Error surfaced via analysesError
    });
  }, [refreshAnalyses, user?.id]);

  const stats = analysisSummary;

  const pieData = [
    { name: 'Potentially Genuine', value: stats.genuine, color: '#10B981' },
    { name: 'Suspicious', value: stats.suspicious, color: '#F59E0B' },
    { name: 'High Risk', value: stats.highRisk, color: '#EF4444' },
  ].filter((d) => d.value > 0);

  const recentScans = analyses.slice(0, 6);

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-[#0F172A]">
            Welcome back, {(user?.full_name || user?.name)?.split(' ')[0] || 'there'}
          </h1>
          <p className="mt-1 text-sm text-[#475569]">
            Here is your real-time job scam screening overview and recent analyses.
          </p>
        </div>
        <Link to="/analyze" className="btn-primary self-start sm:self-auto">
          <ScanSearch className="h-4 w-4" />
          <span>New Analysis</span>
        </Link>
      </div>

      {/* KPI Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <StatCard
          label="Total Analyzed"
          value={stats.total}
          subtext={`Avg. risk score: ${stats.avgRiskScore}/100`}
          icon={FileCheck2}
          accent="indigo"
        />
        <StatCard
          label="Potentially Genuine"
          value={stats.genuine}
          subtext="Score 0–39 · Safe signals"
          icon={CheckCircle2}
          accent="emerald"
        />
        <StatCard
          label="Suspicious"
          value={stats.suspicious}
          subtext="Score 40–69 · Verify first"
          icon={AlertTriangle}
          accent="amber"
        />
        <StatCard
          label="High Risk"
          value={stats.highRisk}
          subtext="Score 70–100 · Likely scam"
          icon={ShieldAlert}
          accent="red"
        />
      </div>

      {/* Quick Action + Risk Distribution */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 card p-6 bg-gradient-to-br from-[#4F46E5] to-[#3730A3] text-white border-0 flex flex-col justify-between gap-6 relative overflow-hidden">
          <div className="pointer-events-none absolute -right-12 -top-12 h-48 w-48 rounded-full bg-white/10 blur-2xl" />
          <div className="relative z-10 max-w-xl">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-semibold text-indigo-100">
              <Sparkles className="h-3.5 w-3.5" />
              <span>Instant AI Verification</span>
            </div>
            <h2 className="mt-3 text-xl sm:text-2xl font-bold tracking-tight">
              Received a suspicious recruiter email or link?
            </h2>
            <p className="mt-2 text-sm text-indigo-100/95 leading-relaxed">
              Paste the job text or application URL to inspect scam phrases, check domain age &amp; SSL encryption, detect salary anomalies, and generate a shareable safety report.
            </p>
          </div>
          <div className="relative z-10 flex flex-wrap gap-3">
            <Link
              to="/analyze"
              className="inline-flex items-center gap-2 rounded-lg bg-white px-4 py-2.5 text-sm font-bold text-[#4F46E5] hover:bg-indigo-50 transition-colors"
            >
              <ScanSearch className="h-4 w-4" />
              Analyze a Job Now
            </Link>
            <Link
              to="/history"
              className="inline-flex items-center gap-2 rounded-lg bg-white/15 px-4 py-2.5 text-sm font-semibold text-white ring-1 ring-white/25 hover:bg-white/20 transition-colors"
            >
              <History className="h-4 w-4" />
              Browse Full History
            </Link>
          </div>
        </div>

        {/* Distribution Mini Chart */}
        <div className="card p-5 flex flex-col">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-[#0F172A]">Risk Distribution</h2>
            <span className="text-xs font-medium text-[#64748B]">
              {stats.total} scans
            </span>
          </div>
          <div className="h-44 mt-2 flex items-center justify-center">
            {analysesLoading ? (
              <Loader2 className="h-6 w-6 animate-spin text-[#4F46E5]" />
            ) : pieData.length === 0 ? (
              <p className="text-xs text-[#64748B] text-center px-4">
                No scans yet. Run your first analysis to view risk distribution.
              </p>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={pieData}
                    cx="50%"
                    cy="50%"
                    innerRadius={44}
                    outerRadius={68}
                    paddingAngle={3}
                    dataKey="value"
                  >
                    {pieData.map((entry) => (
                      <Cell key={entry.name} fill={entry.color} strokeWidth={0} />
                    ))}
                  </Pie>
                  <Tooltip
                    formatter={(value, name) => [`${value} scans`, name]}
                    contentStyle={{
                      borderRadius: '10px',
                      border: '1px solid #E2E8F0',
                      fontSize: '12px',
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
            )}
          </div>
          <div className="mt-auto space-y-1.5 pt-2 border-t border-[#F1F5F9]">
            {pieData.length === 0 ? (
              <div className="text-xs text-[#64748B] text-center">
                Genuine: 0 · Suspicious: 0 · High Risk: 0
              </div>
            ) : (
              pieData.map((d) => (
                <div key={d.name} className="flex items-center justify-between text-xs">
                  <span className="inline-flex items-center gap-2 text-[#475569]">
                    <span
                      className="h-2.5 w-2.5 rounded-full"
                      style={{ backgroundColor: d.color }}
                    />
                    {d.name}
                  </span>
                  <span className="font-bold text-[#0F172A] tabular-nums">
                    {d.value} ({stats.total ? Math.round((d.value / stats.total) * 100) : 0}%)
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Recent Scans Table */}
      <div className="card overflow-hidden">
        <div className="flex items-center justify-between gap-4 border-b border-[#E2E8F0] px-6 py-4">
          <div>
            <h2 className="text-base font-bold text-[#0F172A]">Recent Scans</h2>
            <p className="text-xs text-[#64748B] mt-0.5">
              Click any row to view its complete fraud breakdown and verification checks.
            </p>
          </div>
          <Link
            to="/history"
            className="inline-flex items-center gap-1 text-xs font-semibold text-[#4F46E5] hover:underline whitespace-nowrap"
          >
            View all
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        <div className="overflow-x-auto">
          {analysesLoading ? (
            <div className="py-10 flex flex-col items-center justify-center gap-2">
              <Loader2 className="h-5 w-5 animate-spin text-[#4F46E5]" />
              <p className="text-xs text-[#64748B]">Loading recent scans...</p>
            </div>
          ) : analysesError ? (
            <div className="py-8 px-6 text-center text-sm text-[#DC2626]">
              {analysesError}
            </div>
          ) : recentScans.length === 0 ? (
            <div className="py-10 px-6 text-center">
              <p className="text-sm font-semibold text-[#0F172A]">
                No job analyses yet
              </p>
              <p className="mt-1 text-xs text-[#64748B]">
                Submit a job posting or URL to start seeing real scan results here.
              </p>
              <Link to="/analyze" className="btn-primary mt-4 inline-flex !py-2 !px-4 text-xs">
                <ScanSearch className="h-3.5 w-3.5" />
                Run First Analysis
              </Link>
            </div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                  <th className="py-3 px-6">Job Title &amp; Company</th>
                  <th className="py-3 px-4">Source</th>
                  <th className="py-3 px-4">Risk Score</th>
                  <th className="py-3 px-4">Classification</th>
                  <th className="py-3 px-4">Analyzed</th>
                  <th className="py-3 px-6 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F1F5F9] text-sm">
                {recentScans.map((scan) => {
                  const meta = getRiskMeta(scan.riskScore);
                  return (
                    <tr
                      key={scan.id}
                      className="hover:bg-[#F8FAFC] transition-colors"
                    >
                      <td className="py-3.5 px-6">
                        <Link
                          to={`/results/${scan.id}`}
                          className="font-semibold text-[#0F172A] hover:text-[#4F46E5] transition-colors block"
                        >
                          {scan.jobTitle}
                        </Link>
                        <span className="text-xs text-[#64748B]">{scan.companyName}</span>
                      </td>
                      <td className="py-3.5 px-4">
                        <span className="inline-flex items-center rounded-md bg-[#F1F5F9] px-2 py-0.5 text-[11px] font-medium text-[#475569] uppercase">
                          {scan.sourceType}
                        </span>
                      </td>
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-2.5 min-w-[100px]">
                          <span
                            className="text-sm font-bold tabular-nums w-7"
                            style={{ color: meta.color }}
                          >
                            {scan.riskScore}
                          </span>
                          <div className="h-1.5 w-16 rounded-full bg-[#E2E8F0] overflow-hidden">
                            <div
                              className="h-full rounded-full"
                              style={{
                                width: `${scan.riskScore}%`,
                                backgroundColor: meta.color,
                              }}
                            />
                          </div>
                        </div>
                      </td>
                      <td className="py-3.5 px-4">
                        <RiskBadge score={scan.riskScore} />
                      </td>
                      <td className="py-3.5 px-4 text-xs text-[#64748B] whitespace-nowrap">
                        {formatDate(scan.analyzedAt)}
                      </td>
                      <td className="py-3.5 px-6 text-right">
                        <Link
                          to={`/results/${scan.id}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#0F172A] hover:border-[#C7D2FE] hover:bg-[#EEF2FF] hover:text-[#4F46E5] transition-colors"
                        >
                          View
                          <ArrowRight className="h-3 w-3" />
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
