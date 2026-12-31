/**
 * Modular Firebase client SDK configuration (Google Sign-In / Sign-Up ONLY).
 *
 * Security invariants:
 * - Uses public VITE_FIREBASE_* web config values only.
 * - NEVER place Firebase Admin credentials or service-account private keys here.
 * - Uses in-memory persistence so Firebase never persists ID tokens or auth
 *   sessions into localStorage or IndexedDB; Flask JWT remains the sole app session.
 */

import { getApp, getApps, initializeApp } from 'firebase/app';
import {
  GoogleAuthProvider,
  browserPopupRedirectResolver,
  getAuth,
  inMemoryPersistence,
  initializeAuth,
} from 'firebase/auth';

const PLACEHOLDER_PREFIX = 'your-firebase-';

function readEnv(key) {
  const raw = (import.meta.env[key] || '').trim();
  if (!raw || raw.startsWith(PLACEHOLDER_PREFIX)) {
    return '';
  }
  return raw;
}

const firebaseConfig = {
  apiKey: readEnv('VITE_FIREBASE_API_KEY'),
  authDomain: readEnv('VITE_FIREBASE_AUTH_DOMAIN'),
  projectId: readEnv('VITE_FIREBASE_PROJECT_ID'),
  appId: readEnv('VITE_FIREBASE_APP_ID'),
  messagingSenderId: readEnv('VITE_FIREBASE_MESSAGING_SENDER_ID') || undefined,
};

let cachedAuth = null;

export function isFirebaseConfigured() {
  return Boolean(
    firebaseConfig.apiKey &&
      firebaseConfig.authDomain &&
      firebaseConfig.projectId &&
      firebaseConfig.appId
  );
}

export function getFirebaseAuth() {
  if (!isFirebaseConfigured()) {
    throw new Error('FIREBASE_NOT_CONFIGURED');
  }
  if (cachedAuth) {
    return cachedAuth;
  }

  const app = getApps().length > 0 ? getApp() : initializeApp(firebaseConfig);
  try {
    cachedAuth = initializeAuth(app, {
      persistence: inMemoryPersistence,
      popupRedirectResolver: browserPopupRedirectResolver,
    });
  } catch {
    // Handles HMR or prior auth initialization on the same app instance.
    cachedAuth = getAuth(app);
  }
  return cachedAuth;
}

export function createGoogleProvider() {
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: 'select_account' });
  return provider;
}

export { browserPopupRedirectResolver };
