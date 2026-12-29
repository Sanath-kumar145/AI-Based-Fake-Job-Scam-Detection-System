import React, { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  ShieldCheck,
} from 'lucide-react';
import BrandLogo from '../components/BrandLogo';
import { resetPassword } from '../services/authService';

export default function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const token = (searchParams.get('token') || '').trim();

  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState({});
  const [serverError, setServerError] = useState('');
  const [resetComplete, setResetComplete] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const validate = () => {
    const next = {};
    if (!newPassword) {
      next.newPassword = 'New password is required.';
    } else if (newPassword.length < 8) {
      next.newPassword = 'New password must be at least 8 characters long.';
    } else if (newPassword.length > 128) {
      next.newPassword = 'New password must be at most 128 characters long.';
    } else if (!/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      next.newPassword = 'New password must contain at least one letter and one number.';
    }

    if (!confirmPassword) {
      next.confirmPassword = 'Please confirm your new password.';
    } else if (newPassword !== confirmPassword) {
      next.confirmPassword = 'Passwords do not match.';
    }

    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (isSubmitting || resetComplete) return;
    setServerError('');

    if (!token) {
      setServerError('This password reset link is invalid or missing a reset token.');
      return;
    }
    if (!validate()) return;

    setIsSubmitting(true);
    try {
      await resetPassword({
        token,
        new_password: newPassword,
      });
      setNewPassword('');
      setConfirmPassword('');
      setErrors({});
      setResetComplete(true);
    } catch (err) {
      setServerError(
        err?.message || 'Invalid or expired password reset token. Please request a new link.'
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen grid grid-cols-1 lg:grid-cols-12 bg-[#F8FAFC]">
      {/* Left Cybersecurity Panel */}
      <div className="hidden lg:flex lg:col-span-5 flex-col justify-between bg-[#0F172A] text-white p-10 relative overflow-hidden">
        <div className="pointer-events-none absolute -top-24 -right-24 h-80 w-80 rounded-full bg-[#4F46E5]/30 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 -left-24 h-80 w-80 rounded-full bg-[#10B981]/20 blur-3xl" />
        <div className="relative z-10">
          <Link to="/">
            <BrandLogo light />
          </Link>
        </div>
        <div className="relative z-10 space-y-6">
          <div className="inline-flex items-center gap-2 rounded-full bg-white/10 border border-white/15 px-3 py-1 text-xs font-semibold text-indigo-200">
            <ShieldCheck className="h-3.5 w-3.5" />
            <span>Password Reset</span>
          </div>
          <h1 className="text-3xl font-extrabold tracking-tight leading-tight">
            Choose a strong new password for your account.
          </h1>
          <p className="text-sm text-slate-300 leading-relaxed">
            Your reset link can only be used once and expires automatically to keep your JobShield AI account protected.
          </p>
          <ul className="space-y-3 pt-2 text-sm text-slate-200">
            {[
              'At least 8 characters long',
              'Contains both letters and numbers',
              'Sign in manually after resetting your password',
            ].map((item) => (
              <li key={item} className="flex items-center gap-2.5">
                <CheckCircle2 className="h-4 w-4 text-[#10B981] shrink-0" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="relative z-10 rounded-xl border border-white/10 bg-white/5 p-4 text-xs text-slate-300">
          <p className="font-semibold text-white">Security Reminder</p>
          <p className="mt-1">
            After resetting your password, the reset link is permanently invalidated and cannot be reused.
          </p>
        </div>
      </div>

      {/* Right Form Panel */}
      <div className="lg:col-span-7 flex flex-col justify-center items-center p-6 sm:p-10">
        <div className="w-full max-w-md">
          <div className="lg:hidden mb-8">
            <Link to="/">
              <BrandLogo />
            </Link>
          </div>

          <h2 className="text-2xl font-extrabold tracking-tight text-[#0F172A]">
            Reset your password
          </h2>
          <p className="mt-1.5 text-sm text-[#475569]">
            Enter and confirm a new password to complete account recovery.
          </p>

          <div className="mt-6 card p-6 space-y-4">
            {resetComplete ? (
              <div className="space-y-5 text-center py-2">
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-[#ECFDF5] border border-[#A7F3D0] text-[#10B981]">
                  <CheckCircle2 className="h-6 w-6" />
                </div>
                <div>
                  <h3 className="text-lg font-bold text-[#0F172A]">
                    Password reset successful
                  </h3>
                  <p className="mt-1.5 text-sm text-[#475569]">
                    Your password has been updated. Please sign in with your new password.
                  </p>
                </div>
                <Link to="/login" className="btn-primary w-full !py-3">
                  <span>Go to Sign In</span>
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            ) : !token ? (
              <div className="space-y-4">
                <div className="flex items-start gap-2.5 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#DC2626] leading-relaxed">
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>
                    Missing or invalid password reset link. Please request a new password reset email.
                  </span>
                </div>
                <Link to="/forgot-password" className="btn-primary w-full !py-3">
                  <span>Request New Reset Link</span>
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="space-y-4" noValidate>
                {serverError && (
                  <div className="space-y-2">
                    <div className="flex items-start gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#DC2626] leading-relaxed">
                      <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                      <span>{serverError}</span>
                    </div>
                    <p className="text-xs text-[#475569]">
                      Need a fresh link?{' '}
                      <Link
                        to="/forgot-password"
                        className="font-semibold text-[#4F46E5] hover:underline"
                      >
                        Request a new password reset
                      </Link>
                    </p>
                  </div>
                )}

                <div>
                  <label htmlFor="reset-new-password" className="label-text">
                    New Password
                  </label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                    <input
                      id="reset-new-password"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="new-password"
                      value={newPassword}
                      onChange={(e) => {
                        setNewPassword(e.target.value);
                        setErrors((prev) => ({ ...prev, newPassword: '' }));
                        setServerError('');
                      }}
                      placeholder="Min. 8 characters"
                      className={`input-field pl-10 pr-10 ${
                        errors.newPassword
                          ? 'border-[#EF4444] focus:border-[#EF4444] focus:ring-[#EF4444]/20'
                          : ''
                      }`}
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((v) => !v)}
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-[#94A3B8] hover:text-[#475569]"
                      aria-label="Toggle password visibility"
                    >
                      {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                  {errors.newPassword && (
                    <p className="mt-1.5 flex items-center gap-1 text-xs text-[#DC2626]">
                      <AlertCircle className="h-3.5 w-3.5" />
                      {errors.newPassword}
                    </p>
                  )}
                </div>

                <div>
                  <label htmlFor="reset-confirm-password" className="label-text">
                    Confirm New Password
                  </label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                    <input
                      id="reset-confirm-password"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="new-password"
                      value={confirmPassword}
                      onChange={(e) => {
                        setConfirmPassword(e.target.value);
                        setErrors((prev) => ({ ...prev, confirmPassword: '' }));
                        setServerError('');
                      }}
                      placeholder="Repeat new password"
                      className={`input-field pl-10 ${
                        errors.confirmPassword
                          ? 'border-[#EF4444] focus:border-[#EF4444] focus:ring-[#EF4444]/20'
                          : ''
                      }`}
                    />
                  </div>
                  {errors.confirmPassword && (
                    <p className="mt-1.5 flex items-center gap-1 text-xs text-[#DC2626]">
                      <AlertCircle className="h-3.5 w-3.5" />
                      {errors.confirmPassword}
                    </p>
                  )}
                </div>

                <p className="text-[11px] text-[#64748B]">
                  Use at least 8 characters including both letters and numbers.
                </p>

                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="btn-primary w-full !py-3 mt-1"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      <span>Resetting Password...</span>
                    </>
                  ) : (
                    <>
                      <span>Reset Password</span>
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </button>
              </form>
            )}
          </div>

          <p className="mt-6 text-center text-sm text-[#475569]">
            <Link
              to="/login"
              className="inline-flex items-center gap-1.5 font-semibold text-[#4F46E5] hover:underline"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to Sign In
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
