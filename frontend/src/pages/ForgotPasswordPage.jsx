import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Loader2,
  Mail,
  ShieldCheck,
} from 'lucide-react';
import BrandLogo from '../components/BrandLogo';
import { forgotPassword } from '../services/authService';

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [serverError, setServerError] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const validate = () => {
    const trimmed = email.trim();
    if (!trimmed) {
      setError('Email address is required.');
      return false;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      setError('Enter a valid email address.');
      return false;
    }
    setError('');
    return true;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (isSubmitting) return;
    setServerError('');
    setSuccessMessage('');
    if (!validate()) return;

    setIsSubmitting(true);
    try {
      const response = await forgotPassword(email.trim());
      setSuccessMessage(
        response?.message ||
          'If an account with that email exists, password reset instructions have been processed.'
      );
      setEmail('');
    } catch (err) {
      setServerError(
        err?.message || 'Unable to process password reset request. Please try again.'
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
            <span>Account Recovery</span>
          </div>
          <h1 className="text-3xl font-extrabold tracking-tight leading-tight">
            Recover access to your JobShield AI account securely.
          </h1>
          <p className="text-sm text-slate-300 leading-relaxed">
            Enter your registered email address and we will send a time-limited, single-use link to set a new password.
          </p>
          <ul className="space-y-3 pt-2 text-sm text-slate-200">
            {[
              'Cryptographically signed single-use reset link',
              'Hashed token storage with automatic expiration',
              'Zero account enumeration protection',
            ].map((item) => (
              <li key={item} className="flex items-center gap-2.5">
                <CheckCircle2 className="h-4 w-4 text-[#10B981] shrink-0" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="relative z-10 rounded-xl border border-white/10 bg-white/5 p-4 text-xs text-slate-300">
          <p className="font-semibold text-white">Privacy Protection</p>
          <p className="mt-1">
            For your security, we display the same confirmation message whether or not an email address is registered.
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
            Forgot your password?
          </h2>
          <p className="mt-1.5 text-sm text-[#475569]">
            No problem. Enter your email address and we’ll send you a reset link.
          </p>

          <form onSubmit={handleSubmit} className="mt-6 card p-6 space-y-4" noValidate>
            {successMessage && (
              <div className="flex items-start gap-2.5 rounded-lg border border-[#A7F3D0] bg-[#ECFDF5] px-4 py-3 text-xs font-medium text-[#047857] leading-relaxed">
                <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
                <span>{successMessage}</span>
              </div>
            )}

            {serverError && (
              <div className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#DC2626]">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{serverError}</span>
              </div>
            )}

            <div>
              <label htmlFor="forgot-email" className="label-text">
                Email Address
              </label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                <input
                  id="forgot-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setError('');
                    setServerError('');
                  }}
                  placeholder="you@example.com"
                  className={`input-field pl-10 ${
                    error ? 'border-[#EF4444] focus:border-[#EF4444] focus:ring-[#EF4444]/20' : ''
                  }`}
                />
              </div>
              {error && (
                <p className="mt-1.5 flex items-center gap-1 text-xs text-[#DC2626]">
                  <AlertCircle className="h-3.5 w-3.5" />
                  {error}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="btn-primary w-full !py-3 mt-1"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Sending Reset Link...</span>
                </>
              ) : (
                <>
                  <span>Send Reset Link</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </form>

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
