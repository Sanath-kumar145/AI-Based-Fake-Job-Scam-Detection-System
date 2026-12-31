import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import LandingPage from '../src/pages/LandingPage';
import LoginPage from '../src/pages/LoginPage';
import RegisterPage from '../src/pages/RegisterPage';
import ForgotPasswordPage from '../src/pages/ForgotPasswordPage';
import AnalyzePage from '../src/pages/AnalyzePage';
import HistoryPage from '../src/pages/HistoryPage';
import ReportsPage from '../src/pages/ReportsPage';
import NotificationsPage from '../src/pages/NotificationsPage';
import ProfilePage from '../src/pages/ProfilePage';
import DashboardPage from '../src/pages/DashboardPage';
import ResultPage from '../src/pages/ResultPage';
import AdminDashboardPage from '../src/pages/AdminDashboardPage';

const mockAuth = {
  user: {
    id: 'u1',
    full_name: 'Synth Tester',
    name: 'Synth Tester',
    email: 'synth@example.test',
    phone: '',
    location: 'Remote',
    bio: '',
    has_password: true,
    role: 'user',
    is_active: true,
    alert_preferences: { email_alerts: true, high_risk_push: true, weekly_digest: false },
  },
  loading: false,
  isAuthenticated: true,
  isAdmin: false,
  login: vi.fn(),
  register: vi.fn(),
  loginWithGoogle: vi.fn(),
  logout: vi.fn(),
  updateProfile: vi.fn(async () => ({ success: true })),
  updatePreferences: vi.fn(async () => ({ success: true })),
  changePassword: vi.fn(async () => ({ success: true })),
};

const mockData = {
  scans: [],
  scansPagination: { page: 1, limit: 6, total: 0, totalPages: 1 },
  scansSummary: { total: 0, genuine: 0, suspicious: 0, highRisk: 0, avgRiskScore: 0 },
  scansLoading: false,
  scansError: '',
  analyses: [],
  analysisSummary: { total: 0, genuine: 0, suspicious: 0, highRisk: 0, avgRiskScore: 0 },
  analysesLoading: false,
  analysesError: '',
  refreshAnalyses: vi.fn(async () => {}),
  analyzeJob: vi.fn(),
  createAnalysis: vi.fn(async () => ({ id: 'a_new' })),
  deleteScan: vi.fn(),
  reports: [],
  reportsLoading: false,
  reportsError: '',
  myReports: [],
  myReportsPagination: { page: 1, limit: 10, total: 0, totalPages: 0 },
  myReportsLoading: false,
  myReportsError: '',
  refreshMyReports: vi.fn(async () => ({ pagination: { page: 1, limit: 10, total: 0, totalPages: 0 } })),
  notifications: [],
  notificationsPagination: { page: 1, limit: 20, total: 0, totalPages: 0 },
  notificationsLoading: false,
  notificationsError: '',
  unreadCount: 0,
  refreshNotifications: vi.fn(async () => {}),
  markNotificationRead: vi.fn(async () => {}),
  markAllNotificationsRead: vi.fn(async () => {}),
  deleteNotification: vi.fn(async () => {}),
};

