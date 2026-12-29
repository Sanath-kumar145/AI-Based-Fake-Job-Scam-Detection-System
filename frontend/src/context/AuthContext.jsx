import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import {
  clearAccessToken,
  getAccessToken,
  registerUnauthorizedHandler,
  setAccessToken,
} from '../services/apiClient';
import * as authService from '../services/authService';
import * as userService from '../services/userService';

const LEGACY_MOCK_AUTH_KEY = 'jobshield_auth_user';
const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const authBusyRef = useRef(false);

  const clearSession = useCallback(() => {
    clearAccessToken();
    setUser(null);
  }, []);

  // Register global 401 handler so expired/revoked tokens clear local state cleanly.
  useEffect(() => {
    registerUnauthorizedHandler(() => {
      clearSession();
    });
    return () => {
      registerUnauthorizedHandler(null);
    };
  }, [clearSession]);

  // Remove legacy mock auth entry and restore real session from GET /api/auth/me.
  useEffect(() => {
    let active = true;
    try {
      localStorage.removeItem(LEGACY_MOCK_AUTH_KEY);
    } catch {
      // ignore storage errors
    }

    const token = getAccessToken();
    if (!token) {
      setLoading(false);
      return undefined;
    }

    (async () => {
      try {
        const result = await authService.getCurrentUser();
        if (active) {
          setUser(result.user);
        }
      } catch (err) {
        if (active && (err?.status === 401 || err?.status === 403)) {
          clearSession();
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    })();

    return () => {
      active = false;
    };
  }, [clearSession]);

  const login = useCallback(async ({ email, password }) => {
    if (authBusyRef.current) return null;
    authBusyRef.current = true;
    try {
      const result = await authService.login({ email, password });
      if (result.accessToken) {
        setAccessToken(result.accessToken);
      }
      setUser(result.user);
      return result.user;
    } finally {
      authBusyRef.current = false;
    }
  }, []);

  const googleLogin = useCallback(async (idToken) => {
    if (authBusyRef.current) return null;
    authBusyRef.current = true;
    try {
      const result = await authService.googleLogin(idToken);
      if (result.accessToken) {
        setAccessToken(result.accessToken);
      }
      setUser(result.user);
      return result.user;
    } finally {
      authBusyRef.current = false;
    }
  }, []);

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
      clearSession();
    }
  }, [clearSession]);

  const refreshProfile = useCallback(async () => {
    const result = await userService.getProfile();
    if (result.user) {
      setUser(result.user);
    }
    return result.user;
  }, []);

  const updateProfile = useCallback(async ({ full_name, phone }) => {
    const result = await userService.updateProfile({ full_name, phone });
    if (result.user) {
      setUser(result.user);
    }
    return result;
  }, []);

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
        login,
        googleLogin,
        register,
        logout,
        refreshProfile,
        updateProfile,
        changePassword,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
