import React from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

// Mock AuthContext so we can deterministically control hydration, logout, and account switches.
let mockAuthState = {
  user: null,
  loading: true,
  isAuthenticated: false,
};

vi.mock('../src/context/AuthContext', () => ({
  useAuth: () => mockAuthState,
}));

// Mock socket.io-client to capture io() options and simulate server events & reconnects.
const socketInstances = [];
const ioMock = vi.fn((origin, options) => {
  const listeners = new Map();
  const socket = {
    origin,
    options,
    connected: false,
    connect: vi.fn(() => {
      socket.connected = true;
    }),
    disconnect: vi.fn(() => {
      socket.connected = false;
    }),
    removeAllListeners: vi.fn(() => {
      listeners.clear();
    }),
    on: vi.fn((event, handler) => {
      const list = listeners.get(event) || [];
      list.push(handler);
      listeners.set(event, list);
    }),
    emitServer(event, payload) {
      const list = listeners.get(event) || [];
      for (const fn of list) {
        fn(payload);
      }
    },
    listenerCount(event) {
      return (listeners.get(event) || []).length;
    },
  };
  socketInstances.push(socket);
  return socket;
});

vi.mock('socket.io-client', () => ({
  io: (...args) => ioMock(...args),
}));

import { clearAccessToken, setAccessToken } from '../src/services/apiClient';
import {
  createNotificationSocket,
  resolveSocketOrigin,
} from '../src/services/socketClient';
import * as notificationService from '../src/services/notificationService';
import { DataProvider, useData } from '../src/context/DataContext';
import NotificationsPage from '../src/pages/NotificationsPage';

function TestConsumer({ onReady }) {
  const data = useData();
  React.useEffect(() => {
    onReady(data);
  });
  return (
    <div>
      <span data-testid="unread-badge">{data.unreadCount}</span>
      <span data-testid="all-total">{data.notificationsAllTotal}</span>
      <span data-testid="page-total">{data.notificationsPagination.total}</span>
      <span data-testid="error-msg">{data.notificationsError}</span>
      <span data-testid="notif-ids">
        {data.notifications.map((n) => n.id).join(',')}
      </span>
    </div>
  );
}

