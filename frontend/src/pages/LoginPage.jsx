import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  ShieldCheck,
} from 'lucide-react';
import BrandLogo from '../components/BrandLogo';
import GoogleSignInButton from '../components/GoogleSignInButton';
import { useAuth } from '../context/AuthContext';
import { getSafeRedirectPath } from '../utils/safeRedirect';

export default function LoginPage() {
  const { login, googleLogin, sessionNotice, clearSessionNotice } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState(location.state?.registeredEmail || '');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState({});
  const [serverError, setServerError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isGoogleSubmitting, setIsGoogleSubmitting] = useState(false);

  const infoMessage = location.state?.registeredMessage || '';
  const isBusy = isSubmitting || isGoogleSubmitting;

  const redirectAfterAuth = (authenticatedUser) => {
    const intendedPath = location.state?.from;
    const analyzePrefill = location.state?.analyzePrefill;
    const analyzeMode = location.state?.analyzeMode;

    if (authenticatedUser.role === 'admin') {
      navigate('/admin', { replace: true });
    } else if (intendedPath === '/analyze') {
      navigate('/analyze', {
        replace: true,
        state: { mode: analyzeMode, prefill: analyzePrefill },
      });
    } else if (intendedPath) {
      navigate(getSafeRedirectPath(intendedPath), { replace: true });
    } else {
      navigate('/dashboard', { replace: true });
    }
  };

  const validate = () => {
    const next = {};
    if (!email.trim()) next.email = 'Email address is required.';
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      next.email = 'Enter a valid email address.';
    }
    if (!password) next.password = 'Password is required.';
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (isBusy) return;
    setServerError('');
    if (!validate()) return;

    setIsSubmitting(true);
    try {
      const authenticatedUser = await login({
        email: email.trim(),
        password,
      });
      if (!authenticatedUser) return;
      redirectAfterAuth(authenticatedUser);
    } catch (err) {
      setServerError(err?.message || 'Unable to sign in. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleGoogleCredential = async (idToken) => {
    if (isBusy) return;
    setServerError('');
    setIsGoogleSubmitting(true);
    try {
      const authenticatedUser = await googleLogin(idToken);
      if (!authenticatedUser) return;
      redirectAfterAuth(authenticatedUser);
    } catch (err) {
      setServerError(err?.message || 'Unable to sign in with Google. Please try again.');
    } finally {
      setIsGoogleSubmitting(false);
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
            <span>Protected by JobShield AI</span>
          </div>
          <h1 className="text-3xl font-extrabold tracking-tight leading-tight">
            Stay one step ahead of fake job postings &amp; phishing recruiters.
          </h1>
          <p className="text-sm text-slate-300 leading-relaxed">
            Scan offers in real time, inspect flagged keywords, verify employer domains, and review threat analytics inside one unified security dashboard.
          </p>
          <ul className="space-y-3 pt-2 text-sm text-slate-200">
            {[
              'Real-time NLP risk scoring from 0 to 100',
              'SSL, TLD, shortener & corporate email checks',
              'Secure JWT authentication & role-based access',
            ].map((item) => (
              <li key={item} className="flex items-center gap-2.5">
                <CheckCircle2 className="h-4 w-4 text-[#10B981] shrink-0" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="relative z-10 rounded-xl border border-white/10 bg-white/5 p-4 text-xs text-slate-300">
          <p className="font-semibold text-white">Security Notice</p>
          <p className="mt-1">
            Access levels are verified exclusively by the backend server using your authenticated account credentials.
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
            Sign in to your account
          </h2>
          <p className="mt-1.5 text-sm text-[#475569]">
            Access your job scan history, alerts, and detection console.
          </p>

          {sessionNotice && !infoMessage && (
            <div className="mt-5 flex items-center gap-2 rounded-lg border border-[#FDE68A] bg-[#FFFBEB] px-4 py-3 text-sm font-medium text-[#B45309]">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{sessionNotice}</span>
            </div>
          )}

          {infoMessage && (
            <div className="mt-5 flex items-center gap-2 rounded-lg border border-[#A7F3D0] bg-[#ECFDF5] px-4 py-3 text-sm font-medium text-[#047857]">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{infoMessage}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-6 card p-6 space-y-4" noValidate>
            {serverError && (
              <div className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#DC2626]">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{serverError}</span>
              </div>
            )}

            <div>
              <label htmlFor="login-email" className="label-text">
                Email Address
              </label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                <input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setErrors((prev) => ({ ...prev, email: '' }));
                    setServerError('');
                    if (sessionNotice) clearSessionNotice();
                  }}
                  placeholder="you@example.com"
                  className={`input-field pl-10 ${errors.email ? 'border-[#EF4444] focus:border-[#EF4444] focus:ring-[#EF4444]/20' : ''}`}
                />
              </div>
              {errors.email && (
                <p className="mt-1.5 flex items-center gap-1 text-xs text-[#DC2626]">
                  <AlertCircle className="h-3.5 w-3.5" />
                  {errors.email}
                </p>
              )}
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label htmlFor="login-password" className="label-text !mb-0">
                  Password
                </label>
                <Link
                  to="/forgot-password"
                  className="text-xs font-semibold text-[#4F46E5] hover:underline"
                >
                  Forgot password?
                </Link>
              </div>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    setErrors((prev) => ({ ...prev, password: '' }));
                    setServerError('');
                  }}
                  placeholder="••••••••"
                  className={`input-field pl-10 pr-10 ${errors.password ? 'border-[#EF4444] focus:border-[#EF4444] focus:ring-[#EF4444]/20' : ''}`}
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
              {errors.password && (
                <p className="mt-1.5 flex items-center gap-1 text-xs text-[#DC2626]">
                  <AlertCircle className="h-3.5 w-3.5" />
                  {errors.password}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={isBusy}
              className="btn-primary w-full !py-3 mt-2"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Signing In...</span>
                </>
              ) : (
                <>
                  <span>Sign In</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>

            <div className="relative py-1">
              <div className="absolute inset-0 flex items-center" aria-hidden="true">
                <div className="w-full border-t border-[#E2E8F0]" />
              </div>
              <div className="relative flex justify-center text-xs">
                <span className="bg-white px-2.5 text-[#64748B] font-medium">
                  or continue with
                </span>
              </div>
            </div>

            <GoogleSignInButton
              context="signin"
              disabled={isSubmitting}
              loading={isGoogleSubmitting}
              onCredential={handleGoogleCredential}
              onError={(msg) => setServerError(msg)}
            />
          </form>

          <p className="mt-6 text-center text-sm text-[#475569]">
            Don’t have an account?{' '}
            <Link to="/register" className="font-semibold text-[#4F46E5] hover:underline">
              Create an account
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
