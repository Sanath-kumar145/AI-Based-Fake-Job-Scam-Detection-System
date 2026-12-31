import React, { Component, Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { DataProvider } from './context/DataContext';
import AppLayout from './components/AppLayout';
import ProtectedRoute from './components/ProtectedRoute';

// Route-level lazy loading keeps heavy page dependencies (Recharts, Firebase Auth)
// out of the initial entry bundle while preserving all routes and auth providers.
const LandingPage = lazy(() => import('./pages/LandingPage'));
const LoginPage = lazy(() => import('./pages/LoginPage'));
const RegisterPage = lazy(() => import('./pages/RegisterPage'));
const ForgotPasswordPage = lazy(() => import('./pages/ForgotPasswordPage'));
const ResetPasswordPage = lazy(() => import('./pages/ResetPasswordPage'));
const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const AnalyzePage = lazy(() => import('./pages/AnalyzePage'));
const ResultPage = lazy(() => import('./pages/ResultPage'));
const HistoryPage = lazy(() => import('./pages/HistoryPage'));
const ReportsPage = lazy(() => import('./pages/ReportsPage'));
const NotificationsPage = lazy(() => import('./pages/NotificationsPage'));
const ProfilePage = lazy(() => import('./pages/ProfilePage'));
const AdminDashboardPage = lazy(() => import('./pages/AdminDashboardPage'));

function PageLoadingFallback() {
  return (
    <div
      className="flex min-h-[50vh] items-center justify-center p-6"
      role="status"
      aria-live="polite"
    >
      <div className="flex flex-col items-center gap-3 text-slate-600">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-indigo-600 border-t-transparent" />
        <span className="text-sm font-medium">Loading page…</span>
      </div>
    </div>
  );
}

class RouteErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  handleReload = () => {
    window.location.reload();
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-[60vh] items-center justify-center p-6">
          <div className="max-w-md rounded-xl border border-slate-200 bg-white p-6 text-center shadow-sm">
            <h2 className="text-lg font-semibold text-slate-900">
              Unable to load this page
            </h2>
            <p className="mt-2 text-sm text-slate-600">
              A network or loading error occurred while fetching this view. Please reload and try again.
            </p>
            <button
              type="button"
              onClick={this.handleReload}
              className="mt-4 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
            >
              Reload Page
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function WithLayout({ children, requireAdmin = false }) {
  return (
    <ProtectedRoute requireAdmin={requireAdmin}>
      <AppLayout>
        <Suspense fallback={<PageLoadingFallback />}>{children}</Suspense>
      </AppLayout>
    </ProtectedRoute>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <DataProvider>
        <BrowserRouter>
          <RouteErrorBoundary>
            <Suspense fallback={<PageLoadingFallback />}>
              <Routes>
                {/* Public routes */}
                <Route path="/" element={<LandingPage />} />
                <Route path="/login" element={<LoginPage />} />
                <Route path="/register" element={<RegisterPage />} />
                <Route path="/forgot-password" element={<ForgotPasswordPage />} />
                <Route path="/reset-password" element={<ResetPasswordPage />} />

                {/* Authenticated user workspace routes */}
                <Route
                  path="/dashboard"
                  element={
                    <WithLayout>
                      <DashboardPage />
                    </WithLayout>
                  }
                />
                <Route
                  path="/analyze"
                  element={
                    <WithLayout>
                      <AnalyzePage />
                    </WithLayout>
                  }
                />
                <Route
                  path="/results/:id"
                  element={
                    <WithLayout>
                      <ResultPage />
                    </WithLayout>
                  }
                />
                <Route
                  path="/history"
                  element={
                    <WithLayout>
                      <HistoryPage />
                    </WithLayout>
                  }
                />
                <Route
                  path="/reports"
                  element={
                    <WithLayout>
                      <ReportsPage />
                    </WithLayout>
                  }
                />
                <Route
                  path="/notifications"
                  element={
                    <WithLayout>
                      <NotificationsPage />
                    </WithLayout>
                  }
                />
                <Route
                  path="/profile"
                  element={
                    <WithLayout>
                      <ProfilePage />
                    </WithLayout>
                  }
                />

                {/* Role-guarded Admin Console */}
                <Route
                  path="/admin"
                  element={
                    <WithLayout requireAdmin>
                      <AdminDashboardPage />
                    </WithLayout>
                  }
                />

                {/* Fallback */}
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Suspense>
          </RouteErrorBoundary>
        </BrowserRouter>
      </DataProvider>
    </AuthProvider>
  );
}