describe('Phase 3 — React Socket.IO Real-Time Notifications', () => {
  beforeEach(() => {
    socketInstances.length = 0;
    ioMock.mockClear();
    localStorage.clear();
    clearAccessToken();
    mockAuthState = {
      user: { id: 'user-a', name: 'User A' },
      loading: false,
      isAuthenticated: true,
    };
    vi.restoreAllMocks();
    vi.spyOn(notificationService, 'getUnreadCount').mockResolvedValue(0);
    vi.spyOn(notificationService, 'getNotifications').mockResolvedValue({
      items: [],
      unreadCount: 0,
      pagination: { page: 1, limit: 20, total: 0, totalPages: 0 },
    });
  });

  it('socketClient sends JWT strictly via auth handshake callback (never query params) and refreshes token on reconnect', () => {
    setAccessToken('jwt_initial_tok');
    const socket = createNotificationSocket();
    expect(socket.options.path).toBe('/socket.io');
    expect(socket.options.query).toBeUndefined();
    expect(socket.options.reconnection).toBe(true);
    expect(socket.options.reconnectionAttempts).toBe(8);
    expect(socket.options.autoConnect).toBe(false);

    const cb = vi.fn();
    socket.options.auth(cb);
    expect(cb).toHaveBeenCalledWith({ token: 'jwt_initial_tok' });

    // Simulate token refresh before reconnect
    setAccessToken('jwt_refreshed_tok');
    const cb2 = vi.fn();
    socket.options.auth(cb2);
    expect(cb2).toHaveBeenCalledWith({ token: 'jwt_refreshed_tok' });

    // Origin resolution: strips /api for absolute URLs, returns undefined for relative/empty
    expect(resolveSocketOrigin('/api')).toBeUndefined();
    expect(resolveSocketOrigin('')).toBeUndefined();
    expect(resolveSocketOrigin('http://127.0.0.1:5000/api')).toBe(
      'http://127.0.0.1:5000'
    );
  });

  it('waits for auth hydration before connecting, then connects once authenticated', () => {
    setAccessToken('jwt_a');
    mockAuthState = { user: null, loading: true, isAuthenticated: false };
    let latest;
    const { rerender } = render(
      <DataProvider>
        <TestConsumer onReady={(d) => (latest = d)} />
      </DataProvider>
    );
    expect(socketInstances.length).toBe(0);

    mockAuthState = {
      user: { id: 'user-a', name: 'User A' },
      loading: false,
      isAuthenticated: true,
    };
    rerender(
      <DataProvider>
        <TestConsumer onReady={(d) => (latest = d)} />
      </DataProvider>
    );
    expect(socketInstances.length).toBe(1);
    expect(socketInstances[0].connect).toHaveBeenCalledTimes(1);
    expect(latest).toBeDefined();
  });

  it('handles notification:new, deduplicates overlapping REST/socket items, and updates badge immediately', async () => {
    setAccessToken('jwt_a');
    vi.spyOn(notificationService, 'getNotifications').mockResolvedValue({
      items: [
        {
          id: 'n1',
          type: 'info',
          title: 'Report Submitted',
          message: 'Queued.',
          link: '/results/a1',
          read: false,
          readAt: null,
          createdAt: '2026-12-31T06:00:00Z',
        },
      ],
      unreadCount: 1,
      pagination: { page: 1, limit: 20, total: 1, totalPages: 1 },
    });
    vi.spyOn(notificationService, 'getUnreadCount').mockResolvedValue(1);

    let ctx;
    render(
      <MemoryRouter>
        <DataProvider>
          <NotificationsPage />
          <TestConsumer onReady={(d) => (ctx = d)} />
        </DataProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByTestId('notif-ids').textContent).toBe('n1');
      expect(screen.getByTestId('unread-badge').textContent).toBe('1');
    });

    const socket = socketInstances[0];

    // Duplicate of n1 arriving from Socket.IO after REST already loaded it
    act(() => {
      socket.emitServer('notification:new', {
        notification: {
          id: 'n1',
          type: 'info',
          title: 'Report Submitted',
          message: 'Queued.',
          link: '/results/a1',
          read: false,
          read_at: null,
          created_at: '2026-12-31T06:00:00Z',
        },
        unread_count: 1,
      });
    });

    expect(screen.getByTestId('notif-ids').textContent).toBe('n1');
    expect(screen.getByTestId('all-total').textContent).toBe('1');
    expect(screen.getByTestId('page-total').textContent).toBe('1');

    // Brand-new notification n2 arrives in real time
    act(() => {
      socket.emitServer('notification:new', {
        notification: {
          id: 'n2',
          type: 'danger',
          title: 'Report Confirmed as Scam',
          message: 'Confirmed.',
          link: '/results/a1',
          read: false,
          read_at: null,
          created_at: '2026-12-31T06:05:00Z',
        },
        unread_count: 2,
      });
    });

    expect(screen.getByTestId('notif-ids').textContent).toBe('n2,n1');
    expect(screen.getByTestId('unread-badge').textContent).toBe('2');
    expect(screen.getByTestId('all-total').textContent).toBe('2');
    expect(screen.getByTestId('page-total').textContent).toBe('2');
    expect(ctx.notifications[0].title).toBe('Report Confirmed as Scam');
  });

  it('synchronizes read, read_all, and deleted events cleanly across tabs without double-decrementing', async () => {
    setAccessToken('jwt_a');
    vi.spyOn(notificationService, 'getNotifications').mockResolvedValue({
      items: [
        {
          id: 'n2',
          type: 'danger',
          title: 'Second',
          message: 'Msg 2',
          link: null,
          read: false,
          readAt: null,
          createdAt: '2026-12-31T06:05:00Z',
        },
        {
          id: 'n1',
          type: 'info',
          title: 'First',
          message: 'Msg 1',
          link: null,
          read: false,
          readAt: null,
          createdAt: '2026-12-31T06:00:00Z',
        },
      ],
      unreadCount: 2,
      pagination: { page: 1, limit: 20, total: 2, totalPages: 1 },
    });
    vi.spyOn(notificationService, 'getUnreadCount').mockResolvedValue(2);

    let ctx;
    render(
      <MemoryRouter>
        <DataProvider>
          <NotificationsPage />
          <TestConsumer onReady={(d) => (ctx = d)} />
        </DataProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByTestId('unread-badge').textContent).toBe('2');
    });

    const socket = socketInstances[0];

    // Single read from another tab
    act(() => {
      socket.emitServer('notification:read', {
        notification: {
          id: 'n1',
          type: 'info',
          title: 'First',
          message: 'Msg 1',
          link: null,
          read: true,
          read_at: '2026-12-31T06:10:00Z',
          created_at: '2026-12-31T06:00:00Z',
        },
        unread_count: 1,
      });
    });
    expect(screen.getByTestId('unread-badge').textContent).toBe('1');
    expect(ctx.notifications.find((n) => n.id === 'n1').read).toBe(true);

    // Read-all from another tab
    act(() => {
      socket.emitServer('notification:read_all', {
        modified_count: 1,
        unread_count: 0,
      });
    });
    expect(screen.getByTestId('unread-badge').textContent).toBe('0');
    expect(ctx.notifications.every((n) => n.read)).toBe(true);

    // Delete n2 synced twice (e.g., overlapping REST + socket) -> count drops only once
    act(() => {
      socket.emitServer('notification:deleted', { id: 'n2', unread_count: 0 });
      socket.emitServer('notification:deleted', { id: 'n2', unread_count: 0 });
    });
    expect(screen.getByTestId('notif-ids').textContent).toBe('n1');
    expect(screen.getByTestId('all-total').textContent).toBe('1');
    expect(screen.getByTestId('page-total').textContent).toBe('1');
  });

  it('reconciles unread count and open notifications page via REST on reconnect', async () => {
    setAccessToken('jwt_a');
    render(
      <MemoryRouter>
        <DataProvider>
          <NotificationsPage />
          <TestConsumer onReady={() => {}} />
        </DataProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(notificationService.getNotifications).toHaveBeenCalledTimes(1);
    });
    const initialUnreadCalls = notificationService.getUnreadCount.mock.calls.length;

    const socket = socketInstances[0];
    act(() => {
      socket.emitServer('connect');
    });

    await waitFor(() => {
      expect(notificationService.getUnreadCount.mock.calls.length).toBe(
        initialUnreadCalls + 1
      );
      expect(notificationService.getNotifications).toHaveBeenCalledTimes(2);
    });
  });

  it('silently falls back to REST on connect_error without displaying connection errors', async () => {
    setAccessToken('jwt_a');
    render(
      <MemoryRouter>
        <DataProvider>
          <NotificationsPage />
          <TestConsumer onReady={() => {}} />
        </DataProvider>
      </MemoryRouter>
    );

    const socket = socketInstances[0];
    act(() => {
      socket.emitServer('connect_error', new Error('WebSocket unavailable'));
    });

    await waitFor(() => {
      expect(screen.getByTestId('error-msg').textContent).toBe('');
    });
    expect(notificationService.getNotifications).toHaveBeenCalled();
  });

  it('disconnects cleanly on logout and account switch and ignores stale socket events', async () => {
    setAccessToken('jwt_a');
    const { rerender } = render(
      <DataProvider>
        <TestConsumer onReady={() => {}} />
      </DataProvider>
    );

    const socketA = socketInstances[0];
    expect(socketA.connect).toHaveBeenCalledTimes(1);

    // Switch to User B
    setAccessToken('jwt_b');
    mockAuthState = {
      user: { id: 'user-b', name: 'User B' },
      loading: false,
      isAuthenticated: true,
    };
    rerender(
      <DataProvider>
        <TestConsumer onReady={() => {}} />
      </DataProvider>
    );

    expect(socketA.removeAllListeners).toHaveBeenCalled();
    expect(socketA.disconnect).toHaveBeenCalled();
    expect(socketInstances.length).toBe(2);
    const socketB = socketInstances[1];
    expect(socketB.connect).toHaveBeenCalledTimes(1);

    // Stale emit on User A's socket must not affect User B
    act(() => {
      socketA.emitServer('notification:new', {
        notification: { id: 'stale-n', title: 'Leak', type: 'info', read: false },
        unread_count: 99,
      });
    });
    expect(screen.getByTestId('unread-badge').textContent).toBe('0');

    // Logout disconnects User B
    clearAccessToken();
    mockAuthState = { user: null, loading: false, isAuthenticated: false };
    rerender(
      <DataProvider>
        <TestConsumer onReady={() => {}} />
      </DataProvider>
    );
    expect(socketB.removeAllListeners).toHaveBeenCalled();
    expect(socketB.disconnect).toHaveBeenCalled();
  });
});
