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

  // Immediately clear user-specific analysis, report, and notification state on logout or account switch.
  useEffect(() => {
    requestSeqRef.current += 1;
    reportSeqRef.current += 1;
    notifSeqRef.current += 1;
    unreadSeqRef.current += 1;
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
    setNotifications((prev) => prev.filter((n) => n.id !== id));
    setNotificationsPagination((prev) => ({
      ...prev,
      total: Math.max(0, prev.total - 1),
    }));
    setNotificationsAllTotal((prev) => Math.max(0, prev - 1));
    if (wasUnread) {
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
