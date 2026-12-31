import React, { useEffect, useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { ArrowLeft, Loader2, ShieldAlert } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { checkAdminAccess } from '../services/userService';

export default function ProtectedRoute({ children, requireAdmin = false }) {
  const { user, loading, isAuthenticated, isAdmin } = useAuth();
  const location = useLocation();
  const userId = user?.id || null;
  const [adminCheck, setAdminCheck] = useState({
    status: requireAdmin ? 'checking' : 'allowed',
    userId: null,
  });

  // Authoritative server-side verification for admin-only routes.
  // Keyed to userId so switching accounts can never flash stale admin UI.
  useEffect(() => {
    let active = true;
    if (!requireAdmin || loading || !isAuthenticated || !userId) {
      return undefined;
    }
    if (!isAdmin) {
      setAdminCheck({ status: 'denied', userId });
      return undefined;
    }

    setAdminCheck({ status: 'checking', userId });
    (async () => {
      try {
        await checkAdminAccess();
        if (active) setAdminCheck({ status: 'allowed', userId });
      } catch {
        if (active) setAdminCheck({ status: 'denied', userId });
      }
    })();

    return () => {
      active = false;
    };
  }, [requireAdmin, loading, isAuthenticated, isAdmin, userId]);

  const isCheckingAdmin =
    requireAdmin &&
    isAuthenticated &&
    isAdmin &&
    (adminCheck.userId !== userId || adminCheck.status === 'checking');

  if (loading || isCheckingAdmin) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center bg-[#F8FAFC] gap-3">
        <Loader2 className="h-8 w-8 animate-spin text-[#4F46E5]" />
        <p className="text-sm font-medium text-[#475569]">Verifying session...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <Navigate
        to="/login"
        state={{
          from: location.pathname,
          analyzeMode: location.state?.mode,
          analyzePrefill: location.state?.prefill,
        }}
        replace
      />
    );
  }

  if (
    requireAdmin &&
    (!isAdmin || adminCheck.userId !== userId || adminCheck.status === 'denied')
  ) {
    return (
      <div className="min-h-[65vh] flex items-center justify-center p-6">
        <div className="card max-w-md w-full p-8 text-center">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-[#FEF2F2] text-[#EF4444] border border-[#FECACA]">
            <ShieldAlert className="h-7 w-7" />
          </div>
          <h2 className="mt-4 text-xl font-bold text-[#0F172A]">
            Admin Access Required
          </h2>
          <p className="mt-2 text-sm text-[#475569]">
            You are currently signed in as{' '}
            <span className="font-semibold text-[#0F172A]">
              {user?.full_name || user?.name}
            </span>{' '}
            with the{' '}
            <span className="font-semibold uppercase text-xs px-2 py-0.5 rounded bg-[#F1F5F9] text-[#475569]">
              {user?.role || 'user'}
            </span>{' '}
            role. The Admin Console is restricted to authorized administrators.
          </p>
          <div className="mt-6 flex justify-center">
            <Link to="/dashboard" className="btn-secondary">
              <ArrowLeft className="h-4 w-4" />
              Back to Dashboard
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return children;
}
