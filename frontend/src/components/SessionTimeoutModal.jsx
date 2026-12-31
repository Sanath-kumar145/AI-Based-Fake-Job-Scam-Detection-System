import React from 'react';
import { Clock, Loader2, LogOut, ShieldCheck } from 'lucide-react';

function formatCountdown(totalSeconds) {
  const clamped = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

/**
 * Displays a warning two minutes before inactivity (or absolute) session expiration.
 */
export default function SessionTimeoutModal({
  isOpen,
  secondsRemaining,
  isAbsoluteLimit,
  busy,
  error,
  onStaySignedIn,
  onSignOut,
}) {
  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-900/60 backdrop-blur-xs p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="session-timeout-title"
    >
      <div className="w-full max-w-md rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-2xl space-y-4">
        <div className="flex items-start gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]">
            <Clock className="h-5 w-5" />
          </div>
          <div>
            <h2
              id="session-timeout-title"
              className="text-base font-bold text-[#0F172A]"
            >
              {isAbsoluteLimit
                ? 'Session Approaching Maximum Duration'
                : 'Your Session Is About to Expire'}
            </h2>
            <p className="mt-1 text-xs text-[#475569] leading-relaxed">
              {isAbsoluteLimit
                ? 'For your security, sessions cannot exceed the maximum 8-hour lifetime. Please save your work and sign in again.'
                : 'You have been inactive for a while. Stay signed in to verify and extend your active session, or sign out now.'}
            </p>
          </div>
        </div>

        <div className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 flex items-center justify-between">
          <span className="text-xs font-semibold text-[#64748B]">
            Time remaining
          </span>
          <span className="font-mono text-xl font-extrabold text-[#B45309] tabular-nums">
            {formatCountdown(secondsRemaining)}
          </span>
        </div>

        {error && (
          <p className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs font-medium text-[#DC2626]">
            {error}
          </p>
        )}

        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 pt-1">
          <button
            type="button"
            disabled={busy}
            onClick={onSignOut}
            className="btn-secondary !py-2"
          >
            <LogOut className="h-4 w-4" />
            <span>Sign Out</span>
          </button>
          {!isAbsoluteLimit && (
            <button
              type="button"
              disabled={busy}
              onClick={onStaySignedIn}
              className="btn-primary !py-2"
            >
              {busy ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Verifying...</span>
                </>
              ) : (
                <>
                  <ShieldCheck className="h-4 w-4" />
                  <span>Stay Signed In</span>
                </>
              )}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
