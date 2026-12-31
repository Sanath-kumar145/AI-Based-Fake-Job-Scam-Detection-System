import { apiRequest } from './apiClient';

/**
 * Normalize backend user object while keeping backend field names authoritative.
 * Adds `name` as a read-only convenience alias for existing UI components.
 */
export function normalizeUser(rawUser) {
  if (!rawUser || typeof rawUser !== 'object') return null;
  const rawPrefs =
    rawUser.alert_preferences && typeof rawUser.alert_preferences === 'object'
      ? rawUser.alert_preferences
      : {};
  return {
    id: rawUser.id,
    full_name: rawUser.full_name || '',
    name: rawUser.full_name || '',
    email: rawUser.email || '',
    phone: rawUser.phone || '',
    location: rawUser.location || '',
    bio: rawUser.bio || '',
    has_password:
      typeof rawUser.has_password === 'boolean' ? rawUser.has_password : true,
    alert_preferences: {
      email_alerts:
        typeof rawPrefs.email_alerts === 'boolean'
          ? rawPrefs.email_alerts
          : true,
      high_risk_push:
        typeof rawPrefs.high_risk_push === 'boolean'
          ? rawPrefs.high_risk_push
          : true,
      weekly_digest:
        typeof rawPrefs.weekly_digest === 'boolean'
          ? rawPrefs.weekly_digest
          : false,
    },
    role: rawUser.role || 'user',
    is_active: Boolean(rawUser.is_active),
    created_at: rawUser.created_at || null,
    updated_at: rawUser.updated_at || null,
  };
}

export async function register({ full_name, email, phone, password }) {
  // Never send a role field; the backend always assigns role="user".
  const response = await apiRequest('/auth/register', {
    method: 'POST',
    body: {
      full_name,
      email,
      phone,
      password,
    },
  });
  return {
    ...response,
    user: normalizeUser(response?.data?.user),
  };
}

export async function login({ email, password }) {
  const response = await apiRequest('/auth/login', {
    method: 'POST',
    body: { email, password },
    skipUnauthorizedHandler: true,
  });
  return {
    ...response,
    accessToken: response?.data?.access_token || '',
    user: normalizeUser(response?.data?.user),
    session: response?.data?.session || null,
  };
}

export async function googleLogin(idToken) {
  // Never decode or trust Firebase/Google token claims client-side; send straight to backend.
  const response = await apiRequest('/auth/google', {
    method: 'POST',
    body: { id_token: idToken },
    skipUnauthorizedHandler: true,
  });
  return {
    ...response,
    accessToken: response?.data?.access_token || '',
    user: normalizeUser(response?.data?.user),
    session: response?.data?.session || null,
  };
}

export async function logout() {
  return apiRequest('/auth/logout', {
    method: 'POST',
    auth: true,
    skipUnauthorizedHandler: true,
  });
}

export async function getCurrentUser() {
  const response = await apiRequest('/auth/me', {
    method: 'GET',
    auth: true,
    // Handled inside AuthContext.hydrateSession() after sequence check so a
    // stale 401 from an older token can never clear a newer authenticated session.
    skipUnauthorizedHandler: true,
  });
  return {
    ...response,
    user: normalizeUser(response?.data?.user),
    session: response?.data?.session || null,
  };
}

export async function keepAliveSession() {
  const response = await apiRequest('/auth/session/keepalive', {
    method: 'POST',
    auth: true,
  });
  return {
    ...response,
    session: response?.data?.session || null,
  };
}

export async function forgotPassword(email) {
  return apiRequest('/auth/forgot-password', {
    method: 'POST',
    body: { email },
    skipUnauthorizedHandler: true,
  });
}

export async function resetPassword({ token, new_password }) {
  return apiRequest('/auth/reset-password', {
    method: 'POST',
    body: { token, new_password },
    skipUnauthorizedHandler: true,
  });
}