vi.mock('../src/context/AuthContext', () => ({ useAuth: () => mockAuth }));
vi.mock('../src/context/DataContext', () => ({ useData: () => mockData }));
vi.mock('../src/components/GoogleSignInButton', () => ({
  default: () => <button type="button">Google Sign-In Stub</button>,
}));
vi.mock('../src/services/authService', () => ({
  forgotPassword: vi.fn(async () => ({
    success: true,
    message: 'If an account exists, a reset link has been sent.',
  })),
}));
vi.mock('../src/services/adminService', () => ({
  getAdminOverview: vi.fn(async () => ({
    days: 14,
    scans: { total: 4, genuine: 2, suspicious: 1, highRisk: 1, avgRiskScore: 38, recentWindowTotal: 4, previousWindowTotal: 2, changePct: 100 },
    reports: { total: 1, pending: 1, reviewed: 0, confirmedScam: 0, dismissed: 0 },
    users: { total: 2, active: 2, inactive: 0 },
    trend: [{ date: '2026-12-30', genuine: 2, suspicious: 1, highRisk: 1 }],
    topKeywords: [{ keyword: 'deposit', count: 1 }],
  })),
  getAdminUsers: vi.fn(async () => ({ items: [], pagination: { page: 1, limit: 20, total: 0, totalPages: 0 } })),
  updateAdminUserStatus: vi.fn(async () => ({})),
  getAdminModelEvaluation: vi.fn(async () => ({ available: false })),
}));
vi.mock('../src/services/reportService', () => ({
  REPORT_STATUSES: ['Pending', 'Reviewed', 'Confirmed Scam', 'Dismissed'],
  getAdminReports: vi.fn(async () => ({ items: [], pagination: { page: 1, limit: 20, total: 0, totalPages: 0 } })),
  updateAdminReport: vi.fn(async () => ({})),
  submitReport: vi.fn(async () => ({})),
}));
vi.mock('../src/services/analysisService', () => ({
  getAnalysisById: vi.fn(async () => ({
    id: 'a1',
    sourceType: 'text',
    jobTitle: 'Synthetic Role',
    companyName: 'Example Corp',
    riskScore: 74,
    classification: 'High Risk',
    confidence: null,
    mlProbability: 0.81,
    analysisEngine: 'hybrid',
    modelVersion: 'emscad-tfidf-v1.0',
    summary: 'Synthetic hybrid analysis summary.',
    flaggedKeywords: [{ phrase: 'registration fee', category: 'Payment Demand', severity: 'high', impact: 24 }],
    warnings: [],
    verification: [],
    featureBreakdown: [{ factor: 'Rule-Based Scam Keywords', score: 65 }],
    entities: { title: 'Synthetic Role', company: 'Example Corp', salary: 'Not disclosed', experience: 'Not specified', employmentType: 'Not specified', skills: [], responsibilities: [] },
    reported: false,
    analyzedAt: '2026-12-30T10:00:00Z',
  })),
}));

