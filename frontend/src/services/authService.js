import { apiRequest } from './apiClient';

/**
 * Normalize backend user object while keeping backend field names authoritative.
 * Adds `name` as a read-only convenience alias for existing UI components.
 */
export function normalizeUser(rawUser) {
  if (!rawUser || typeof rawUser !== 'object') return null;
  return {
    id: rawUser.id,
    full_name: rawUser.full_name || '',
    name: rawUser.full_name || '',
    email: rawUser.email || '',
    phone: rawUser.phone || '',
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
  };
}

export async function googleLogin(idToken) {
  // Never decode or trust Google token claims client-side; send straight to backend.
  const response = await apiRequest('/auth/google', {
    method: 'POST',
    body: { id_token: idToken },
    skipUnauthorizedHandler: true,
  });
  return {
    ...response,
    accessToken: response?.data?.access_token || '',
    user: normalizeUser(response?.data?.user),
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
  });
  return {
    ...response,
    user: normalizeUser(response?.data?.user),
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
