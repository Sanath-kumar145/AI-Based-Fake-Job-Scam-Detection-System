import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from 'react';
import SessionTimeoutModal from '../components/SessionTimeoutModal';
import {
  TOKEN_STORAGE_KEY,
  clearAccessToken,
  getAccessToken,
  registerUnauthorizedHandler,
  setAccessToken,
} from '../services/apiClient';
import * as authService from '../services/authService';
import * as userService from '../services/userService';

const LEGACY_MOCK_AUTH_KEY = 'jobshield_auth_user';
// Non-secret cross-tab sync keys (never store JWTs, Firebase tokens, or secrets here).
const LAST_ACTIVITY_KEY = 'jobshield_last_activity_ms';
const LAST_SERVER_SYNC_KEY = 'jobshield_last_server_sync_ms';
const HEARTBEAT_LOCK_KEY = 'jobshield_heartbeat_lock';
const SESSION_EVENT_KEY = 'jobshield_session_event';

const ACTIVITY_WRITE_THROTTLE_MS = 15_000;
const MAX_HEARTBEAT_INTERVAL_MS = 5 * 60_000;
const MIN_HEARTBEAT_INTERVAL_MS = 15_000;
const HEARTBEAT_LOCK_LEASE_MS = 15_000;
const FALLBACK_IDLE_SECONDS = 30 * 60;
const FALLBACK_WARNING_SECONDS = 2 * 60;

const AuthContext = createContext(null);

function createTabId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `tab_${Math.random().toString(36).slice(2)}_${Date.now()}`;
}

function parseServerSession(rawSession) {
  if (!rawSession || typeof rawSession !== 'object') return null;
  const serverTimeMs = Date.parse(rawSession.server_time || '');
  const absMs = Date.parse(rawSession.absolute_expires_at || '');
  const idleMs = Date.parse(rawSession.idle_expires_at || '');
  const lastActMs = Date.parse(rawSession.last_activity_at || '');
  if (!Number.isFinite(absMs) || !Number.isFinite(idleMs)) return null;

  const nowClient = Date.now();
  const serverOffsetMs = Number.isFinite(serverTimeMs)
    ? serverTimeMs - nowClient
    : 0;
  const idleTimeoutSeconds = Number(
    rawSession.idle_timeout_seconds ?? FALLBACK_IDLE_SECONDS
  );
  const warningSeconds = Number(
    rawSession.warning_seconds ?? FALLBACK_WARNING_SECONDS
  );

  return {
    serverOffsetMs,
    idleTimeoutMs: Math.max(60_000, idleTimeoutSeconds * 1000),
    warningMs: Math.max(0, warningSeconds * 1000),
    absoluteExpiresMs: absMs,
    idleExpiresMs: Math.min(idleMs, absMs),
    lastActivityServerMs: Number.isFinite(lastActMs)
      ? lastActMs
      : nowClient + serverOffsetMs,
  };
}

function writeStorageSafe(key, value) {
  try {
    if (value === null || value === undefined) {
      localStorage.removeItem(key);
    } else {
      localStorage.setItem(key, value);
    }
  } catch {
    // Ignore storage quota/access errors.
  }
}

function readNumberSafe(key) {
  try {
    const raw = localStorage.getItem(key);
    const num = Number(raw);
    return Number.isFinite(num) && num > 0 ? num : 0;
  } catch {
    return 0;
  }
}

function readJsonSafe(key) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function tryAcquireHeartbeatLock(tabId, nowMs) {
  const existing = readJsonSafe(HEARTBEAT_LOCK_KEY);
  if (
    existing &&
    existing.owner &&
    existing.owner !== tabId &&
    Number(existing.expiresAt) > nowMs
  ) {
    return false;
  }
  const lockPayload = {
    owner: tabId,
    expiresAt: nowMs + HEARTBEAT_LOCK_LEASE_MS,
  };
  writeStorageSafe(HEARTBEAT_LOCK_KEY, JSON.stringify(lockPayload));
  const confirmed = readJsonSafe(HEARTBEAT_LOCK_KEY);
  return Boolean(confirmed && confirmed.owner === tabId);
}

