import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider, useAuth } from '../src/context/AuthContext';
import ProtectedRoute from '../src/components/ProtectedRoute';
import { TOKEN_STORAGE_KEY, getAccessToken, setAccessToken } from '../src/services/apiClient';

function jsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => 'application/json' },
    json: async () => body,
  };
}

function makeSessionPayload(offsetSeconds = 1800) {
  const now = Date.now();
  return {
    created_at: new Date(now - 60_000).toISOString(),
    last_activity_at: new Date(now).toISOString(),
    idle_expires_at: new Date(now + offsetSeconds * 1000).toISOString(),
    absolute_expires_at: new Date(now + 8 * 3600 * 1000).toISOString(),
    idle_timeout_seconds: 1800,
    warning_seconds: 120,
    absolute_timeout_seconds: 28800,
    server_time: new Date(now).toISOString(),
  };
}

function LoginProbe() {
  const { login, loading, sessionNotice, isAuthenticated } = useAuth();
  return (
    <div>
      <div>Login Route Target</div>
      <div data-testid="auth-loading">{String(loading)}</div>
      <div data-testid="auth-state">{String(isAuthenticated)}</div>
      {sessionNotice && <div data-testid="session-notice">{sessionNotice}</div>}
      <button
        type="button"
        onClick={() => login({ email: 'new@example.test', password: 'Password123!' })}
      >
        Trigger Login
      </button>
    </div>
  );
}

function DashboardProbe() {
  const { user, logout, loading } = useAuth();
  return (
    <div>
      <div>Protected Dashboard</div>
      <div data-testid="current-user">{user?.email || 'none'}</div>
      <div data-testid="dash-loading">{String(loading)}</div>
      <button type="button" onClick={() => logout()}>
        Trigger Logout
      </button>
    </div>
  );
}

function renderApp(initialEntry = '/dashboard') {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route path="/login" element={<LoginProbe />} />
          <Route
            path="/dashboard"
            element={
              <ProtectedRoute>
                <DashboardProbe />
              </ProtectedRoute>
            }
          />
        </Routes>
      </MemoryRouter>
    </AuthProvider>
  );
}

