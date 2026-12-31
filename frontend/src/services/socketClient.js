import { io } from 'socket.io-client';
import { getAccessToken } from './apiClient';

const DEFAULT_SOCKET_PATH = '/socket.io';
const MAX_RECONNECTION_ATTEMPTS = 8;
const RECONNECTION_DELAY_MS = 1000;
const RECONNECTION_DELAY_MAX_MS = 15000;

/**
 * Resolve the Socket.IO server origin from existing frontend env configuration.
 *
 * - Relative API base URLs (e.g. '/api') return undefined so Socket.IO connects
 *   to the current page origin and flows through the Vite/Nginx /socket.io proxy.
 * - Absolute API base URLs (e.g. 'http://127.0.0.1:5000/api') strip the path
 *   and connect to the backend origin without duplicating '/api'.
 */
export function resolveSocketOrigin(rawOverride) {
  const raw = (
    rawOverride !== undefined
      ? rawOverride
      : import.meta.env.VITE_SOCKET_URL || import.meta.env.VITE_API_BASE_URL || ''
  ).trim();

  if (!raw || raw.startsWith('/')) {
    return undefined;
  }

  try {
    return new URL(raw).origin;
  } catch {
    return undefined;
  }
}

/**
 * Create a configured Socket.IO client for authenticated real-time notifications.
 *
 * Security guarantees:
 * - JWT access token is sent strictly via the Socket.IO auth handshake callback
 *   (never placed in URL query parameters).
 * - Reading getAccessToken() inside the callback ensures every reconnect attempt
 *   uses the latest active token.
 * - Starts with autoConnect: false so callers can bind listeners before connecting.
 */
export function createNotificationSocket() {
  const origin = resolveSocketOrigin();

  return io(origin, {
    path: DEFAULT_SOCKET_PATH,
    autoConnect: false,
    withCredentials: false,
    transports: ['websocket', 'polling'],
    reconnection: true,
    reconnectionAttempts: MAX_RECONNECTION_ATTEMPTS,
    reconnectionDelay: RECONNECTION_DELAY_MS,
    reconnectionDelayMax: RECONNECTION_DELAY_MAX_MS,
    randomizationFactor: 0.5,
    timeout: 10000,
    auth: (cb) => {
      cb({ token: getAccessToken() });
    },
  });
}

/**
 * Safely detach all handlers and close a Socket.IO connection.
 */
export function disconnectNotificationSocket(socket) {
  if (!socket) return;
  try {
    socket.removeAllListeners();
    socket.disconnect();
  } catch {
    // Ignore teardown errors during unmount/logout.
  }
}
