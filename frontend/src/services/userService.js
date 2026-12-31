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

export async function updateProfile({ full_name, phone, location, bio }) {
  // Only submit fields explicitly supported and allow-listed by the backend.
  const body = {};
  if (full_name !== undefined) body.full_name = full_name;
  if (phone !== undefined) body.phone = phone;
  if (location !== undefined) body.location = location;
  if (bio !== undefined) body.bio = bio;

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

export async function getPreferences() {
  const response = await apiRequest('/users/preferences', {
    method: 'GET',
    auth: true,
  });
  return {
    ...response,
    alert_preferences: response?.data?.alert_preferences || null,
  };
}

export async function updatePreferences({
  email_alerts,
  high_risk_push,
  weekly_digest,
}) {
  const body = {};
  if (email_alerts !== undefined) body.email_alerts = Boolean(email_alerts);
  if (high_risk_push !== undefined) body.high_risk_push = Boolean(high_risk_push);
  if (weekly_digest !== undefined) body.weekly_digest = Boolean(weekly_digest);

  const response = await apiRequest('/users/preferences', {
    method: 'PUT',
    body,
    auth: true,
  });
  return {
    ...response,
    user: normalizeUser(response?.data?.user),
    alert_preferences: response?.data?.alert_preferences || null,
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
