import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from 'react';
import * as analysisService from '../services/analysisService';
import * as notificationService from '../services/notificationService';
import * as reportService from '../services/reportService';
import { getAccessToken } from '../services/apiClient';
import {
  createNotificationSocket,
  disconnectNotificationSocket,
} from '../services/socketClient';
import { useAuth } from './AuthContext';

const EMPTY_SUMMARY = {
  total: 0,
  genuine: 0,
  suspicious: 0,
  highRisk: 0,
  avgRiskScore: 0,
};

const EMPTY_NOTIFICATION_PAGINATION = {
  page: 1,
  limit: 20,
  total: 0,
  totalPages: 0,
};

const DataContext = createContext(null);

export function DataProvider({ children }) {
  const { user, loading: authLoading, isAuthenticated } = useAuth();
  const currentUserId = user?.id || null;

  // Real per-user analyses loaded strictly from the Flask API (never seeded mock data).
  const [analyses, setAnalyses] = useState([]);
  const [analysisSummary, setAnalysisSummary] = useState(EMPTY_SUMMARY);
  const [analysesLoading, setAnalysesLoading] = useState(false);
  const [analysesError, setAnalysesError] = useState('');
  const requestSeqRef = useRef(0);
  const reportSeqRef = useRef(0);
  const notifSeqRef = useRef(0);
  const unreadSeqRef = useRef(0);
  const activeSocketRef = useRef(null);
  const notifViewRef = useRef({
    active: false,
    filter: 'all',
    page: 1,
    limit: 20,
  });
  const seenNotifIdsRef = useRef(new Set());
  const deletedNotifIdsRef = useRef(new Set());
  const prevSessionKeyRef = useRef(`${currentUserId || ''}|${isAuthenticated}`);

  // Real per-user reports loaded strictly from the Flask API (never seeded mock data).
  const [reports, setReports] = useState([]);
  const [reportsLoading, setReportsLoading] = useState(false);
  const [reportsError, setReportsError] = useState('');

  // Real per-user notifications loaded strictly from the Flask API (never seeded mock data).
  const [notifications, setNotifications] = useState([]);
  const [notificationsPagination, setNotificationsPagination] = useState(
    EMPTY_NOTIFICATION_PAGINATION
  );
  const [notificationsAllTotal, setNotificationsAllTotal] = useState(0);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notificationsLoading, setNotificationsLoading] = useState(false);
  const [notificationsError, setNotificationsError] = useState('');

  // Immediately clear user-specific state on logout or account switch (skip initial mount
  // so child page effects that start fetching in the same commit are not invalidated).
  useEffect(() => {
    const nextKey = `${currentUserId || ''}|${isAuthenticated}`;
    if (prevSessionKeyRef.current === nextKey) {
      return;
    }
    prevSessionKeyRef.current = nextKey;
    requestSeqRef.current += 1;
    reportSeqRef.current += 1;
    notifSeqRef.current += 1;
    unreadSeqRef.current += 1;
    seenNotifIdsRef.current.clear();
    deletedNotifIdsRef.current.clear();
    if (activeSocketRef.current) {
      disconnectNotificationSocket(activeSocketRef.current);
      activeSocketRef.current = null;
    }
    setAnalyses([]);
    setAnalysisSummary(EMPTY_SUMMARY);
    setAnalysesError('');
    setAnalysesLoading(false);
    setReports([]);
    setReportsError('');
    setReportsLoading(false);
    setNotifications([]);
    setNotificationsPagination(EMPTY_NOTIFICATION_PAGINATION);
    setNotificationsAllTotal(0);
    setUnreadCount(0);
    setNotificationsError('');
    setNotificationsLoading(false);
  }, [currentUserId, isAuthenticated]);

  const refreshUnreadCount = useCallback(async () => {
    if (authLoading || !isAuthenticated) {
      setUnreadCount(0);
      return 0;
    }

    const seq = ++unreadSeqRef.current;
    try {
      const count = await notificationService.getUnreadCount();
      if (seq === unreadSeqRef.current) {
        setUnreadCount(count);
      }
      return count;
    } catch {
      return null;
    }
  }, [authLoading, isAuthenticated]);

  const refreshNotifications = useCallback(
    async ({ filter = 'all', page = 1, limit = 20 } = {}) => {
      if (authLoading || !isAuthenticated) {
        setNotifications([]);
        setNotificationsPagination(EMPTY_NOTIFICATION_PAGINATION);
        setNotificationsAllTotal(0);
        setUnreadCount(0);
        return null;
      }

      const seq = ++notifSeqRef.current;
      // Bump unreadSeqRef so an older in-flight unread-count call cannot overwrite fresher list data.
      unreadSeqRef.current += 1;
      setNotificationsLoading(true);
      setNotificationsError('');
      try {
        const result = await notificationService.getNotifications({
          filter,
          page,
          limit,
        });
        if (seq === notifSeqRef.current) {
          result.items.forEach((item) => {
            if (item?.id) seenNotifIdsRef.current.add(item.id);
          });
          setNotifications(result.items);
          setNotificationsPagination(result.pagination);
          setUnreadCount(result.unreadCount);
          if (filter === 'all') {
            setNotificationsAllTotal(result.pagination.total);
          }
        }
        return result;
      } catch (err) {
        if (seq === notifSeqRef.current) {
          // Preserve existing notifications on current page when refresh fails.
          setNotificationsError(err?.message || 'Unable to load notifications.');
        }
        throw err;
      } finally {
        if (seq === notifSeqRef.current) {
          setNotificationsLoading(false);
        }
      }
    },
    [authLoading, isAuthenticated]
  );

  const setNotificationsViewActive = useCallback((active, params = {}) => {
    notifViewRef.current = active
      ? {
          active: true,
          filter: params.filter === 'unread' ? 'unread' : 'all',
          page: Number(params.page || 1),
          limit: Number(params.limit || 20),
        }
      : {
          ...notifViewRef.current,
          active: false,
        };
  }, []);

  // Hydrate unread badge once auth is ready, and refresh lightly when the tab becomes visible.
  useEffect(() => {
    if (authLoading || !isAuthenticated) return undefined;
    refreshUnreadCount();

    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        refreshUnreadCount();
      }
    };
    document.addEventListener('visibilitychange', handleVisibilityChange);
    return () => {
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    };
  }, [authLoading, isAuthenticated, currentUserId, refreshUnreadCount]);

  // Real-time Socket.IO lifecycle scoped strictly to the authenticated user session.
  useEffect(() => {
    if (authLoading || !isAuthenticated || !currentUserId) {
      if (activeSocketRef.current) {
        disconnectNotificationSocket(activeSocketRef.current);
        activeSocketRef.current = null;
      }
      return undefined;
    }

    if (!getAccessToken()) {
      return undefined;
    }

    let disposed = false;
    if (activeSocketRef.current) {
      disconnectNotificationSocket(activeSocketRef.current);
      activeSocketRef.current = null;
    }

    const socket = createNotificationSocket();
    activeSocketRef.current = socket;

    const reconcileFromRest = () => {
      if (disposed) return;
      refreshUnreadCount();
      const view = notifViewRef.current;
      if (view.active) {
        refreshNotifications({
          filter: view.filter,
          page: view.page,
          limit: view.limit,
        }).catch(() => {
          // Silent fallback; existing REST error handling covers active page requests.
        });
      }
    };

    const handleNotificationNew = (payload) => {
      if (disposed) return;
      const incoming = notificationService.normalizeNotification(
        payload?.notification
      );
      if (!incoming?.id) return;

      const alreadySeen = seenNotifIdsRef.current.has(incoming.id);
      seenNotifIdsRef.current.add(incoming.id);

      const view = notifViewRef.current;
      const matchesActiveFilter = view.filter === 'all' || !incoming.read;
      if (view.active && view.page === 1 && matchesActiveFilter) {
        setNotifications((prev) => {
          if (prev.some((item) => item.id === incoming.id)) return prev;
          return [incoming, ...prev].slice(0, view.limit);
        });
      }

      if (!alreadySeen) {
        setNotificationsAllTotal((prev) => prev + 1);
        if (matchesActiveFilter) {
          setNotificationsPagination((prev) => {
            const nextTotal = prev.total + 1;
            const limit = Math.max(1, prev.limit || view.limit || 20);
            return {
              ...prev,
              total: nextTotal,
              totalPages: Math.ceil(nextTotal / limit),
            };
          });
        }
      }

      if (typeof payload?.unread_count === 'number') {
        unreadSeqRef.current += 1;
        setUnreadCount(Math.max(0, payload.unread_count));
      } else if (!alreadySeen && !incoming.read) {
        setUnreadCount((prev) => prev + 1);
      }
    };

    const handleNotificationRead = (payload) => {
      if (disposed) return;
      const updated = notificationService.normalizeNotification(
        payload?.notification
      );
      const targetId = updated?.id || payload?.id;
      if (!targetId) return;

      const view = notifViewRef.current;
      setNotifications((prev) => {
        if (view.active && view.filter === 'unread') {
          return prev.filter((item) => item.id !== targetId);
        }
        return prev.map((item) =>
          item.id === targetId
            ? updated || {
                ...item,
                read: true,
                readAt: item.readAt || new Date().toISOString(),
              }
            : item
        );
      });

      if (typeof payload?.unread_count === 'number') {
        unreadSeqRef.current += 1;
        setUnreadCount(Math.max(0, payload.unread_count));
      }
    };

    const handleNotificationReadAll = (payload) => {
      if (disposed) return;
      unreadSeqRef.current += 1;
      setUnreadCount(
        typeof payload?.unread_count === 'number'
          ? Math.max(0, payload.unread_count)
          : 0
      );

      const view = notifViewRef.current;
      if (view.active && view.filter === 'unread') {
        setNotifications([]);
        setNotificationsPagination((prev) => ({
          ...prev,
          total: 0,
          totalPages: 0,
        }));
      } else {
        setNotifications((prev) =>
          prev.map((item) => ({
            ...item,
            read: true,
            readAt: item.readAt || new Date().toISOString(),
          }))
        );
      }
    };

    const handleNotificationDeleted = (payload) => {
      if (disposed) return;
      const deletedId = payload?.id;
      if (!deletedId) return;

      const alreadyHandled = deletedNotifIdsRef.current.has(deletedId);
      deletedNotifIdsRef.current.add(deletedId);

      setNotifications((prev) => prev.filter((item) => item.id !== deletedId));
      if (!alreadyHandled) {
        setNotificationsAllTotal((prev) => Math.max(0, prev - 1));
        setNotificationsPagination((prev) => {
          const nextTotal = Math.max(0, prev.total - 1);
          const limit = Math.max(1, prev.limit || notifViewRef.current.limit || 20);
          return {
            ...prev,
            total: nextTotal,
            totalPages: nextTotal > 0 ? Math.ceil(nextTotal / limit) : 0,
          };
        });
      }

      if (typeof payload?.unread_count === 'number') {
        unreadSeqRef.current += 1;
        setUnreadCount(Math.max(0, payload.unread_count));
      }
    };

    socket.on('connect', reconcileFromRest);
    socket.on('connect_error', () => {
      // Silently fall back to REST without surfacing connection error banners.
    });
    socket.on('notification:new', handleNotificationNew);
    socket.on('notification:read', handleNotificationRead);
    socket.on('notification:read_all', handleNotificationReadAll);
    socket.on('notification:deleted', handleNotificationDeleted);

    try {
      socket.connect();
    } catch {
      // Preserve existing REST functionality when Socket.IO cannot initialize.
    }

    return () => {
      disposed = true;
      disconnectNotificationSocket(socket);
      if (activeSocketRef.current === socket) {
        activeSocketRef.current = null;
      }
    };
  }, [
    authLoading,
    isAuthenticated,
    currentUserId,
    refreshUnreadCount,
    refreshNotifications,
  ]);

  const refreshAnalyses = useCallback(
    async (params = { page: 1, limit: 6 }) => {
      if (!isAuthenticated) {
        setAnalyses([]);
        setAnalysisSummary(EMPTY_SUMMARY);
        return null;
      }

      const seq = ++requestSeqRef.current;
      setAnalysesLoading(true);
      setAnalysesError('');
      try {
        const result = await analysisService.getAnalyses(params);
        if (seq === requestSeqRef.current) {
          setAnalyses(result.items);
          setAnalysisSummary(result.summary);
        }
        return result;
      } catch (err) {
        if (seq === requestSeqRef.current) {
          setAnalysesError(err?.message || 'Unable to load analyses.');
        }
        throw err;
      } finally {
        if (seq === requestSeqRef.current) {
          setAnalysesLoading(false);
        }
      }
    },
    [isAuthenticated]
  );

  const createAnalysis = useCallback(async (payload) => {
    const result = await analysisService.createAnalysis(payload);
    if (result) {
      setAnalyses((prev) => [result, ...prev.filter((item) => item.id !== result.id)].slice(0, 6));
      setAnalysisSummary((prev) => {
        const nextTotal = prev.total + 1;
        const nextGenuine = prev.genuine + (result.riskScore < 40 ? 1 : 0);
        const nextSuspicious =
          prev.suspicious + (result.riskScore >= 40 && result.riskScore < 70 ? 1 : 0);
        const nextHighRisk = prev.highRisk + (result.riskScore >= 70 ? 1 : 0);
        const nextAvg = Math.round(
          (prev.avgRiskScore * prev.total + result.riskScore) / nextTotal
        );
        return {
          total: nextTotal,
          genuine: nextGenuine,
          suspicious: nextSuspicious,
          highRisk: nextHighRisk,
          avgRiskScore: nextAvg,
        };
      });
    }
    return result;
  }, []);

  const deleteAnalysis = useCallback(
    async (analysisId) => {
      const response = await analysisService.deleteAnalysis(analysisId);
      setAnalyses((prev) => prev.filter((item) => item.id !== analysisId));
      // Re-sync exact counts from backend.
      try {
        await refreshAnalyses({ page: 1, limit: 6 });
      } catch {
        // Ignore background refresh error; caller handles UI feedback.
      }
      return response;
    },
    [refreshAnalyses]
  );

  const getAnalysisById = useCallback(
    (id) => analyses.find((a) => a.id === id) || null,
    [analyses]
  );

  const markAnalysisReported = useCallback((analysisId) => {
    if (!analysisId) return;
    setAnalyses((prev) =>
      prev.map((a) => (a.id === analysisId ? { ...a, reported: true } : a))
    );
  }, []);

  const refreshMyReports = useCallback(
    async (params = { page: 1, limit: 10 }) => {
      if (!isAuthenticated) {
        setReports([]);
        return null;
      }

      const seq = ++reportSeqRef.current;
      setReportsLoading(true);
      setReportsError('');
      try {
        const result = await reportService.getMyReports(params);
        if (seq === reportSeqRef.current) {
          setReports(result.items);
        }
        return result;
      } catch (err) {
        if (seq === reportSeqRef.current) {
          setReportsError(err?.message || 'Unable to load reports.');
        }
        throw err;
      } finally {
        if (seq === reportSeqRef.current) {
          setReportsLoading(false);
        }
      }
    },
    [isAuthenticated]
  );

  const submitReport = useCallback(
    async (payload) => {
      const created = await reportService.submitReport(payload);
      if (created) {
        setReports((prev) => [
          created,
          ...prev.filter((item) => item.id !== created.id),
        ]);
      }
      if (payload?.analysis_id) {
        markAnalysisReported(payload.analysis_id);
      }
      // Backend auto-creates a confirmation notification on successful report submission.
      refreshUnreadCount();
      return created;
    },
    [markAnalysisReported, refreshUnreadCount]
  );

  const markNotificationRead = useCallback(async (id) => {
    const seq = ++unreadSeqRef.current;
    const updated = await notificationService.markNotificationRead(id);
    if (seq !== unreadSeqRef.current) {
      return updated;
    }

    let wasUnread = false;
    setNotifications((prev) =>
      prev.map((n) => {
        if (n.id === id) {
          if (!n.read) wasUnread = true;
          return updated || { ...n, read: true };
        }
        return n;
      })
    );
    if (wasUnread) {
      setUnreadCount((prev) => Math.max(0, prev - 1));
    } else {
      refreshUnreadCount();
    }
    return updated;
  }, [refreshUnreadCount]);

  const markAllNotificationsRead = useCallback(async () => {
    unreadSeqRef.current += 1;
    const result = await notificationService.markAllNotificationsRead();
    setNotifications((prev) =>
      prev.map((n) => ({
        ...n,
        read: true,
        readAt: n.readAt || new Date().toISOString(),
      }))
    );
    setUnreadCount(result.unreadCount);
    return result;
  }, []);

  const deleteNotification = useCallback(async (id) => {
    let wasUnread = false;
    setNotifications((prev) => {
      const target = prev.find((n) => n.id === id);
      if (target && !target.read) wasUnread = true;
      return prev;
    });

    await notificationService.deleteNotification(id);
    const alreadyDeleted = deletedNotifIdsRef.current.has(id);
    deletedNotifIdsRef.current.add(id);
    setNotifications((prev) => prev.filter((n) => n.id !== id));
    if (!alreadyDeleted) {
      setNotificationsPagination((prev) => {
        const nextTotal = Math.max(0, prev.total - 1);
        const limit = Math.max(1, prev.limit || notifViewRef.current.limit || 20);
        return {
          ...prev,
          total: nextTotal,
          totalPages: nextTotal > 0 ? Math.ceil(nextTotal / limit) : 0,
        };
      });
      setNotificationsAllTotal((prev) => Math.max(0, prev - 1));
    }
    if (wasUnread && !alreadyDeleted) {
      setUnreadCount((prev) => Math.max(0, prev - 1));
    }
    refreshUnreadCount();
  }, [refreshUnreadCount]);

  return (
    <DataContext.Provider
      value={{
        analyses,
        analysisSummary,
        analysesLoading,
        analysesError,
        reports,
        reportsLoading,
        reportsError,
        notifications,
        notificationsPagination,
        notificationsAllTotal,
        notificationsLoading,
        notificationsError,
        unreadCount,
        refreshAnalyses,
        createAnalysis,
        deleteAnalysis,
        getAnalysisById,
        markAnalysisReported,
        refreshMyReports,
        submitReport,
        refreshNotifications,
        refreshUnreadCount,
        setNotificationsViewActive,
        markNotificationRead,
        markAllNotificationsRead,
        deleteNotification,
      }}
    >
      {children}
    </DataContext.Provider>
  );
}

export function useData() {
  const ctx = useContext(DataContext);
  if (!ctx) throw new Error('useData must be used inside DataProvider');
  return ctx;
}
