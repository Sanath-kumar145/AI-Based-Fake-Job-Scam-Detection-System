import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  BrainCircuit,
  CheckCircle2,
  ClipboardPaste,
  FileSearch,
  Globe,
  Link2,
  Lock,
  Menu,
  ScanSearch,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react';
import BrandLogo from '../components/BrandLogo';
import { useAuth } from '../context/AuthContext';

export default function LandingPage() {
  const { isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const [quickInput, setQuickInput] = useState('');
  const [mobileMenu, setMobileMenu] = useState(false);

  const handleQuickAnalyze = (e) => {
    e.preventDefault();
    const value = quickInput.trim();
    const isUrl = /^https?:\/\//i.test(value) || /\.[a-z]{2,}\//i.test(value);
    const mode = isUrl ? 'url' : 'text';

    if (!isAuthenticated) {
      navigate('/login', {
        state: {
          from: '/analyze',
          analyzeMode: mode,
          analyzePrefill: value,
        },
      });
      return;
    }

    navigate('/analyze', {
      state: {
        mode,
        prefill: value,
      },
    });
  };

  const steps = [
    {
      num: '01',
      title: 'Paste Job Details or URL',
      desc: 'Drop in the full job description, recruiter email, salary promise, or direct listing URL from any job board or chat app.',
      icon: ClipboardPaste,
    },
    {
      num: '02',
      title: 'AI & Domain Verification',
      desc: 'Our NLP engine inspects scam keywords, checks SSL/HTTPS encryption, flags suspicious TLDs or shorteners, and detects salary anomalies.',
      icon: BrainCircuit,
    },
    {
      num: '03',
      title: 'Actionable Risk Report',
      desc: 'Receive a 0–100 fraud risk score, highlighted red flags, extracted job entities, and one-click options to report or export.',
      icon: FileSearch,
    },
  ];

  const features = [
    {
      title: 'NLP Scam Phrase Detection',
      desc: 'Automatically highlights high-risk triggers like "registration fee", "advance payment", "guaranteed employment", and off-platform Telegram redirects.',
      icon: Sparkles,
    },
    {
      title: 'Company & Link Verification',
      desc: 'Validates HTTPS status, compares recruiter email against corporate domains, and catches URL shorteners or newly registered abuse TLDs.',
      icon: Globe,
    },
    {
      title: 'Salary Anomaly Modeling',
      desc: 'Benchmarks offered hourly or weekly compensation against role seniority to surface unrealistic "too good to be true" offers.',
      icon: ShieldAlert,
    },
    {
      title: 'Entity Extraction Panel',
      desc: 'Parses job title, compensation, experience level, key skills, and core responsibilities into a structured summary view.',
      icon: ScanSearch,
    },
    {
      title: 'Instant Community Reporting',
      desc: 'Flag confirmed scams directly from your analysis report to alert the Trust & Safety team and strengthen detection models.',
      icon: Lock,
    },
    {
      title: 'Admin Threat Intelligence',
      desc: 'Dedicated role-guarded console with daily scam trends, keyword frequency analytics, report queues, and ML confusion matrix metrics.',
      icon: ShieldCheck,
    },
  ];

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-col">
      {/* Top Navbar */}
      <header className="sticky top-0 z-40 border-b border-[#E2E8F0]/80 bg-white/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <Link to="/">
            <BrandLogo />
          </Link>

          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-[#475569]">
            <a href="#how-it-works" className="hover:text-[#0F172A] transition-colors">
              How It Works
            </a>
            <a href="#features" className="hover:text-[#0F172A] transition-colors">
              Features
            </a>
            <a href="#risk-tiers" className="hover:text-[#0F172A] transition-colors">
              Risk Scoring
            </a>
          </nav>

          <div className="hidden md:flex items-center gap-3">
            {isAuthenticated ? (
              <Link to="/dashboard" className="btn-primary !py-2">
                Open Dashboard
                <ArrowRight className="h-4 w-4" />
              </Link>
            ) : (
              <>
                <Link to="/login" className="btn-secondary !py-2">
                  Sign In
                </Link>
                <Link to="/register" className="btn-primary !py-2">
                  Get Started
                </Link>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={() => setMobileMenu((v) => !v)}
            className="md:hidden rounded-lg border border-[#E2E8F0] p-2 text-[#475569]"
            aria-label="Toggle menu"
          >
            {mobileMenu ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>

        {mobileMenu && (
          <div className="md:hidden border-t border-[#E2E8F0] bg-white px-4 py-4 space-y-3">
            <a
              href="#how-it-works"
              onClick={() => setMobileMenu(false)}
              className="block py-1.5 text-sm font-medium text-[#475569]"
            >
              How It Works
            </a>
            <a
              href="#features"
              onClick={() => setMobileMenu(false)}
              className="block py-1.5 text-sm font-medium text-[#475569]"
            >
              Features
            </a>
            <a
              href="#risk-tiers"
              onClick={() => setMobileMenu(false)}
              className="block py-1.5 text-sm font-medium text-[#475569]"
            >
              Risk Scoring
            </a>
            <div className="pt-2 flex flex-col gap-2">
              {isAuthenticated ? (
                <Link to="/dashboard" className="btn-primary w-full">
                  Open Dashboard
                </Link>
              ) : (
                <>
                  <Link to="/login" className="btn-secondary w-full">
                    Sign In
                  </Link>
                  <Link to="/register" className="btn-primary w-full">
                    Get Started
                  </Link>
                </>
              )}
            </div>
          </div>
        )}
      </header>

      {/* Hero Section */}
      <section className="relative overflow-hidden border-b border-[#E2E8F0] bg-white">
        <div
          className="pointer-events-none absolute inset-0 opacity-[0.35]"
          style={{
            backgroundImage:
              'radial-gradient(#C7D2FE 1px, transparent 1px)',
            backgroundSize: '24px 24px',
          }}
        />
        <div className="pointer-events-none absolute -top-24 right-0 h-96 w-96 rounded-full bg-[#4F46E5]/10 blur-3xl" />
        <div className="pointer-events-none absolute bottom-0 left-0 h-72 w-72 rounded-full bg-[#10B981]/10 blur-3xl" />

        <div className="relative mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-16 sm:py-24">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 items-center">
            <div className="lg:col-span-7">
              <div className="inline-flex items-center gap-2 rounded-full border border-[#C7D2FE] bg-[#EEF2FF] px-3.5 py-1.5 text-xs font-semibold text-[#4F46E5]">
                <ShieldCheck className="h-3.5 w-3.5" />
                <span>AI-Based Fake Job Scam Detection System</span>
              </div>

              <h1 className="mt-5 text-4xl sm:text-5xl lg:text-[56px] font-extrabold tracking-tight text-[#0F172A] leading-[1.08]">
                Verify every job offer before you{' '}
                <span className="text-[#4F46E5]">apply or pay.</span>
              </h1>

              <p className="mt-5 text-base sm:text-lg text-[#475569] leading-relaxed max-w-2xl">
                JobShield AI analyzes job descriptions, recruiter email domains,
                application URLs, and compensation patterns in seconds to expose
                recruitment scams, advance-fee traps, and fake listings.
              </p>

              {/* Quick Preview Input */}
              <form
                onSubmit={handleQuickAnalyze}
                className="mt-8 rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 shadow-card max-w-2xl"
              >
                <div className="flex flex-col sm:flex-row gap-2">
                  <div className="relative flex-1">
                    <Link2 className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                    <input
                      type="text"
                      value={quickInput}
                      onChange={(e) => setQuickInput(e.target.value)}
                      placeholder="Paste a suspicious job URL or snippet (e.g. bit.ly/job-offer)..."
                      className="w-full rounded-xl border border-transparent bg-white py-3 pl-10 pr-4 text-sm text-[#0F172A] placeholder:text-[#94A3B8] shadow-sm focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/20"
                    />
                  </div>
                  <button
                    type="submit"
                    className="btn-primary !rounded-xl !py-3 !px-5 whitespace-nowrap"
                  >
                    <span>Analyze a Job Now</span>
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
                <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 px-2 text-xs text-[#64748B]">
                  <span className="inline-flex items-center gap-1">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#10B981]" />
                    Instant risk score (0–100)
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#10B981]" />
                    Domain & SSL verification
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#10B981]" />
                    Secure JWT protection
                  </span>
                </div>
              </form>
            </div>

            {/* Hero Live Preview Card */}
            <div className="lg:col-span-5">
              <div className="card p-5 sm:p-6 shadow-xl border-[#E2E8F0] bg-white">
                <div className="flex items-center justify-between gap-2 pb-4 border-b border-[#F1F5F9]">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                      Sample AI Verdict
                    </p>
                    <p className="text-sm font-bold text-[#0F172A] mt-0.5">
                      Remote Data Entry Specialist
                    </p>
                  </div>
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-[#FEF2F2] border border-[#FECACA] px-3 py-1 text-xs font-bold text-[#DC2626]">
                    <ShieldAlert className="h-3.5 w-3.5" />
                    High Risk · 92
                  </span>
                </div>

                <div className="mt-4 space-y-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-[#475569]">Risk Score</span>
                    <span className="font-bold text-[#EF4444]">92 / 100</span>
                  </div>
                  <div className="h-2.5 w-full rounded-full bg-[#F1F5F9] overflow-hidden">
                    <div className="h-full w-[92%] rounded-full bg-[#EF4444]" />
                  </div>
                </div>

                <div className="mt-5 rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] p-3.5 text-xs leading-relaxed text-[#475569]">
                  “Urgent hiring!{' '}
                  <mark className="rounded bg-[#FEF2F2] px-1 py-0.5 font-semibold text-[#DC2626] ring-1 ring-[#FECACA]">
                    Guaranteed employment
                  </mark>{' '}
                  at $55/hr. Submit a refundable{' '}
                  <mark className="rounded bg-[#FEF2F2] px-1 py-0.5 font-semibold text-[#DC2626] ring-1 ring-[#FECACA]">
                    registration fee
                  </mark>{' '}
                  for kit activation via{' '}
                  <mark className="rounded bg-[#FEF2F2] px-1 py-0.5 font-semibold text-[#DC2626] ring-1 ring-[#FECACA]">
                    Telegram
                  </mark>
                  .”
                </div>

                <div className="mt-4 grid grid-cols-2 gap-2.5 text-xs">
                  <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2]/60 p-2.5">
                    <p className="font-semibold text-[#DC2626]">Email Check</p>
                    <p className="text-[#475569] mt-0.5 truncate">@gmail.com mismatch</p>
                  </div>
                  <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2]/60 p-2.5">
                    <p className="font-semibold text-[#DC2626]">URL Check</p>
                    <p className="text-[#475569] mt-0.5 truncate">bit.ly → http://.xyz</p>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Metrics Strip */}
          <div className="mt-14 grid grid-cols-2 lg:grid-cols-4 gap-4 pt-8 border-t border-[#E2E8F0]">
            {[
              { value: '24,800+', label: 'Listings Trained On' },
              { value: '96.4%', label: 'Detection Accuracy' },
              { value: '95.8%', label: 'Scam Precision Rate' },
              { value: '< 2 sec', label: 'Average Scan Time' },
            ].map((item) => (
              <div key={item.label}>
                <p className="text-2xl sm:text-3xl font-extrabold text-[#0F172A] tracking-tight tabular-nums">
                  {item.value}
                </p>
                <p className="mt-1 text-xs sm:text-sm font-medium text-[#64748B]">
                  {item.label}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* How It Works */}
      <section id="how-it-works" className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-16 sm:py-20">
        <div className="text-center max-w-2xl mx-auto">
          <p className="text-xs font-bold uppercase tracking-wider text-[#4F46E5]">
            How It Works
          </p>
          <h2 className="mt-2 text-3xl font-extrabold tracking-tight text-[#0F172A]">
            Three steps to safer job hunting
          </h2>
          <p className="mt-3 text-sm sm:text-base text-[#475569]">
            Combine linguistic scam detection with domain intelligence before replying to any recruiter.
          </p>
        </div>

        <div className="mt-12 grid grid-cols-1 md:grid-cols-3 gap-6">
          {steps.map((step) => {
            const Icon = step.icon;
            return (
              <div key={step.num} className="card-hover p-6 relative">
                <div className="flex items-center justify-between">
                  <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-[#EEF2FF] text-[#4F46E5] ring-1 ring-[#C7D2FE]">
                    <Icon className="h-6 w-6" />
                  </div>
                  <span className="text-3xl font-extrabold text-[#E2E8F0] tabular-nums">
                    {step.num}
                  </span>
                </div>
                <h3 className="mt-5 text-lg font-bold text-[#0F172A]">
                  {step.title}
                </h3>
                <p className="mt-2 text-sm text-[#475569] leading-relaxed">
                  {step.desc}
                </p>
              </div>
            );
          })}
        </div>
      </section>

      {/* Feature Cards */}
      <section id="features" className="bg-white border-y border-[#E2E8F0]">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-16 sm:py-20">
          <div className="max-w-2xl">
            <p className="text-xs font-bold uppercase tracking-wider text-[#4F46E5]">
              Platform Capabilities
            </p>
            <h2 className="mt-2 text-3xl font-extrabold tracking-tight text-[#0F172A]">
              Engineered for modern recruitment threats
            </h2>
            <p className="mt-3 text-sm sm:text-base text-[#475569]">
              Every scan cross-checks NLP patterns, link safety, email authenticity, and market salary ranges.
            </p>
          </div>

          <div className="mt-10 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {features.map((feat) => {
              const Icon = feat.icon;
              return (
                <div
                  key={feat.title}
                  className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-6 transition-all hover:bg-white hover:shadow-cardHover"
                >
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#4F46E5] text-white">
                    <Icon className="h-5 w-5" />
                  </div>
                  <h3 className="mt-4 text-base font-bold text-[#0F172A]">
                    {feat.title}
                  </h3>
                  <p className="mt-2 text-sm text-[#475569] leading-relaxed">
                    {feat.desc}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Risk Tiers Explainer */}
      <section id="risk-tiers" className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-16 sm:py-20">
        <div className="text-center max-w-2xl mx-auto">
          <p className="text-xs font-bold uppercase tracking-wider text-[#4F46E5]">
            Clear Risk Classification
          </p>
          <h2 className="mt-2 text-3xl font-extrabold tracking-tight text-[#0F172A]">
            Transparent 0–100 scoring system
          </h2>
        </div>

        <div className="mt-10 grid grid-cols-1 md:grid-cols-3 gap-6">
          <div className="card p-6 border-t-4 border-t-[#10B981]">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-sm font-bold text-[#047857]">
                <CheckCircle2 className="h-4 w-4 text-[#10B981]" />
                Potentially Genuine
              </span>
              <span className="rounded-full bg-[#ECFDF5] px-2.5 py-0.5 text-xs font-bold text-[#047857]">
                0–39
              </span>
            </div>
            <p className="mt-3 text-sm text-[#475569] leading-relaxed">
              Verified employer domain, valid HTTPS, matching corporate email, realistic salary range, and clean language patterns.
            </p>
          </div>

          <div className="card p-6 border-t-4 border-t-[#F59E0B]">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-sm font-bold text-[#B45309]">
                <AlertTriangle className="h-4 w-4 text-[#F59E0B]" />
                Suspicious
              </span>
              <span className="rounded-full bg-[#FFFBEB] px-2.5 py-0.5 text-xs font-bold text-[#B45309]">
                40–69
              </span>
            </div>
            <p className="mt-3 text-sm text-[#475569] leading-relaxed">
              Unusual signals detected such as personal email usage, newly registered domains, or urgency phrasing. Independently verify first.
            </p>
          </div>

          <div className="card p-6 border-t-4 border-t-[#EF4444]">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-sm font-bold text-[#DC2626]">
                <ShieldAlert className="h-4 w-4 text-[#EF4444]" />
                High Risk
              </span>
              <span className="rounded-full bg-[#FEF2F2] px-2.5 py-0.5 text-xs font-bold text-[#DC2626]">
                70–100
              </span>
            </div>
            <p className="mt-3 text-sm text-[#475569] leading-relaxed">
              Strong fraud signatures including upfront fee demands, check/crypto requests, shortened malicious URLs, or impersonation cues.
            </p>
          </div>
        </div>

        {/* Bottom CTA */}
        <div className="mt-14 rounded-2xl bg-[#4F46E5] px-6 py-10 sm:px-12 sm:py-12 text-white flex flex-col md:flex-row items-center justify-between gap-6 shadow-lg">
          <div className="max-w-xl text-center md:text-left">
            <h3 className="text-2xl font-bold tracking-tight">
              Ready to screen your next job offer?
            </h3>
            <p className="mt-2 text-sm sm:text-base text-indigo-100">
              Sign in or create an account to analyze postings, track your scan history, and report suspicious employers.
            </p>
          </div>
          <div className="flex flex-wrap justify-center gap-3">
            <Link
              to="/login"
              className="inline-flex items-center gap-2 rounded-lg bg-white px-5 py-3 text-sm font-bold text-[#4F46E5] hover:bg-indigo-50 transition-colors"
            >
              Start Analyzing
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="mt-auto border-t border-[#E2E8F0] bg-white">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-8 flex flex-col sm:flex-row items-center justify-between gap-4">
          <BrandLogo />
          <p className="text-xs text-[#64748B]">
            © 2026 JobShield AI — AI-Based Fake Job Scam Detection System (Hybrid ML + Rule-Based Verification).
          </p>
        </div>
      </footer>
    </div>
  );
}
