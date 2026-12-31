import React, { useEffect, useState } from 'react';
import {
  AlertCircle,
  CalendarDays,
  CheckCircle2,
  Info,
  KeyRound,
  Loader2,
  Mail,
  MapPin,
  Phone,
  Save,
  ShieldCheck,
  User,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { formatDate } from '../utils/theme';

const PHONE_ALLOWED_REGEX = /^\+?[\d\s\-()]{7,20}$/;

function mapPrefsFromUser(userObj) {
  const raw = userObj?.alert_preferences || {};
  return {
    emailAlerts: typeof raw.email_alerts === 'boolean' ? raw.email_alerts : true,
    highRiskPush:
      typeof raw.high_risk_push === 'boolean' ? raw.high_risk_push : true,
    weeklyDigest:
      typeof raw.weekly_digest === 'boolean' ? raw.weekly_digest : false,
  };
}

export default function ProfilePage() {
  const { user, refreshProfile, updateProfile, updatePreferences, changePassword } =
    useAuth();

  const [profileForm, setProfileForm] = useState({
    full_name: user?.full_name || user?.name || '',
    email: user?.email || '',
    phone: user?.phone || '',
    location: user?.location || '',
    bio: user?.bio || '',
  });
  const [profileLoading, setProfileLoading] = useState(false);
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileError, setProfileError] = useState('');
  const [profileSaved, setProfileSaved] = useState(false);

  const [pwForm, setPwForm] = useState({
    currentPassword: '',
    newPassword: '',
    confirmPassword: '',
  });
  const [pwSaving, setPwSaving] = useState(false);
  const [pwError, setPwError] = useState('');
  const [pwSaved, setPwSaved] = useState(false);

  const [prefs, setPrefs] = useState(() => mapPrefsFromUser(user));
  const [prefsSaving, setPrefsSaving] = useState(false);
  const [prefsError, setPrefsError] = useState('');
  const [prefsSaved, setPrefsSaved] = useState(false);

  const hasPassword = user?.has_password !== false;

  // Load authoritative profile & alert preferences from GET /api/users/profile on mount.
  useEffect(() => {
    let active = true;
    setProfileLoading(true);
    setProfileError('');
    setPrefsError('');
    (async () => {
      try {
        const fresh = await refreshProfile();
        if (active && fresh) {
          setProfileForm({
            full_name: fresh.full_name || fresh.name || '',
            email: fresh.email || '',
            phone: fresh.phone || '',
            location: fresh.location || '',
            bio: fresh.bio || '',
          });
          setPrefs(mapPrefsFromUser(fresh));
        }
      } catch (err) {
        if (active) {
          setProfileError(err?.message || 'Unable to load profile details.');
        }
      } finally {
        if (active) setProfileLoading(false);
      }
    })();

    return () => {
      active = false;
    };
  }, [refreshProfile]);

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    if (profileSaving) return;
    setProfileError('');
    setProfileSaved(false);

    const trimmedName = profileForm.full_name.trim();
    const trimmedPhone = profileForm.phone.trim();
    const trimmedLocation = profileForm.location.trim();
    const trimmedBio = profileForm.bio.trim();

    if (trimmedName.length < 2 || trimmedName.length > 120) {
      setProfileError('Full name must be between 2 and 120 characters.');
      return;
    }

    const shouldSendPhone = trimmedPhone.length > 0 || Boolean(user?.phone);
    if (shouldSendPhone) {
      if (!PHONE_ALLOWED_REGEX.test(trimmedPhone)) {
        setProfileError('Please provide a valid phone number.');
        return;
      }
      const digitsOnly = trimmedPhone.replace(/\D/g, '');
      if (digitsOnly.length < 7 || digitsOnly.length > 15) {
        setProfileError('Phone number must contain between 7 and 15 digits.');
        return;
      }
    }

    if (trimmedLocation.length > 120) {
      setProfileError('Location must be at most 120 characters long.');
      return;
    }
    if (trimmedBio.length > 500) {
      setProfileError('Bio must be at most 500 characters long.');
      return;
    }

    const payload = {
      full_name: trimmedName,
      location: trimmedLocation,
      bio: trimmedBio,
    };
    if (shouldSendPhone) {
      payload.phone = trimmedPhone;
    }

    setProfileSaving(true);
    try {
      const result = await updateProfile(payload);
      if (result?.user) {
        setProfileForm({
          full_name: result.user.full_name || '',
          email: result.user.email || '',
          phone: result.user.phone || '',
          location: result.user.location || '',
          bio: result.user.bio || '',
        });
      }
      setProfileSaved(true);
      setTimeout(() => setProfileSaved(false), 3000);
    } catch (err) {
      setProfileError(err?.message || 'Unable to update profile.');
    } finally {
      setProfileSaving(false);
    }
  };

  const handleTogglePreference = async (uiKey, apiKey) => {
    if (prefsSaving || profileLoading) return;
    const prevValue = prefs[uiKey];
    const nextValue = !prevValue;
    setPrefs((prev) => ({ ...prev, [uiKey]: nextValue }));
    setPrefsSaving(true);
    setPrefsError('');
    setPrefsSaved(false);
    try {
      const result = await updatePreferences({ [apiKey]: nextValue });
      if (result?.user) {
        setPrefs(mapPrefsFromUser(result.user));
      }
      setPrefsSaved(true);
      setTimeout(() => setPrefsSaved(false), 2500);
    } catch (err) {
      setPrefs((prev) => ({ ...prev, [uiKey]: prevValue }));
      setPrefsError(err?.message || 'Unable to update alert preference.');
    } finally {
      setPrefsSaving(false);
    }
  };

  const handlePasswordSubmit = async (e) => {
    e.preventDefault();
    if (pwSaving || !hasPassword) return;
    setPwError('');
    setPwSaved(false);

    if (!pwForm.currentPassword) {
      setPwError('Enter your current password.');
      return;
    }
    if (pwForm.newPassword.length < 8) {
      setPwError('New password must be at least 8 characters long.');
      return;
    }
    if (pwForm.newPassword.length > 128) {
      setPwError('New password must be at most 128 characters long.');
      return;
    }
    if (!/[A-Za-z]/.test(pwForm.newPassword) || !/\d/.test(pwForm.newPassword)) {
      setPwError('New password must contain at least one letter and one number.');
      return;
    }
    if (pwForm.newPassword !== pwForm.confirmPassword) {
      setPwError('New password and confirmation do not match.');
      return;
    }
    if (pwForm.newPassword === pwForm.currentPassword) {
      setPwError('New password must be different from the current password.');
      return;
    }

    setPwSaving(true);
    try {
      await changePassword({
        current_password: pwForm.currentPassword,
        new_password: pwForm.newPassword,
      });
      setPwForm({ currentPassword: '', newPassword: '', confirmPassword: '' });
      setPwSaved(true);
      setTimeout(() => setPwSaved(false), 3000);
    } catch (err) {
      setPwError(err?.message || 'Unable to update password.');
    } finally {
      setPwSaving(false);
    }
  };

  const displayName = user?.full_name || profileForm.full_name || 'User';
  const initials = displayName
    .split(' ')
    .filter(Boolean)
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  const isActive = Boolean(user?.is_active);

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-extrabold tracking-tight text-[#0F172A]">
          Profile &amp; Settings
        </h1>
        <p className="mt-1 text-sm text-[#475569]">
          Manage your personal details, password security, and alert preferences.
        </p>
      </div>

      {/* Overview Header Card */}
      <div className="card p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-[#4F46E5] text-xl font-extrabold text-white shadow-sm">
            {initials}
          </div>
          <div>
            <h2 className="text-lg font-bold text-[#0F172A]">{displayName}</h2>
            <p className="text-sm text-[#475569]">{user?.email}</p>
            <div className="mt-1.5 flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1 rounded-full border border-[#C7D2FE] bg-[#EEF2FF] px-2.5 py-0.5 text-[11px] font-bold uppercase text-[#4F46E5]">
                <ShieldCheck className="h-3 w-3" />
                {user?.role || 'user'} role
              </span>
              <span
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                  isActive
                    ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#047857]'
                    : 'bg-[#FEF2F2] border-[#FECACA] text-[#DC2626]'
                }`}
              >
                {isActive ? 'Active' : 'Inactive'}
              </span>
              <span className="inline-flex items-center gap-1 text-xs text-[#64748B]">
                <CalendarDays className="h-3.5 w-3.5" />
                Joined {formatDate(user?.created_at)}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Profile Management Form */}
      <form onSubmit={handleSaveProfile} className="card p-6 space-y-5">
        <div className="flex items-center justify-between border-b border-[#F1F5F9] pb-4">
          <div>
            <h3 className="text-base font-bold text-[#0F172A]">
              Personal Information
            </h3>
            <p className="text-xs text-[#64748B]">
              {profileLoading
                ? 'Syncing profile from server...'
                : 'Changes are saved securely to your account.'}
            </p>
          </div>
          {profileSaved && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[#ECFDF5] border border-[#A7F3D0] px-3 py-1 text-xs font-semibold text-[#047857]">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Profile saved
            </span>
          )}
        </div>

        {profileError && (
          <div className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-xs font-medium text-[#DC2626]">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{profileError}</span>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="prof-name" className="label-text">Full Name</label>
            <div className="relative">
              <User className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
              <input
                id="prof-name"
                type="text"
                value={profileForm.full_name}
                onChange={(e) => {
                  setProfileForm((p) => ({ ...p, full_name: e.target.value }));
                  setProfileError('');
                }}
                className="input-field pl-10"
              />
            </div>
          </div>

          <div>
            <label htmlFor="prof-email" className="label-text">
              Email Address <span className="normal-case font-normal text-[#94A3B8]">(read-only)</span>
            </label>
            <div className="relative">
              <Mail className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
              <input
                id="prof-email"
                type="email"
                value={profileForm.email}
                readOnly
                disabled
                className="input-field pl-10 bg-[#F8FAFC] text-[#64748B] cursor-not-allowed"
              />
            </div>
          </div>

          <div>
            <label htmlFor="prof-phone" className="label-text">
              Phone Number
              {!hasPassword && !user?.phone && (
                <span className="normal-case font-normal text-[#94A3B8]"> (optional)</span>
              )}
            </label>
            <div className="relative">
              <Phone className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
              <input
                id="prof-phone"
                type="tel"
                value={profileForm.phone}
                onChange={(e) => {
                  setProfileForm((p) => ({ ...p, phone: e.target.value }));
                  setProfileError('');
                }}
                placeholder="e.g. +91 9876543210"
                className="input-field pl-10"
              />
            </div>
          </div>

          <div>
            <label htmlFor="prof-location" className="label-text">
              Location <span className="normal-case font-normal text-[#94A3B8]">(optional)</span>
            </label>
            <div className="relative">
              <MapPin className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#94A3B8]" />
              <input
                id="prof-location"
                type="text"
                maxLength={120}
                value={profileForm.location}
                onChange={(e) => {
                  setProfileForm((p) => ({ ...p, location: e.target.value }));
                  setProfileError('');
                }}
                placeholder="e.g. Bengaluru, India"
                className="input-field pl-10"
              />
            </div>
          </div>
        </div>

        <div>
          <div className="flex items-center justify-between mb-1.5">
            <label htmlFor="prof-bio" className="label-text !mb-0">
              Short Bio <span className="normal-case font-normal text-[#94A3B8]">(optional)</span>
            </label>
            <span className="text-[11px] text-[#64748B]">
              {profileForm.bio.length}/500
            </span>
          </div>
          <textarea
            id="prof-bio"
            rows={3}
            maxLength={500}
            value={profileForm.bio}
            onChange={(e) => {
              setProfileForm((p) => ({ ...p, bio: e.target.value }));
              setProfileError('');
            }}
            placeholder="Share your role, job search focus, or safety notes..."
            className="input-field resize-none"
          />
        </div>

        <div className="flex justify-end pt-2 border-t border-[#F1F5F9]">
          <button type="submit" disabled={profileSaving || profileLoading} className="btn-primary">
            {profileSaving ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Saving...
              </>
            ) : (
              <>
                <Save className="h-4 w-4" />
                Save Changes
              </>
            )}
          </button>
        </div>
      </form>

      {/* Password Update */}
      {hasPassword ? (
        <form onSubmit={handlePasswordSubmit} className="card p-6 space-y-5">
          <div className="flex items-center justify-between border-b border-[#F1F5F9] pb-4">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#EEF2FF] text-[#4F46E5]">
                <KeyRound className="h-4 w-4" />
              </div>
              <div>
                <h3 className="text-base font-bold text-[#0F172A]">Update Password</h3>
                <p className="text-xs text-[#64748B]">
                  At least 8 characters including both letters and numbers.
                </p>
              </div>
            </div>
            {pwSaved && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[#ECFDF5] border border-[#A7F3D0] px-3 py-1 text-xs font-semibold text-[#047857]">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Password updated
              </span>
            )}
          </div>

          {pwError && (
            <div className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-xs font-medium text-[#DC2626]">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{pwError}</span>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label htmlFor="pw-current" className="label-text">Current Password</label>
              <input
                id="pw-current"
                type="password"
                autoComplete="current-password"
                value={pwForm.currentPassword}
                onChange={(e) => {
                  setPwForm((p) => ({ ...p, currentPassword: e.target.value }));
                  setPwError('');
                }}
                placeholder="••••••••"
                className="input-field"
              />
            </div>
            <div>
              <label htmlFor="pw-new" className="label-text">New Password</label>
              <input
                id="pw-new"
                type="password"
                autoComplete="new-password"
                value={pwForm.newPassword}
                onChange={(e) => {
                  setPwForm((p) => ({ ...p, newPassword: e.target.value }));
                  setPwError('');
                }}
                placeholder="Min. 8 chars"
                className="input-field"
              />
            </div>
            <div>
              <label htmlFor="pw-confirm" className="label-text">Confirm Password</label>
              <input
                id="pw-confirm"
                type="password"
                autoComplete="new-password"
                value={pwForm.confirmPassword}
                onChange={(e) => {
                  setPwForm((p) => ({ ...p, confirmPassword: e.target.value }));
                  setPwError('');
                }}
                placeholder="Repeat password"
                className="input-field"
              />
            </div>
          </div>

          <div className="flex justify-end pt-2 border-t border-[#F1F5F9]">
            <button type="submit" disabled={pwSaving} className="btn-secondary">
              {pwSaving ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Updating...
                </>
              ) : (
                'Update Password'
              )}
            </button>
          </div>
        </form>
      ) : (
        <div className="card p-6">
          <div className="flex items-start gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#EEF2FF] text-[#4F46E5]">
              <KeyRound className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-base font-bold text-[#0F172A]">Password Management</h3>
              <p className="mt-1 flex items-start gap-1.5 text-xs text-[#475569] leading-relaxed">
                <Info className="h-3.5 w-3.5 shrink-0 mt-0.5 text-[#4F46E5]" />
                <span>
                  This account signs in exclusively through Google, so password changes are unavailable here. Manage your account password directly in your Google Account settings.
                </span>
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Alert Preferences (persisted in MongoDB per user; preferences only) */}
      <div className="card p-6 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-bold text-[#0F172A]">Alert Preferences</h3>
            <p className="text-xs text-[#64748B]">
              Saved to your account as notification preferences. Automated email digests and push delivery are not yet enabled.
            </p>
          </div>
          {prefsSaving ? (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#64748B] shrink-0">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-[#4F46E5]" />
              Saving...
            </span>
          ) : prefsSaved ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[#ECFDF5] border border-[#A7F3D0] px-3 py-1 text-xs font-semibold text-[#047857] shrink-0">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Saved
            </span>
          ) : null}
        </div>

        {prefsError && (
          <div className="flex items-center gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-xs font-medium text-[#DC2626]">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{prefsError}</span>
          </div>
        )}

        <div className="divide-y divide-[#F1F5F9]">
          {[
            {
              key: 'emailAlerts',
              apiKey: 'email_alerts',
              title: 'Email notifications for High-Risk detections',
              desc: 'Preference for receiving email alerts when a scanned listing scores 70 or higher.',
            },
            {
              key: 'highRiskPush',
              apiKey: 'high_risk_push',
              title: 'Report status updates',
              desc: 'Preference for alerts when an administrator reviews or confirms a scam report.',
            },
            {
              key: 'weeklyDigest',
              apiKey: 'weekly_digest',
              title: 'Weekly protection digest',
              desc: 'Preference for a weekly summary of scam trends and top flagged keywords.',
            },
          ].map((item) => (
            <div key={item.key} className="py-3.5 flex items-center justify-between gap-4">
              <div>
                <p className="text-sm font-semibold text-[#0F172A]">{item.title}</p>
                <p className="text-xs text-[#64748B]">{item.desc}</p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={prefs[item.key]}
                aria-label={item.title}
                disabled={prefsSaving || profileLoading}
                onClick={() => handleTogglePreference(item.key, item.apiKey)}
                className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors disabled:opacity-60 disabled:cursor-not-allowed ${
                  prefs[item.key] ? 'bg-[#4F46E5]' : 'bg-[#CBD5E1]'
                }`}
              >
                <span
                  className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition ${
                    prefs[item.key] ? 'translate-x-5' : 'translate-x-0'
                  }`}
                />
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
