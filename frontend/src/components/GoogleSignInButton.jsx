import React, { useRef, useState } from 'react';
import { signInWithPopup, signOut } from 'firebase/auth';
import { AlertCircle, Loader2 } from 'lucide-react';
import {
  browserPopupRedirectResolver,
  createGoogleProvider,
  getFirebaseAuth,
  isFirebaseConfigured,
} from '../config/firebase';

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

function mapFirebaseAuthError(err) {
  if (err?.message === 'FIREBASE_NOT_CONFIGURED') {
    return 'Google Sign-In is not configured yet. Please check Firebase settings.';
  }
  switch (err?.code) {
    case 'auth/popup-closed-by-user':
      return 'Google sign-in popup was closed before completing authentication.';
    case 'auth/cancelled-popup-request':
      return 'A Google sign-in popup is already open. Please finish or close it first.';
    case 'auth/popup-blocked':
      return 'Unable to open the Google sign-in popup. Please allow popups and try again.';
    case 'auth/network-request-failed':
      return 'Network error while contacting Google Sign-In. Please check your connection.';
    case 'auth/unauthorized-domain':
      return 'This domain is not authorized for Google Sign-In in Firebase Console.';
    case 'auth/operation-not-allowed':
      return 'Google Sign-In is not enabled in Firebase Authentication.';
    case 'auth/invalid-api-key':
    case 'auth/configuration-not-found':
      return 'Google Sign-In is not properly configured. Please contact support.';
    case 'auth/user-disabled':
      return 'This Google account has been disabled.';
    default:
      return 'Google authentication could not be completed. Please try again.';
  }
}

/**
 * Firebase Google Sign-In/Sign-Up popup button.
 *
 * Flow:
 * 1. Opens Firebase GoogleAuthProvider popup (in-memory persistence only).
 * 2. Retrieves a fresh Firebase ID token via getIdToken().
 * 3. Exchanges the token with the Flask backend via onCredential(idToken).
 * 4. Always signs out the temporary Firebase client session safely in `finally`
 *    without touching the Flask application JWT.
 */
export default function GoogleSignInButton({
  onCredential,
  onError,
  disabled = false,
  loading = false,
  context = 'signin',
}) {
  const configured = isFirebaseConfigured();
  const [isPopupOpen, setIsPopupOpen] = useState(false);
  const popupBusyRef = useRef(false);

  const isBusy = disabled || loading || isPopupOpen;

  const handleClick = async () => {
    if (isBusy || popupBusyRef.current || !configured) return;
    popupBusyRef.current = true;
    setIsPopupOpen(true);

    let auth = null;
    try {
      auth = getFirebaseAuth();
      const provider = createGoogleProvider();
      const result = await signInWithPopup(
        auth,
        provider,
        browserPopupRedirectResolver
      );
      const idToken = await result?.user?.getIdToken();
      if (!idToken || typeof idToken !== 'string') {
        onError?.(
          'Google did not return a valid authentication token. Please try again.'
        );
        return;
      }
      await onCredential?.(idToken);
    } catch (err) {
      onError?.(mapFirebaseAuthError(err));
    } finally {
      if (auth) {
        try {
          await signOut(auth);
        } catch {
          // Never interrupt auth flow or clear a valid Flask JWT on cleanup errors.
        }
      }
      setIsPopupOpen(false);
      popupBusyRef.current = false;
    }
  };

  if (!configured) {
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
            Google Sign-In is not configured. Set the{' '}
            <code className="font-mono">VITE_FIREBASE_*</code> variables in{' '}
            <code className="font-mono">frontend/.env</code> and restart Vite.
          </span>
        </p>
      </div>
    );
  }

  return (
    <button
      type="button"
      onClick={handleClick}
      disabled={isBusy}
      aria-busy={loading || isPopupOpen}
      data-auth-context={context}
      className="w-full inline-flex items-center justify-center gap-2.5 rounded-lg border border-[#CBD5E1] bg-white px-4 py-2.5 text-sm font-semibold text-[#0F172A] shadow-sm transition-colors hover:bg-[#F8FAFC] hover:border-[#94A3B8] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/25 disabled:cursor-not-allowed disabled:opacity-60"
    >
      {loading || isPopupOpen ? (
        <>
          <Loader2 className="h-4 w-4 animate-spin text-[#4F46E5]" />
          <span>
            {loading
              ? 'Verifying Google account...'
              : 'Opening Google Sign-In...'}
          </span>
        </>
      ) : (
        <>
          <GoogleIcon />
          <span>Continue with Google</span>
        </>
      )}
    </button>
  );
}