function releaseHeartbeatLock(tabId) {
  const existing = readJsonSafe(HEARTBEAT_LOCK_KEY);
  if (existing && existing.owner === tabId) {
    writeStorageSafe(HEARTBEAT_LOCK_KEY, null);
  }
}

function broadcastSessionEvent(payload) {
  writeStorageSafe(
    SESSION_EVENT_KEY,
    JSON.stringify({ ...payload, ts: Date.now() })
  );
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [sessionMeta, setSessionMeta] = useState(null);
  const [sessionNotice, setSessionNotice] = useState('');
  const [warningState, setWarningState] = useState({
    open: false,
    secondsRemaining: 0,
    isAbsoluteLimit: false,
    busy: false,
    error: '',
  });

  const tabIdRef = useRef(createTabId());
  const authBusyRef = useRef(false);
  const hydrateSeqRef = useRef(0);
  const heartbeatInFlightRef = useRef(false);
  const lastActivityWriteRef = useRef(0);
  const lastServerSyncRef = useRef(0);
  const warningOpenRef = useRef(false);
  const userRef = useRef(null);
  const sessionMetaRef = useRef(null);

  useEffect(() => {
    warningOpenRef.current = warningState.open;
  }, [warningState.open]);

  useEffect(() => {
    userRef.current = user;
  }, [user]);

  useEffect(() => {
    sessionMetaRef.current = sessionMeta;
  }, [sessionMeta]);

  const clearSessionNotice = useCallback(() => {
    setSessionNotice('');
  }, []);

  const clearSession = useCallback((notice = '') => {
    hydrateSeqRef.current += 1;
    clearAccessToken();
    writeStorageSafe(LAST_ACTIVITY_KEY, null);
    writeStorageSafe(LAST_SERVER_SYNC_KEY, null);
    releaseHeartbeatLock(tabIdRef.current);
    lastActivityWriteRef.current = 0;
    lastServerSyncRef.current = 0;
    setUser(null);
    setSessionMeta(null);
    setLoading(false);
    setWarningState({
      open: false,
      secondsRemaining: 0,
      isAbsoluteLimit: false,
      busy: false,
      error: '',
    });
    if (notice) {
      setSessionNotice(notice);
    }
  }, []);

  const applySessionFromServer = useCallback((rawSession) => {
    const parsed = parseServerSession(rawSession);
    if (!parsed) return;
    setSessionMeta(parsed);
    const localNow = Date.now();
    lastServerSyncRef.current = localNow;
    writeStorageSafe(LAST_SERVER_SYNC_KEY, String(localNow));
    // Anchor local activity only when absent/older so a server sync marks baseline.
    if (localNow > lastActivityWriteRef.current) {
      lastActivityWriteRef.current = localNow;
      writeStorageSafe(LAST_ACTIVITY_KEY, String(localNow));
    }
    setWarningState({
      open: false,
      secondsRemaining: 0,
      isAbsoluteLimit: false,
      busy: false,
      error: '',
    });
  }, []);

  // Register global 401 handler so expired/revoked tokens clear and sync all tabs.
  useEffect(() => {
    registerUnauthorizedHandler((message) => {
      const notice =
        message || 'Your session has expired. Please sign in again.';
      clearSession(notice);
      broadcastSessionEvent({ type: 'expired', reason: 'unauthorized', notice });
    });
    return () => {
      registerUnauthorizedHandler(null);
    };
  }, [clearSession]);

  const hydrateSession = useCallback(
    async ({ showLoading = false } = {}) => {
      const token = getAccessToken();
      if (!token) {
        if (showLoading) setLoading(false);
        return;
      }

      const seq = ++hydrateSeqRef.current;
      if (showLoading) setLoading(true);
      try {
        const result = await authService.getCurrentUser();
        if (seq === hydrateSeqRef.current) {
          setSessionNotice('');
          setUser(result.user);
          if (result.session) {
            applySessionFromServer(result.session);
          }
        }
      } catch (err) {
        if (
          seq === hydrateSeqRef.current &&
          (err?.status === 401 || err?.status === 403)
        ) {
          const notice =
            err?.message || 'Your session has expired. Please sign in again.';
          clearSession(notice);
          broadcastSessionEvent({ type: 'expired', reason: 'unauthorized', notice });
        }
      } finally {
        if (showLoading && seq === hydrateSeqRef.current) {
          setLoading(false);
        }
      }
    },
    [applySessionFromServer, clearSession]
  );

  // Remove legacy mock auth entry and restore real session from GET /api/auth/me.
  useEffect(() => {
    writeStorageSafe(LEGACY_MOCK_AUTH_KEY, null);
    void hydrateSession({ showLoading: true });
    return () => {
      hydrateSeqRef.current += 1;
    };
  }, [hydrateSession]);

  // Track meaningful user activity (pointer, keyboard, touch, scroll) with throttling.
  // Never directly extends server-confirmed idleExpiresMs — only records local timestamp
  // so the controlled heartbeat can synchronize active sessions with the backend.
  // Background polling is NEVER wired to this handler.
  useEffect(() => {
    if (!user || !sessionMeta) return undefined;

    const recordActivity = () => {
      // Do not record activity to suppress an already-visible timeout warning modal.
      if (warningOpenRef.current) return;
      const nowClient = Date.now();
      if (nowClient - lastActivityWriteRef.current < ACTIVITY_WRITE_THROTTLE_MS) {
        return;
      }
      lastActivityWriteRef.current = nowClient;
      writeStorageSafe(LAST_ACTIVITY_KEY, String(nowClient));
    };

    const events = ['pointerdown', 'keydown', 'touchstart', 'scroll'];
    events.forEach((evt) =>
      window.addEventListener(evt, recordActivity, { passive: true })
    );
    return () => {
      events.forEach((evt) => window.removeEventListener(evt, recordActivity));
    };
  }, [user, Boolean(sessionMeta)]);

  // Cross-tab synchronization for logout, expiry, keepalive, server sync, and activity.
  useEffect(() => {
    const handleStorage = (event) => {
      if (event.key === TOKEN_STORAGE_KEY) {
        if (!event.newValue && userRef.current) {
          clearSession('');
        } else if (event.newValue) {
          // Another tab logged in or switched accounts — hydrate via authoritative /api/auth/me.
          void hydrateSession({ showLoading: false });
        }
        return;
      }

      if (event.key === LAST_ACTIVITY_KEY && event.newValue) {
        const ts = Number(event.newValue);
        if (Number.isFinite(ts) && ts > lastActivityWriteRef.current) {
          lastActivityWriteRef.current = ts;
        }
        return;
      }

      if (event.key === LAST_SERVER_SYNC_KEY && event.newValue) {
        const ts = Number(event.newValue);
        if (Number.isFinite(ts) && ts > lastServerSyncRef.current) {
          lastServerSyncRef.current = ts;
        }
        return;
      }

      if (event.key === SESSION_EVENT_KEY && event.newValue) {
        let payload = null;
        try {
          payload = JSON.parse(event.newValue);
        } catch {
          return;
        }
        if (!payload || typeof payload !== 'object') return;

        if (payload.type === 'logout') {
          clearSession('');
        } else if (payload.type === 'expired') {
          clearSession(
            payload.notice || 'Your session has expired. Please sign in again.'
          );
        } else if (payload.type === 'keepalive' && payload.session) {
          applySessionFromServer(payload.session);
        }
      }
    };

    window.addEventListener('storage', handleStorage);
    return () => window.removeEventListener('storage', handleStorage);
  }, [applySessionFromServer, clearSession, hydrateSession]);

  // Controlled single-flight heartbeat helper shared by active sync and Stay Signed In.
  const syncSessionWithBackend = useCallback(
    async ({ isManual = false } = {}) => {
      if (heartbeatInFlightRef.current || !userRef.current) return false;
      const nowClient = Date.now();

      if (!isManual && !tryAcquireHeartbeatLock(tabIdRef.current, nowClient)) {
        return false;
      }

      heartbeatInFlightRef.current = true;
      try {
        const result = await authService.keepAliveSession();
        if (result.session) {
          applySessionFromServer(result.session);
          broadcastSessionEvent({ type: 'keepalive', session: result.session });
        }
        return true;
      } catch (err) {
        if (err?.status === 401 || err?.status === 403) {
          const notice =
            err?.message || 'Your session has expired. Please sign in again.';
          clearSession(notice);
          broadcastSessionEvent({ type: 'expired', reason: 'rejected', notice });
          return false;
        }
        if (isManual) {
          setWarningState((prev) => ({
            ...prev,
            busy: false,
            error:
              err?.message || 'Unable to verify session. Please try again.',
          }));
        }
        return false;
      } finally {
        heartbeatInFlightRef.current = false;
        releaseHeartbeatLock(tabIdRef.current);
      }
    },
    [applySessionFromServer, clearSession]
  );

  // Authoritative server-backed countdown watcher + gated activity heartbeat.
  useEffect(() => {
    if (!user || !sessionMeta) return undefined;

    const tick = () => {
      const meta = sessionMetaRef.current;
      if (!meta || !userRef.current) return;

      const nowClient = Date.now();
      const nowServer = nowClient + meta.serverOffsetMs;

      // Enforce authoritative server absolute expiration.
      if (nowServer >= meta.absoluteExpiresMs) {
        const notice =
          'Session expired after reaching its maximum 8-hour lifetime. Please sign in again.';
        clearSession(notice);
        broadcastSessionEvent({ type: 'expired', reason: 'absolute', notice });
        return;
      }

      // Enforce authoritative server-confirmed inactivity expiration.
      if (nowServer >= meta.idleExpiresMs) {
        const notice =
          'Session expired due to inactivity. Please sign in again.';
        clearSession(notice);
        broadcastSessionEvent({ type: 'expired', reason: 'idle', notice });
        return;
      }

      const remainingMs = meta.idleExpiresMs - nowServer;
      const isAbsoluteLimit = meta.absoluteExpiresMs - nowServer <= meta.warningMs;

      if (remainingMs <= meta.warningMs) {
        setWarningState((prev) => ({
          ...prev,
          open: true,
          secondsRemaining: Math.max(0, Math.ceil(remainingMs / 1000)),
          isAbsoluteLimit,
        }));
        // Never send automatic heartbeats while the warning modal is open.
        return;
      }

      if (warningOpenRef.current) {
        setWarningState({
          open: false,
          secondsRemaining: 0,
          isAbsoluteLimit: false,
          busy: false,
          error: '',
        });
      }

      // Send a coordinated backend heartbeat ONLY when meaningful activity occurred
      // after the last confirmed server sync and at least heartbeatIntervalMs elapsed.
      const lastActivityMs = Math.max(
        lastActivityWriteRef.current,
        readNumberSafe(LAST_ACTIVITY_KEY)
      );
      const lastServerSyncMs = Math.max(
        lastServerSyncRef.current,
        readNumberSafe(LAST_SERVER_SYNC_KEY)
      );
      const heartbeatIntervalMs = Math.min(
        MAX_HEARTBEAT_INTERVAL_MS,
        Math.max(MIN_HEARTBEAT_INTERVAL_MS, Math.floor(meta.idleTimeoutMs / 4))
      );

      if (
        !heartbeatInFlightRef.current &&
        !isAbsoluteLimit &&
        lastActivityMs > lastServerSyncMs &&
        nowClient - lastServerSyncMs >= heartbeatIntervalMs
      ) {
        void syncSessionWithBackend({ isManual: false });
      }
    };

    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [user, sessionMeta, clearSession, syncSessionWithBackend]);

  const handleStaySignedIn = useCallback(async () => {
    setWarningState((prev) => ({ ...prev, busy: true, error: '' }));
    await syncSessionWithBackend({ isManual: true });
  }, [syncSessionWithBackend]);

  const login = useCallback(
    async ({ email, password }) => {
      if (authBusyRef.current) return null;
      authBusyRef.current = true;
      try {
        const result = await authService.login({ email, password });
        // Invalidate any in-flight hydration so stale responses cannot overwrite this session.
        hydrateSeqRef.current += 1;
        setLoading(false);
        if (result.accessToken) {
          setAccessToken(result.accessToken);
        }
        setSessionNotice('');
        setUser(result.user);
        if (result.session) {
          applySessionFromServer(result.session);
        }
        return result.user;
      } finally {
        authBusyRef.current = false;
      }
    },
    [applySessionFromServer]
  );

  const googleLogin = useCallback(
    async (idToken) => {
      if (authBusyRef.current) return null;
      authBusyRef.current = true;
      try {
        const result = await authService.googleLogin(idToken);
        // Invalidate any in-flight hydration so stale responses cannot overwrite this session.
        hydrateSeqRef.current += 1;
        setLoading(false);
        if (result.accessToken) {
          setAccessToken(result.accessToken);
        }
        setSessionNotice('');
        setUser(result.user);
        if (result.session) {
          applySessionFromServer(result.session);
        }
        return result.user;
      } finally {
        authBusyRef.current = false;
      }
    },
    [applySessionFromServer]
  );

  const register = useCallback(async ({ full_name, email, phone, password }) => {
    if (authBusyRef.current) return null;
    authBusyRef.current = true;
    try {
      const result = await authService.register({
        full_name,
        email,
        phone,
        password,
      });
      return result;
    } finally {
      authBusyRef.current = false;
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      if (getAccessToken()) {
        await authService.logout();
      }
    } catch {
      // Always clear local session even if server token was already expired/revoked.
    } finally {
      clearSession('');
      broadcastSessionEvent({ type: 'logout' });
    }
  }, [clearSession]);

  const refreshProfile = useCallback(async () => {
    const result = await userService.getProfile();
    if (result.user) {
      setUser(result.user);
    }
    return result.user;
  }, []);

  const updateProfile = useCallback(
    async ({ full_name, phone, location, bio }) => {
      const result = await userService.updateProfile({
        full_name,
        phone,
        location,
        bio,
      });
      if (result.user) {
        setUser(result.user);
      }
      return result;
    },
    []
  );

  const updatePreferences = useCallback(
    async ({ email_alerts, high_risk_push, weekly_digest }) => {
      const result = await userService.updatePreferences({
        email_alerts,
        high_risk_push,
        weekly_digest,
      });
      if (result.user) {
        setUser(result.user);
      }
      return result;
    },
    []
  );

  const changePassword = useCallback(async ({ current_password, new_password }) => {
    return userService.changePassword({ current_password, new_password });
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        isAuthenticated: Boolean(user),
        isAdmin: user?.role === 'admin',
        sessionNotice,
        clearSessionNotice,
        login,
        googleLogin,
        register,
        logout,
        refreshProfile,
        updateProfile,
        updatePreferences,
        changePassword,
      }}
    >
      {children}
      <SessionTimeoutModal
        isOpen={Boolean(user) && warningState.open}
        secondsRemaining={warningState.secondsRemaining}
        isAbsoluteLimit={warningState.isAbsoluteLimit}
        busy={warningState.busy}
        error={warningState.error}
        onStaySignedIn={handleStaySignedIn}
        onSignOut={logout}
      />
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
