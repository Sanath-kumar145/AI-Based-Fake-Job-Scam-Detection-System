import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  Phone,
  ShieldCheck,
  User,
} from 'lucide-react';
import BrandLogo from '../components/BrandLogo';
import GoogleSignInButton from '../components/GoogleSignInButton';
import { useAuth } from '../context/AuthContext';

const PHONE_ALLOWED_REGEX = /^\+?[\d\s\-()]{7,20}$/;

export default function RegisterPage() {
  const { register, googleLogin } = useAuth();
  const navigate = useNavigate();

  const [form, setForm] = useState({
    name: '',
    email: '',
    phone: '',
    password: '',
    confirmPassword: '',
  });
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState({});
  const [serverError, setServerError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isGoogleSubmitting, setIsGoogleSubmitting] = useState(false);
  const isBusy = isSubmitting || isGoogleSubmitting;

  const updateField = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setErrors((prev) => ({ ...prev, [key]: '' }));
    setServerError('');
  };

  const validate = () => {
    const next = {};
    const trimmedName = form.name.trim();
    const trimmedEmail = form.email.trim();
    const trimmedPhone = form.phone.trim();

    if (!trimmedName) next.name = 'Full name is required.';
    else if (trimmedName.length < 2 || trimmedName.length > 120) {
      next.name = 'Full name must be between 2 and 120 characters.';
    }

    if (!trimmedEmail) next.email = 'Email address is required.';
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      next.email = 'Enter a valid email address.';
    }

    if (!trimmedPhone) {
      next.phone = 'Phone number is required.';
    } else if (!PHONE_ALLOWED_REGEX.test(trimmedPhone)) {
      next.phone = 'Please provide a valid phone number.';
    } else {
      const digitsOnly = trimmedPhone.replace(/\D/g, '');
      if (digitsOnly.length < 7 || digitsOnly.length > 15) {
        next.phone = 'Phone number must contain between 7 and 15 digits.';
      }
    }

    if (!form.password) next.password = 'Password is required.';
    else if (form.password.length < 8) {
      next.password = 'Password must be at least 8 characters long.';
    } else if (form.password.length > 128) {
      next.password = 'Password must be at most 128 characters long.';
    } else if (!/[A-Za-z]/.test(form.password) || !/\d/.test(form.password)) {
      next.password = 'Password must contain at least one letter and one number.';
    }

    if (form.password !== form.confirmPassword) {
      next.confirmPassword = 'Passwords do not match.';
    }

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
      await register({
        full_name: form.name.trim(),
        email: form.email.trim(),
        phone: form.phone.trim(),
        password: form.password,
      });
      navigate('/login', {
        replace: true,
        state: {
          registeredEmail: form.email.trim(),
          registeredMessage: 'Account created successfully! Please sign in to continue.',
        },
      });
    } catch (err) {
      setServerError(err?.message || 'Unable to create account. Please try again.');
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
      navigate(authenticatedUser.role === 'admin' ? '/admin' : '/dashboard', {
        replace: true,
      });
    } catch (err) {
      setServerError(err?.message || 'Unable to continue with Google. Please try again.');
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
            <span>Free Career Safety Workspace</span>
          </div>
          <h1 className="text-3xl font-extrabold tracking-tight leading-tight">
            Create your JobShield AI account in seconds.
          </h1>
          <p className="text-sm text-slate-300 leading-relaxed">
            Protect yourself from fake job postings, receive risk alerts on suspicious listings, and report confirmed scams to keep job seekers safe.
          </p>
          <ul className="space-y-3 text-sm text-slate-200">
            {[
              'Secure password hashing & JWT sessions',
              'Structured red-flag & entity extraction reports',
              'Role-protected user and admin workspace',
            ].map((item) => (
              <li key={item} className="flex items-center gap-2.5">
                <CheckCircle2 className="h-4 w-4 text-[#10B981] shrink-0" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="relative z-10 text-xs text-slate-400">
          New accounts are created with the standard Member role by default.
        </div>
      </div>

      {/* Right Form */}
      <div className="lg:col-span-7 flex flex-col justify-center items-center p-6 sm:p-10">
        <div className="w-full max-w-md">
          <div className="lg:hidden mb-8">
            <Link to="/">
              <BrandLogo />
            </Link>
          </div>

          <h2 className="text-2xl font-extrabold tracking-tight text-[#0F172A]">
            Create your account
          </h2>
          <p className="mt-1.5 text-sm text-[#475569]">
            Register with your details to start verifying job offers.
          </p>

          <form onSubmit={handleSubmit} className="mt-6 card p-6 space-y-4" noValidate>
            {serverError && (
              <div className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#DC2626]">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{serverError}</span>
              </div>
            )}

            <div>
              <label htmlFor="reg-name" className="label-text">Full Name</label>
              <div className="relative">
                <User className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                <input
                  id="reg-name"
                  type="text"
                  autoComplete="name"
                  value={form.name}
                  onChange={(e) => updateField('name', e.target.value)}
                  placeholder="Alex Johnson"
                  className={`input-field pl-10 ${errors.name ? 'border-[#EF4444]' : ''}`}
                />
              </div>
              {errors.name && (
                <p className="mt-1 flex items-center gap-1 text-xs text-[#DC2626]">
                  <AlertCircle className="h-3.5 w-3.5" />
                  {errors.name}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="reg-email" className="label-text">Email Address</label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                <input
                  id="reg-email"
                  type="email"
                  autoComplete="email"
                  value={form.email}
                  onChange={(e) => updateField('email', e.target.value)}
                  placeholder="alex@example.com"
                  className={`input-field pl-10 ${errors.email ? 'border-[#EF4444]' : ''}`}
                />
              </div>
              {errors.email && (
                <p className="mt-1 flex items-center gap-1 text-xs text-[#DC2626]">
                  <AlertCircle className="h-3.5 w-3.5" />
                  {errors.email}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="reg-phone" className="label-text">Phone Number</label>
              <div className="relative">
                <Phone className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                <input
                  id="reg-phone"
                  type="tel"
                  autoComplete="tel"
                  value={form.phone}
                  onChange={(e) => updateField('phone', e.target.value)}
                  placeholder="9876543210"
                  className={`input-field pl-10 ${errors.phone ? 'border-[#EF4444]' : ''}`}
                />
              </div>
              {errors.phone && (
                <p className="mt-1 flex items-center gap-1 text-xs text-[#DC2626]">
                  <AlertCircle className="h-3.5 w-3.5" />
                  {errors.phone}
                </p>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="reg-password" className="label-text">Password</label>
                <div className="relative">
                  <Lock className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                  <input
                    id="reg-password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    value={form.password}
                    onChange={(e) => updateField('password', e.target.value)}
                    placeholder="Min. 8 chars"
                    className={`input-field pl-10 pr-9 ${errors.password ? 'border-[#EF4444]' : ''}`}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#94A3B8] hover:text-[#475569]"
                    aria-label="Toggle password"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
                {errors.password && (
                  <p className="mt-1 text-xs text-[#DC2626]">{errors.password}</p>
                )}
              </div>

              <div>
                <label htmlFor="reg-confirm" className="label-text">Confirm</label>
                <input
                  id="reg-confirm"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  value={form.confirmPassword}
                  onChange={(e) => updateField('confirmPassword', e.target.value)}
                  placeholder="Repeat"
                  className={`input-field ${errors.confirmPassword ? 'border-[#EF4444]' : ''}`}
                />
                {errors.confirmPassword && (
                  <p className="mt-1 text-xs text-[#DC2626]">{errors.confirmPassword}</p>
                )}
              </div>
            </div>

            <p className="text-[11px] text-[#64748B]">
              Use at least 8 characters including both letters and numbers.
            </p>

            <button
              type="submit"
              disabled={isBusy}
              className="btn-primary w-full !py-3 mt-1"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Creating Account...</span>
                </>
              ) : (
                <>
                  <span>Create Account</span>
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
              context="signup"
              disabled={isSubmitting}
              loading={isGoogleSubmitting}
              onCredential={handleGoogleCredential}
              onError={(msg) => setServerError(msg)}
            />
          </form>

          <p className="mt-6 text-center text-sm text-[#475569]">
            Already have an account?{' '}
            <Link to="/login" className="font-semibold text-[#4F46E5] hover:underline">
              Sign in
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