describe('AuthContext Hydration Bugfix & Race Protection (BUG-6J12-01)', () => {
  beforeEach(() => {
    localStorage.clear();
    globalThis.fetch = vi.fn();
  });

  it('redirects to /login and clears token when refresh hits an expired session (401)', async () => {
    setAccessToken('expired_jwt');
    globalThis.fetch.mockResolvedValueOnce(
      jsonResponse(401, {
        success: false,
        error: 'Unauthorized',
        message: 'Session expired due to inactivity. Please sign in again.',
      })
    );

    renderApp('/dashboard');

    expect(await screen.findByText('Login Route Target')).toBeInTheDocument();
    expect(screen.queryByText(/Verifying session/i)).not.toBeInTheDocument();
    expect(screen.getByTestId('auth-loading')).toHaveTextContent('false');
    expect(screen.getByTestId('session-notice')).toHaveTextContent(/expired/i);
    expect(getAccessToken()).toBe('');
  });

  it('redirects to /login and broadcasts expiry when refresh hits a revoked session (401)', async () => {
    setAccessToken('revoked_jwt');
    globalThis.fetch.mockResolvedValueOnce(
      jsonResponse(401, {
        success: false,
        error: 'Unauthorized',
        message: 'Authentication session has been revoked. Please sign in again.',
      })
    );

    renderApp('/dashboard');

    expect(await screen.findByText('Login Route Target')).toBeInTheDocument();
    expect(screen.queryByText(/Verifying session/i)).not.toBeInTheDocument();
    expect(screen.getByTestId('session-notice')).toHaveTextContent(/revoked/i);
    expect(getAccessToken()).toBe('');

    const eventRaw = localStorage.getItem('jobshield_session_event');
    expect(eventRaw).toBeTruthy();
    expect(JSON.parse(eventRaw).type).toBe('expired');
  });

  it('resolves loading and redirects to /login on invalid session (403)', async () => {
    setAccessToken('invalid_jwt');
    globalThis.fetch.mockResolvedValueOnce(
      jsonResponse(403, {
        success: false,
        error: 'Forbidden',
        message: 'Account is inactive.',
      })
    );

    renderApp('/dashboard');

    expect(await screen.findByText('Login Route Target')).toBeInTheDocument();
    expect(screen.queryByText(/Verifying session/i)).not.toBeInTheDocument();
    expect(getAccessToken()).toBe('');
  });

  it('does not let a stale hydration 200 response overwrite a newer login session', async () => {
    setAccessToken('old_jwt');
    let resolveOldMe;
    const oldMePromise = new Promise((resolve) => {
      resolveOldMe = resolve;
    });

    globalThis.fetch.mockImplementation((url) => {
      if (String(url).includes('/auth/me')) return oldMePromise;
      if (String(url).includes('/auth/login')) {
        return Promise.resolve(
          jsonResponse(200, {
            success: true,
            data: {
              access_token: 'fresh_jwt',
              user: { id: 'u_new', full_name: 'New User', email: 'new@example.test', role: 'user', is_active: true },
              session: makeSessionPayload(),
            },
          })
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    renderApp('/login');
    fireEvent.click(screen.getByRole('button', { name: 'Trigger Login' }));

    await waitFor(() => {
      expect(getAccessToken()).toBe('fresh_jwt');
      expect(screen.getByTestId('auth-state')).toHaveTextContent('true');
    });

    // Now the stale /auth/me resolves with the old user — MUST be ignored.
    await act(async () => {
      resolveOldMe(
        jsonResponse(200, {
          success: true,
          data: {
            user: { id: 'u_old', full_name: 'Old User', email: 'old@example.test', role: 'user', is_active: true },
            session: makeSessionPayload(),
          },
        })
      );
      await Promise.resolve();
    });

    expect(getAccessToken()).toBe('fresh_jwt');
    expect(screen.getByTestId('auth-state')).toHaveTextContent('true');
    expect(screen.getByTestId('auth-loading')).toHaveTextContent('false');
  });

  it('does not let a stale hydration 401 response clear a newer authenticated session', async () => {
    setAccessToken('old_expired_jwt');
    let resolveOldMe;
    const oldMePromise = new Promise((resolve) => {
      resolveOldMe = resolve;
    });

    globalThis.fetch.mockImplementation((url) => {
      if (String(url).includes('/auth/me')) return oldMePromise;
      if (String(url).includes('/auth/login')) {
        return Promise.resolve(
          jsonResponse(200, {
            success: true,
            data: {
              access_token: 'fresh_jwt_2',
              user: { id: 'u_new2', full_name: 'New User Two', email: 'new@example.test', role: 'user', is_active: true },
              session: makeSessionPayload(),
            },
          })
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${url}`));
    });

    renderApp('/login');
    fireEvent.click(screen.getByRole('button', { name: 'Trigger Login' }));

    await waitFor(() => {
      expect(getAccessToken()).toBe('fresh_jwt_2');
      expect(screen.getByTestId('auth-state')).toHaveTextContent('true');
    });

    // Now the stale /auth/me rejects with 401 — MUST NOT wipe out fresh_jwt_2!
    await act(async () => {
      resolveOldMe(
        jsonResponse(401, {
          success: false,
          error: 'Unauthorized',
          message: 'Old token expired.',
        })
      );
      await Promise.resolve();
    });

    expect(getAccessToken()).toBe('fresh_jwt_2');
    expect(screen.getByTestId('auth-state')).toHaveTextContent('true');
    expect(screen.queryByTestId('session-notice')).not.toBeInTheDocument();
  });

  it('hydrates a valid session normally on refresh and supports logout redirect', async () => {
    setAccessToken('valid_jwt');
    globalThis.fetch
      .mockResolvedValueOnce(
        jsonResponse(200, {
          success: true,
          data: {
            user: { id: 'u_ok', full_name: 'Valid User', email: 'valid@example.test', role: 'user', is_active: true },
            session: makeSessionPayload(),
          },
        })
      )
      .mockResolvedValueOnce(jsonResponse(200, { success: true }));

    renderApp('/dashboard');

    expect(await screen.findByText('Protected Dashboard')).toBeInTheDocument();
    expect(screen.getByTestId('current-user')).toHaveTextContent('valid@example.test');
    expect(screen.getByTestId('dash-loading')).toHaveTextContent('false');

    fireEvent.click(screen.getByRole('button', { name: 'Trigger Logout' }));

    expect(await screen.findByText('Login Route Target')).toBeInTheDocument();
    expect(getAccessToken()).toBe('');
    expect(JSON.parse(localStorage.getItem('jobshield_session_event')).type).toBe('logout');
  });

  it('resolves loading when cross-tab logout arrives while initial hydration is still in flight', async () => {
    setAccessToken('pending_jwt');
    let resolveMe;
    globalThis.fetch.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveMe = resolve;
        })
    );

    renderApp('/dashboard');
    expect(screen.getByText(/Verifying session/i)).toBeInTheDocument();

    // Another tab broadcasts logout before /api/auth/me returns.
    act(() => {
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: 'jobshield_session_event',
          newValue: JSON.stringify({ type: 'logout', ts: Date.now() }),
        })
      );
    });

    expect(await screen.findByText('Login Route Target')).toBeInTheDocument();
    expect(screen.queryByText(/Verifying session/i)).not.toBeInTheDocument();
    expect(getAccessToken()).toBe('');

    // Late 200 response from the invalidated hydration must be ignored.
    await act(async () => {
      resolveMe(
        jsonResponse(200, {
          success: true,
          data: {
            user: { id: 'u_late', full_name: 'Late User', email: 'late@example.test', role: 'user', is_active: true },
            session: makeSessionPayload(),
          },
        })
      );
      await Promise.resolve();
    });

    expect(screen.getByText('Login Route Target')).toBeInTheDocument();
    expect(screen.getByTestId('auth-state')).toHaveTextContent('false');
  });

  it('clears session on cross-tab token removal storage event', async () => {
    setAccessToken('active_jwt');
    globalThis.fetch.mockResolvedValueOnce(
      jsonResponse(200, {
        success: true,
        data: {
          user: { id: 'u_sync', full_name: 'Sync User', email: 'sync@example.test', role: 'user', is_active: true },
          session: makeSessionPayload(),
        },
      })
    );

    renderApp('/dashboard');
    expect(await screen.findByText('Protected Dashboard')).toBeInTheDocument();

    act(() => {
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: TOKEN_STORAGE_KEY,
          newValue: null,
        })
      );
    });

    expect(await screen.findByText('Login Route Target')).toBeInTheDocument();
    expect(screen.getByTestId('auth-state')).toHaveTextContent('false');
  });
});
