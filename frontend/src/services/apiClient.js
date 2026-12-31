/**
 * Centralized HTTP API client for communicating with the Flask backend.
 *
 * Uses VITE_API_BASE_URL when configured (e.g. http://127.0.0.1:5000/api)
 * and falls back to relative '/api' so the Vite dev proxy works out of the box.
 */

const TOKEN_STORAGE_KEY = 'jobshield_access_token';
const RAW_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api').trim();
const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, '');

let unauthorizedHandler = null;

export function getAccessToken() {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY) || '';
  } catch {
    return '';
  }
}

export function setAccessToken(token) {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota/access errors
  }
}

export function clearAccessToken() {
  setAccessToken('');
}

export function registerUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === 'function' ? handler : null;
}

export class ApiError extends Error {
  constructor(message, { status = 0, code = 'ERROR', data = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

function buildUrl(path) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

export async function apiRequest(
  path,
  {
    method = 'GET',
    body,
    headers = {},
    auth = false,
    skipUnauthorizedHandler = false,
  } = {}
) {
  const requestHeaders = {
    Accept: 'application/json',
    ...headers,
  };

  if (body !== undefined) {
    requestHeaders['Content-Type'] = 'application/json';
  }

  if (auth) {
    const token = getAccessToken();
    if (token) {
      requestHeaders.Authorization = `Bearer ${token}`;
    }
  }

  let response;
  try {
    response = await fetch(buildUrl(path), {
      method,
      headers: requestHeaders,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(
      'Unable to reach the server. Please verify the backend is running and try again.',
      { status: 0, code: 'NETWORK_ERROR' }
    );
  }

  const contentType = response.headers.get('content-type') || '';
  let payload = null;
  if (contentType.includes('application/json')) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const message =
      payload?.message ||
      payload?.error ||
      `Request failed with status ${response.status}.`;
    const code = payload?.error || `HTTP_${response.status}`;

    if (response.status === 401 && auth && !skipUnauthorizedHandler) {
      clearAccessToken();
      if (unauthorizedHandler) {
        unauthorizedHandler(message);
      }
    }

    throw new ApiError(message, {
      status: response.status,
      code,
      data: payload,
    });
  }

  return payload;
}

export { API_BASE_URL, TOKEN_STORAGE_KEY };
