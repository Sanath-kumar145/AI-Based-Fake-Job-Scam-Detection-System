import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, Loader2 } from 'lucide-react';

const PLACEHOLDER_CLIENT_ID_PREFIX = 'your-google-oauth-client-id';

function getConfiguredClientId() {
  const raw = (import.meta.env.VITE_GOOGLE_CLIENT_ID || '').trim();
  if (!raw || raw.startsWith(PLACEHOLDER_CLIENT_ID_PREFIX)) {
    return '';
  }
  return raw;
}

function GoogleIcon() {
  return (
    <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.745 12.27c0-.79-.07-1.54-.19-2.27h-11.3v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.56-5.17 3.56-8.82z"
      />
      <path
        fill="#34A853"
        d="M12.255 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96h-3.98v3.09C3.515 21.3 7.565 24 12.255 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.525 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62h-3.98a11.86 11.86 0 0 0 0 10.76l3.98-3.09z"
      />
      <path
        fill="#EA4335"
        d="M12.255 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C18.205 1.19 15.495 0 12.255 0c-4.69 0-8.74 2.7-10.71 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96z"
      />
    </svg>
  );
}

/**
 * Official Google Identity Services popup sign-in/sign-up button.
 *
 * Passes the raw Google ID token directly to the parent callback without
 * decoding or trusting any claims client-side.
 */
export default function GoogleSignInButton({
  onCredential,
  onError,
  disabled = false,
  loading = false,
  context = 'signin',
}) {
  const clientId = getConfiguredClientId();
  const buttonContainerRef = useRef(null);
  const credentialHandlerRef = useRef(onCredential);
  const errorHandlerRef = useRef(onError);
  const [sdkState, setSdkState] = useState(clientId ? 'loading' : 'unconfigured');

  useEffect(() => {
    credentialHandlerRef.current = onCredential;
    errorHandlerRef.current = onError;
  }, [onCredential, onError]);

  useEffect(() => {
    if (!clientId) {
      setSdkState('unconfigured');
      return undefined;
    }

    let cancelled = false;
    let pollTimer = null;
    let attempts = 0;
    const MAX_ATTEMPTS = 40; // ~8 seconds

    const renderOfficialButton = () => {
      if (cancelled || !buttonContainerRef.current) return;
      const gsi = window.google?.accounts?.id;
      if (!gsi) return;

      gsi.initialize({
        client_id: clientId,
        ux_mode: 'popup',
        context,
        cancel_on_tap_outside: true,
        callback: (response) => {
          const credential = response?.credential;
          if (!credential || typeof credential !== 'string') {
            errorHandlerRef.current?.(
              'Google did not return a valid ID token. Please try again.'
            );
            return;
          }
          credentialHandlerRef.current?.(credential);
        },
        error_callback: (err) => {
          if (err?.type === 'popup_closed') {
            errorHandlerRef.current?.(
              'Google sign-in popup was closed before completing authentication.'
            );
          } else if (err?.type === 'popup_failed_to_open') {
            errorHandlerRef.current?.(
              'Unable to open the Google sign-in popup. Please allow popups and try again.'
            );
          } else {
            errorHandlerRef.current?.(
              'Google authentication could not be completed. Please try again.'
            );
          }
        },
      });

      const container = buttonContainerRef.current;
      container.innerHTML = '';
      const width = Math.min(400, Math.max(240, Math.floor(container.clientWidth || 350)));
      gsi.renderButton(container, {
        type: 'standard',
        theme: 'outline',
        size: 'large',
        text: 'continue_with',
        shape: 'rectangular',
        logo_alignment: 'left',
        width,
      });
      setSdkState('ready');
    };

    const tryInit = () => {
      if (cancelled) return;
      if (window.google?.accounts?.id) {
        try {
          renderOfficialButton();
        } catch {
          if (!cancelled) setSdkState('error');
        }
        return;
      }
      attempts += 1;
      if (attempts >= MAX_ATTEMPTS) {
        if (!cancelled) setSdkState('error');
        return;
      }
      pollTimer = window.setTimeout(tryInit, 200);
    };

    tryInit();

    return () => {
      cancelled = true;
      if (pollTimer) window.clearTimeout(pollTimer);
    };
  }, [clientId, context]);

  if (sdkState === 'unconfigured') {
    return (
      <div className="space-y-2">
        <button
          type="button"
          disabled
          className="w-full inline-flex items-center justify-center gap-2.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 text-sm font-semibold text-[#94A3B8] cursor-not-allowed"
        >
          <GoogleIcon />
          <span>Continue with Google</span>
        </button>
        <p className="flex items-start gap-1.5 text-[11px] text-[#64748B]">
          <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-[#F59E0B]" />
          <span>
            Google Sign-In is not configured. Set <code className="font-mono">VITE_GOOGLE_CLIENT_ID</code> in <code className="font-mono">frontend/.env</code> and restart Vite.
          </span>
        </p>
      </div>
    );
  }

  if (sdkState === 'error') {
    return (
      <div className="space-y-2">
        <button
          type="button"
          disabled
          className="w-full inline-flex items-center justify-center gap-2.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 text-sm font-semibold text-[#94A3B8] cursor-not-allowed"
        >
          <GoogleIcon />
          <span>Continue with Google</span>
        </button>
        <p className="flex items-start gap-1.5 text-[11px] text-[#DC2626]">
          <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
          <span>
            Unable to load Google Sign-In. Check your internet connection or disable content blockers for Google scripts.
          </span>
        </p>
      </div>
    );
  }

  return (
    <div className="relative w-full">
      <div
        ref={buttonContainerRef}
        className={`w-full flex justify-center min-h-[42px] transition-opacity ${
          disabled || loading ? 'pointer-events-none opacity-50' : ''
        }`}
        aria-busy={loading || sdkState === 'loading'}
      />
      {(sdkState === 'loading' || loading) && (
        <div className="absolute inset-0 flex items-center justify-center gap-2 rounded-lg border border-[#E2E8F0] bg-white/95 text-sm font-semibold text-[#475569]">
          <Loader2 className="h-4 w-4 animate-spin text-[#4F46E5]" />
          <span>{loading ? 'Verifying Google account...' : 'Loading Google Sign-In...'}</span>
        </div>
      )}
    </div>
  );
}
