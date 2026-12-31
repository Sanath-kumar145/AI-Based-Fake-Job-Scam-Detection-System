import React, { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  ClipboardPaste,
  Globe,
  Link2,
  Loader2,
  ScanSearch,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { useData } from '../context/DataContext';
import { SAMPLE_GENUINE_JOB, SAMPLE_SCAM_JOB } from '../data/mockData';

const ANALYSIS_STEPS = [
  'Sending job details securely to backend API...',
  'Running payment, fee & keyword rule checks...',
  'Scoring text patterns with the serving-aligned ML model (text mode)...',
  'Inspecting URL, TLD, shortener & email domain metadata...',
  'Saving analysis report to your account...',
];

export default function AnalyzePage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { createAnalysis } = useData();

  const [activeTab, setActiveTab] = useState(
    location.state?.mode === 'url' ? 'url' : 'text'
  );
  const [form, setForm] = useState({
    jobTitle: '',
    companyName: '',
    website: '',
    contactEmail: '',
    salaryRange: '',
    requiredSkills: '',
    experience: '',
    applicationLink: '',
    jobDescription: '',
  });
  const [jobUrl, setJobUrl] = useState('');
  const [error, setError] = useState('');
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const submittingRef = useRef(false);

  // Apply prefill passed from Landing Page quick-input
  useEffect(() => {
    const prefill = location.state?.prefill;
    if (!prefill) return;
    if (location.state?.mode === 'url') {
      setActiveTab('url');
      setJobUrl(prefill);
    } else {
      setActiveTab('text');
      setForm((prev) => ({ ...prev, jobDescription: prefill }));
    }
  }, [location.state]);

  const updateField = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    if (error) setError('');
  };

  const applySample = (sample) => {
    setActiveTab('text');
    setForm((prev) => ({
      ...prev,
      requiredSkills: '',
      experience: '',
      ...sample,
    }));
    setError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submittingRef.current || isAnalyzing) return;
    setError('');

    let payload;
    if (activeTab === 'text') {
      if (!form.jobDescription.trim() && !form.jobTitle.trim()) {
        setError('Please enter at least a job title or paste the job description.');
        return;
      }
      payload = {
        source_type: 'text',
        job_title: form.jobTitle.trim() || null,
        company_name: form.companyName.trim() || null,
        website: form.website.trim() || null,
        contact_email: form.contactEmail.trim() || null,
        salary_range: form.salaryRange.trim() || null,
        required_skills: form.requiredSkills.trim() || null,
        experience: form.experience.trim() || null,
        application_link: form.applicationLink.trim() || null,
        job_description: form.jobDescription.trim(),
      };
    } else {
      const trimmedUrl = jobUrl.trim();
      if (!trimmedUrl) {
        setError('Please enter a job posting URL to analyze.');
        return;
      }
      if (!/^https?:\/\/\S+\.\S+/i.test(trimmedUrl)) {
        setError(
          'Please enter a valid URL starting with http:// or https:// (e.g. https://company.com/careers/role).'
        );
        return;
      }
      payload = {
        source_type: 'url',
        job_url: trimmedUrl,
      };
    }

    submittingRef.current = true;
    setIsAnalyzing(true);
    try {
      const result = await createAnalysis(payload);
      if (result?.id) {
        navigate(`/results/${result.id}`, { state: { analysis: result } });
      } else {
        setError('Analysis completed, but no report ID was returned.');
      }
    } catch (err) {
      setError(
        err?.message || 'Unable to analyze job listing right now. Please try again.'
      );
    } finally {
      submittingRef.current = false;
      setIsAnalyzing(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-[#0F172A]">
            Analyze a Job Listing
          </h1>
          <p className="mt-1 text-sm text-[#475569]">
            Submit complete job details for hybrid ML + rule-based screening, or submit a URL for metadata checks.
          </p>
        </div>

        {/* Quick sample autofills for testing */}
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={isAnalyzing}
            onClick={() => applySample(SAMPLE_SCAM_JOB)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-1.5 text-xs font-semibold text-[#DC2626] hover:bg-[#FEE2E2] transition-colors disabled:opacity-50"
          >
            <ShieldAlert className="h-3.5 w-3.5" />
            Try Scam Sample
          </button>
          <button
            type="button"
            disabled={isAnalyzing}
            onClick={() => applySample(SAMPLE_GENUINE_JOB)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#A7F3D0] bg-[#ECFDF5] px-3 py-1.5 text-xs font-semibold text-[#047857] hover:bg-[#D1FAE5] transition-colors disabled:opacity-50"
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            Try Genuine Sample
          </button>
        </div>
      </div>

      {/* Loading State */}
      {isAnalyzing ? (
        <div className="card p-10 sm:p-14 text-center space-y-6">
          <div className="mx-auto relative flex h-20 w-20 items-center justify-center">
            <div className="absolute inset-0 rounded-full border-4 border-[#EEF2FF]" />
            <div className="absolute inset-0 rounded-full border-4 border-t-[#4F46E5] animate-spin" />
            <Sparkles className="h-8 w-8 text-[#4F46E5]" />
          </div>

          <div>
            <h2 className="text-xl font-bold text-[#0F172A]">
              {activeTab === 'url'
                ? 'Running URL metadata analysis...'
                : 'Running hybrid ML & rule-based analysis...'}
            </h2>
            <p className="mt-1.5 text-sm text-[#475569]">
              Please wait while your report is scored and saved securely.
            </p>
          </div>

          <div className="max-w-md mx-auto space-y-2 text-left pt-2">
            {ANALYSIS_STEPS.map((label) => (
              <div
                key={label}
                className="flex items-center gap-3 rounded-lg px-3.5 py-2.5 text-xs font-medium border bg-[#EEF2FF] border-[#C7D2FE] text-[#4F46E5]"
              >
                <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
                <span>{label}</span>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="card overflow-hidden">
          {/* Tab Switcher */}
          <div className="grid grid-cols-2 border-b border-[#E2E8F0] bg-[#F8FAFC]">
            <button
              type="button"
              onClick={() => {
                setActiveTab('text');
                setError('');
              }}
              className={`flex items-center justify-center gap-2 px-4 py-4 text-sm font-semibold border-b-2 transition-all ${
                activeTab === 'text'
                  ? 'border-[#4F46E5] bg-white text-[#4F46E5]'
                  : 'border-transparent text-[#475569] hover:text-[#0F172A]'
              }`}
            >
              <ClipboardPaste className="h-4 w-4" />
              <span>Paste Job Details</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveTab('url');
                setError('');
              }}
              className={`flex items-center justify-center gap-2 px-4 py-4 text-sm font-semibold border-b-2 transition-all ${
                activeTab === 'url'
                  ? 'border-[#4F46E5] bg-white text-[#4F46E5]'
                  : 'border-transparent text-[#475569] hover:text-[#0F172A]'
              }`}
            >
              <Globe className="h-4 w-4" />
              <span>Analyze Job URL</span>
            </button>
          </div>

          <form onSubmit={handleSubmit} className="p-6 sm:p-8 space-y-5">
            {error && (
              <div className="flex items-center gap-2.5 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-sm text-[#DC2626]">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {activeTab === 'text' ? (
              <>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="jobTitle" className="label-text">
                      Job Title
                    </label>
                    <input
                      id="jobTitle"
                      type="text"
                      value={form.jobTitle}
                      onChange={(e) => updateField('jobTitle', e.target.value)}
                      placeholder="e.g. Remote Data Entry Specialist"
                      className="input-field"
                    />
                  </div>
                  <div>
                    <label htmlFor="companyName" className="label-text">
                      Company Name
                    </label>
                    <input
                      id="companyName"
                      type="text"
                      value={form.companyName}
                      onChange={(e) => updateField('companyName', e.target.value)}
                      placeholder="e.g. Apex Global Staffing"
                      className="input-field"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="website" className="label-text">
                      Company Website
                    </label>
                    <input
                      id="website"
                      type="text"
                      value={form.website}
                      onChange={(e) => updateField('website', e.target.value)}
                      placeholder="https://company.com"
                      className="input-field"
                    />
                  </div>
                  <div>
                    <label htmlFor="contactEmail" className="label-text">
                      Contact / Recruiter Email
                    </label>
                    <input
                      id="contactEmail"
                      type="email"
                      value={form.contactEmail}
                      onChange={(e) => updateField('contactEmail', e.target.value)}
                      placeholder="hr@company.com or recruiter@gmail.com"
                      className="input-field"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="salaryRange" className="label-text">
                      Salary / Compensation Range
                    </label>
                    <input
                      id="salaryRange"
                      type="text"
                      value={form.salaryRange}
                      onChange={(e) => updateField('salaryRange', e.target.value)}
                      placeholder="e.g. $55/hr or $80,000 - $100,000/yr"
                      className="input-field"
                    />
                  </div>
                  <div>
                    <label htmlFor="applicationLink" className="label-text">
                      Application Link
                    </label>
                    <input
                      id="applicationLink"
                      type="text"
                      value={form.applicationLink}
                      onChange={(e) => updateField('applicationLink', e.target.value)}
                      placeholder="https://company.com/careers/apply"
                      className="input-field"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="requiredSkills" className="label-text">
                      Required Skills <span className="font-normal text-[#94A3B8]">(optional)</span>
                    </label>
                    <input
                      id="requiredSkills"
                      type="text"
                      value={form.requiredSkills}
                      onChange={(e) => updateField('requiredSkills', e.target.value)}
                      placeholder="e.g. Python, SQL, React, Communication"
                      className="input-field"
                    />
                  </div>
                  <div>
                    <label htmlFor="experience" className="label-text">
                      Experience Requirements <span className="font-normal text-[#94A3B8]">(optional)</span>
                    </label>
                    <input
                      id="experience"
                      type="text"
                      value={form.experience}
                      onChange={(e) => updateField('experience', e.target.value)}
                      placeholder="e.g. 2-4 years or Entry-level"
                      className="input-field"
                    />
                  </div>
                </div>

                <div>
                  <div className="flex items-center justify-between mb-1.5">
                    <label htmlFor="jobDescription" className="label-text !mb-0">
                      Job Description &amp; Requirements
                    </label>
                    <span className="text-[11px] text-[#64748B]">
                      {form.jobDescription.length} chars
                    </span>
                  </div>
                  <textarea
                    id="jobDescription"
                    rows={7}
                    value={form.jobDescription}
                    onChange={(e) => updateField('jobDescription', e.target.value)}
                    placeholder="Paste the full job posting text, email body, or recruiter message here..."
                    className="input-field resize-y leading-relaxed"
                  />
                </div>
              </>
            ) : (
              <div className="space-y-4 py-2">
                <div>
                  <label htmlFor="jobUrl" className="label-text">
                    Job Posting URL
                  </label>
                  <div className="relative">
                    <Link2 className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
                    <input
                      id="jobUrl"
                      type="text"
                      value={jobUrl}
                      onChange={(e) => {
                        setJobUrl(e.target.value);
                        if (error) setError('');
                      }}
                      placeholder="https://example.com/jobs/remote-analyst"
                      className="input-field pl-10 !py-3"
                    />
                  </div>
                  <p className="mt-2 text-xs text-[#64748B]">
                    URL mode currently analyzes URL metadata only (protocol, domain, shorteners, and suspicious TLDs). External webpage content is not fetched.
                  </p>
                </div>

                <div className="rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4 space-y-2.5">
                  <p className="text-xs font-semibold text-[#0F172A]">
                    Try quick test URLs:
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => setJobUrl('http://fast-hiring-careers.xyz/apply')}
                      className="rounded-md border border-[#FECACA] bg-white px-2.5 py-1 text-xs font-medium text-[#DC2626] hover:bg-[#FEF2F2]"
                    >
                      http://fast-hiring-careers.xyz/apply
                    </button>
                    <button
                      type="button"
                      onClick={() => setJobUrl('https://bit.ly/instant-remote-pay')}
                      className="rounded-md border border-[#FDE68A] bg-white px-2.5 py-1 text-xs font-medium text-[#B45309] hover:bg-[#FFFBEB]"
                    >
                      https://bit.ly/instant-remote-pay
                    </button>
                    <button
                      type="button"
                      onClick={() => setJobUrl('https://stripe.com/jobs/listing/frontend-engineer')}
                      className="rounded-md border border-[#A7F3D0] bg-white px-2.5 py-1 text-xs font-medium text-[#047857] hover:bg-[#ECFDF5]"
                    >
                      https://stripe.com/jobs/listing/frontend-engineer
                    </button>
                  </div>
                </div>
              </div>
            )}

            <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-between gap-3 pt-4 border-t border-[#F1F5F9]">
              <button
                type="button"
                disabled={isAnalyzing}
                onClick={() => {
                  setForm({
                    jobTitle: '',
                    companyName: '',
                    website: '',
                    contactEmail: '',
                    salaryRange: '',
                    requiredSkills: '',
                    experience: '',
                    applicationLink: '',
                    jobDescription: '',
                  });
                  setJobUrl('');
                  setError('');
                }}
                className="btn-secondary"
              >
                Clear Form
              </button>
              <button type="submit" disabled={isAnalyzing} className="btn-primary !px-6">
                <ScanSearch className="h-4 w-4" />
                <span>Run Scam Analysis</span>
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