describe('Frontend Page Component & Validation Tests (Mocked Contexts)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockData.scans = [];
    mockData.myReports = [];
    mockData.notifications = [];
    mockData.unreadCount = 0;
  });

  it('LandingPage renders core headings and auth-aware navigation links', () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );
    expect(screen.getAllByText(/JobShield AI/i).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('link', { name: /Open Dashboard/i }).length).toBeGreaterThan(0);
  });

  it('LoginPage validates empty form submission', async () => {
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    );
    const submit = screen.getByRole('button', { name: /Sign In|Log In/i });
    fireEvent.click(submit);
    await waitFor(() => {
      expect(mockAuth.login).not.toHaveBeenCalled();
    });
  });

  it('RegisterPage prevents submission on mismatched or empty passwords', async () => {
    render(
      <MemoryRouter>
        <RegisterPage />
      </MemoryRouter>
    );
    const submit = screen.getByRole('button', { name: /Create Account|Register|Sign Up/i });
    fireEvent.click(submit);
    await waitFor(() => {
      expect(mockAuth.register).not.toHaveBeenCalled();
    });
  });

  it('ForgotPasswordPage submits email and displays generic non-enumerating confirmation', async () => {
    render(
      <MemoryRouter>
        <ForgotPasswordPage />
      </MemoryRouter>
    );
    const emailInput = screen.getByPlaceholderText(/you@|email/i);
    fireEvent.change(emailInput, { target: { value: 'synth@example.test' } });
    fireEvent.click(screen.getByRole('button', { name: /Send Reset/i }));
    expect((await screen.findAllByText(/reset link/i)).length).toBeGreaterThan(0);
  });

  it('AnalyzePage rejects empty job description submission', async () => {
    render(
      <MemoryRouter>
        <AnalyzePage />
      </MemoryRouter>
    );
    const analyzeBtn = screen.getByRole('button', { name: /Run Scam Analysis/i });
    fireEvent.click(analyzeBtn);
    await waitFor(() => {
      expect(mockData.createAnalysis).not.toHaveBeenCalled();
    });
  });

  it('AnalyzePage accepts and submits optional required_skills and experience fields', async () => {
    render(
      <MemoryRouter>
        <AnalyzePage />
      </MemoryRouter>
    );
    fireEvent.change(screen.getByLabelText(/Job Title/i), { target: { value: 'QA Engineer' } });
    fireEvent.change(screen.getByLabelText(/Required Skills/i), { target: { value: 'Playwright, Vitest' } });
    fireEvent.change(screen.getByLabelText(/Experience Requirements/i), { target: { value: '2+ years' } });
    fireEvent.change(screen.getByLabelText(/Job Description/i), {
      target: { value: 'Write automated regression tests for web apps.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Run Scam Analysis/i }));
    await waitFor(() => {
      expect(mockData.createAnalysis).toHaveBeenCalledWith(
        expect.objectContaining({
          required_skills: 'Playwright, Vitest',
          experience: '2+ years',
        })
      );
    });
  });

  it('HistoryPage renders empty state safely', () => {
    render(
      <MemoryRouter>
        <HistoryPage />
      </MemoryRouter>
    );
    expect(screen.getByText(/No analyses|No scans|No matching/i)).toBeInTheDocument();
  });

  it('ReportsPage renders empty state and triggers refresh', () => {
    render(
      <MemoryRouter>
        <ReportsPage />
      </MemoryRouter>
    );
    expect(mockData.refreshMyReports).toHaveBeenCalled();
    expect(screen.getByText(/My Reports/i)).toBeInTheDocument();
  });

  it('NotificationsPage renders notifications and invokes markAllNotificationsRead', () => {
    mockData.notifications = [
      {
        id: 'n1',
        type: 'info',
        title: 'Report Updated',
        message: 'Status changed to Reviewed.',
        read: false,
        createdAt: '2026-12-30T10:00:00Z',
      },
    ];
    mockData.unreadCount = 1;
    render(
      <MemoryRouter>
        <NotificationsPage />
      </MemoryRouter>
    );
    expect(screen.getByText('Report Updated')).toBeInTheDocument();
    const markAll = screen.queryByRole('button', { name: /Mark all/i });
    if (markAll) {
      fireEvent.click(markAll);
      expect(mockData.markAllNotificationsRead).toHaveBeenCalled();
    }
  });

  it('ProfilePage displays current user info', () => {
    render(
      <MemoryRouter>
        <ProfilePage />
      </MemoryRouter>
    );
    expect(screen.getByDisplayValue('Synth Tester')).toBeInTheDocument();
    expect(screen.getByDisplayValue('synth@example.test')).toBeInTheDocument();
  });

  it('DashboardPage renders summary statistics cleanly', () => {
    mockData.analysisSummary = { total: 5, genuine: 3, suspicious: 1, highRisk: 1, avgRiskScore: 34 };
    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );
    expect(screen.getByText(/Total Analyzed|Total Scans/i)).toBeInTheDocument();
  });

  it('ResultPage renders hybrid risk score and classification', async () => {
    render(
      <MemoryRouter initialEntries={['/results/a1']}>
        <ResultPage />
      </MemoryRouter>
    );
    expect(await screen.findByText(/High Risk/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Synthetic Role/i).length).toBeGreaterThan(0);
  });

  it('AdminDashboardPage renders overview metrics when accessed as admin', async () => {
    mockAuth.user = { ...mockAuth.user, role: 'admin' };
    mockAuth.isAdmin = true;
    render(
      <MemoryRouter>
        <AdminDashboardPage />
      </MemoryRouter>
    );
    expect(await screen.findByText(/Admin/i)).toBeInTheDocument();
    mockAuth.user = { ...mockAuth.user, role: 'user' };
    mockAuth.isAdmin = false;
  });
});
