import { apiRequest } from './apiClient';
import { normalizeUser } from './authService';

export async function getProfile() {
  const response = await apiRequest('/users/profile', {
    method: 'GET',
    auth: true,
  });
  return {
    ...response,
    user: normalizeUser(response?.data?.user),
  };
}

export async function updateProfile({ full_name, phone }) {
  // Only submit fields explicitly supported and allow-listed by the backend.
  const body = {};
  if (full_name !== undefined) body.full_name = full_name;
  if (phone !== undefined) body.phone = phone;

  const response = await apiRequest('/users/profile', {
    method: 'PUT',
    body,
    auth: true,
  });
  return {
    ...response,
    user: normalizeUser(response?.data?.user),
  };
}

export async function changePassword({ current_password, new_password }) {
  return apiRequest('/users/change-password', {
    method: 'PUT',
    body: {
      current_password,
      new_password,
    },
    auth: true,
    // Incorrect current password returns 401; do not log the user out.
    skipUnauthorizedHandler: true,
  });
}

export async function checkAdminAccess() {
  return apiRequest('/users/admin-check', {
    method: 'GET',
    auth: true,
    // A regular user receives 403, not 401; handle gracefully in UI.
    skipUnauthorizedHandler: true,
  });
}
