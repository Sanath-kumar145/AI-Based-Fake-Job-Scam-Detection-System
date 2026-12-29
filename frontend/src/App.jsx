import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { DataProvider } from './context/DataContext';
import AppLayout from './components/AppLayout';
import ProtectedRoute from './components/ProtectedRoute';

import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import ForgotPasswordPage from './pages/ForgotPasswordPage';
import ResetPasswordPage from './pages/ResetPasswordPage';
import DashboardPage from './pages/DashboardPage';
import AnalyzePage from './pages/AnalyzePage';
import ResultPage from './pages/ResultPage';
import HistoryPage from './pages/HistoryPage';
import NotificationsPage from './pages/NotificationsPage';
import ProfilePage from './pages/ProfilePage';
import AdminDashboardPage from './pages/AdminDashboardPage';

function WithLayout({ children, requireAdmin = false }) {
  return (
    <ProtectedRoute requireAdmin={requireAdmin}>
      <AppLayout>{children}</AppLayout>
    </ProtectedRoute>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <DataProvider>
        <BrowserRouter>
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
        </BrowserRouter>
      </DataProvider>
    </AuthProvider>
  );
}
