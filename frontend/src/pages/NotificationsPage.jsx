import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  Bell,
  CheckCheck,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Info,
  Loader2,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useData } from '../context/DataContext';
import { formatRelativeTime } from '../utils/theme';

const NOTIFICATIONS_PAGE_SIZE = 20;

export default function NotificationsPage() {
  const { loading: authLoading, isAuthenticated } = useAuth();
  const {
    notifications,
    notificationsPagination,
    notificationsAllTotal,
    notificationsLoading,
    notificationsError,
    unreadCount,
    refreshNotifications,
    setNotificationsViewActive,
    markNotificationRead,
    markAllNotificationsRead,
    deleteNotification,
  } = useData();

  const [filter, setFilter] = useState('all');
  const [page, setPage] = useState(1);
  const [busyId, setBusyId] = useState(null);
  const [markingAll, setMarkingAll] = useState(false);
  const [actionError, setActionError] = useState('');

  const loadPage = useCallback(() => {
    if (authLoading || !isAuthenticated) return;
    refreshNotifications({
      filter,
      page,
      limit: NOTIFICATIONS_PAGE_SIZE,
    }).catch(() => {
      // Error banner is driven by notificationsError in DataContext.
    });
  }, [authLoading, isAuthenticated, filter, page, refreshNotifications]);

  useEffect(() => {
    loadPage();
  }, [loadPage]);

  useEffect(() => {
    if (typeof setNotificationsViewActive !== 'function') return undefined;
    setNotificationsViewActive(true, {
      filter,
      page,
      limit: NOTIFICATIONS_PAGE_SIZE,
    });
    return () => {
      setNotificationsViewActive(false);
    };
  }, [filter, page, setNotificationsViewActive]);

  const handleFilterChange = (nextFilter) => {
    if (nextFilter === filter) return;
    setActionError('');
    setFilter(nextFilter);
    setPage(1);
  };

  const handleMarkRead = async (id) => {
    if (busyId || markingAll) return;
    setBusyId(id);
    setActionError('');
    try {
      await markNotificationRead(id);
      if (filter === 'unread') {
        await refreshNotifications({
          filter,
          page,
          limit: NOTIFICATIONS_PAGE_SIZE,
        });
      }
    } catch (err) {
      setActionError(err?.message || 'Unable to mark notification as read.');
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkAllRead = async () => {
    if (unreadCount === 0 || markingAll) return;
    setMarkingAll(true);
    setActionError('');
    try {
      await markAllNotificationsRead();
      if (filter === 'unread') {
        setPage(1);
        await refreshNotifications({
          filter: 'unread',
          page: 1,
          limit: NOTIFICATIONS_PAGE_SIZE,
        });
      }
    } catch (err) {
      setActionError(err?.message || 'Unable to mark all notifications as read.');
    } finally {
      setMarkingAll(false);
    }
  };

  const handleDelete = async (id) => {
    if (busyId || markingAll) return;
    setBusyId(id);
    setActionError('');
    try {
      await deleteNotification(id);
      if (notifications.length <= 1 && page > 1) {
        setPage((p) => Math.max(1, p - 1));
      } else {
        await refreshNotifications({
          filter,
          page,
          limit: NOTIFICATIONS_PAGE_SIZE,
        });
      }
    } catch (err) {
      setActionError(err?.message || 'Unable to delete notification.');
    } finally {
      setBusyId(null);
    }
  };

  const allCount =
    filter === 'all' ? notificationsPagination.total : notificationsAllTotal;
  const displayError = actionError || notificationsError;

  const getTypeStyle = (type) => {
    switch (type) {
      case 'danger':
        return { icon: ShieldAlert, bg: 'bg-[#FEF2F2]', text: 'text-[#EF4444]' };
      case 'warning':
        return { icon: AlertTriangle, bg: 'bg-[#FFFBEB]', text: 'text-[#F59E0B]' };
      case 'success':
        return { icon: CheckCircle2, bg: 'bg-[#ECFDF5]', text: 'text-[#10B981]' };
      default:
        return { icon: Info, bg: 'bg-[#EEF2FF]', text: 'text-[#4F46E5]' };
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-extrabold tracking-tight text-[#0F172A]">
              Notifications
            </h1>
            {unreadCount > 0 && (
              <span className="rounded-full bg-[#EF4444] px-2.5 py-0.5 text-xs font-bold text-white">
                {unreadCount} unread
              </span>
            )}
          </div>
          <p className="mt-1 text-sm text-[#475569]">
            Real-time alerts from job scans, threat updates, and submitted reports.
          </p>
        </div>

        <button
          type="button"
          onClick={handleMarkAllRead}
          disabled={unreadCount === 0 || markingAll}
          className="btn-secondary self-start sm:self-auto"
        >
          {markingAll ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <CheckCheck className="h-4 w-4" />
          )}
          <span>{markingAll ? 'Updating...' : 'Mark all as read'}</span>
        </button>
      </div>

      {/* Filter Pills */}
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => handleFilterChange('all')}
          className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
            filter === 'all'
              ? 'bg-[#4F46E5] text-white'
              : 'bg-white border border-[#E2E8F0] text-[#475569] hover:bg-[#F8FAFC]'
          }`}
        >
          All ({allCount})
        </button>
        <button
          type="button"
          onClick={() => handleFilterChange('unread')}
          className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
            filter === 'unread'
              ? 'bg-[#4F46E5] text-white'
              : 'bg-white border border-[#E2E8F0] text-[#475569] hover:bg-[#F8FAFC]'
          }`}
        >
          Unread ({unreadCount})
        </button>
      </div>

      {displayError && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-xs font-medium text-[#B91C1C]">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{displayError}</span>
          </div>
          <button
            type="button"
            onClick={() => {
              setActionError('');
              loadPage();
            }}
            className="rounded-lg border border-[#FECACA] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#B91C1C] hover:bg-[#FEF2F2]"
          >
            Retry
          </button>
        </div>
      )}

      {/* List */}
      <div className="card divide-y divide-[#F1F5F9] overflow-hidden">
        {notificationsLoading && notifications.length === 0 ? (
          <div className="p-12 flex flex-col items-center justify-center gap-2 text-sm text-[#475569]">
            <Loader2 className="h-6 w-6 animate-spin text-[#4F46E5]" />
            <span>Loading notifications...</span>
          </div>
        ) : notifications.length === 0 ? (
          <div className="p-12 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#F1F5F9] text-[#94A3B8]">
              <Bell className="h-6 w-6" />
            </div>
            <p className="mt-3 text-base font-bold text-[#0F172A]">
              You’re all caught up
            </p>
            <p className="mt-1 text-sm text-[#475569]">
              No {filter === 'unread' ? 'unread ' : ''}notifications to display right now.
            </p>
          </div>
        ) : (
          notifications.map((notif) => {
            const style = getTypeStyle(notif.type);
            const Icon = style.icon;
            const isBusy = busyId === notif.id || markingAll;
            return (
              <div
                key={notif.id}
                className={`p-5 flex items-start gap-4 transition-colors ${
                  notif.read ? 'bg-white' : 'bg-[#EEF2FF]/35'
                }`}
              >
                <div
                  className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${style.bg} ${style.text}`}
                >
                  <Icon className="h-5 w-5" />
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <h3 className="text-sm font-bold text-[#0F172A]">
                        {notif.title}
                      </h3>
                      {!notif.read && (
                        <span className="h-2 w-2 rounded-full bg-[#4F46E5]" />
                      )}
                    </div>
                    <span className="text-xs text-[#64748B]">
                      {formatRelativeTime(notif.createdAt)}
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-[#475569] leading-relaxed">
                    {notif.message}
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-3">
                    {notif.link && (
                      <Link
                        to={notif.link}
                        onClick={() => {
                          if (!notif.read) {
                            markNotificationRead(notif.id).catch(() => {});
                          }
                        }}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-[#4F46E5] hover:underline"
                      >
                        Open details
                        <ExternalLink className="h-3 w-3" />
                      </Link>
                    )}
                    {!notif.read && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleMarkRead(notif.id)}
                        className="text-xs font-medium text-[#64748B] hover:text-[#0F172A] disabled:opacity-50"
                      >
                        {busyId === notif.id ? 'Updating...' : 'Mark as read'}
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleDelete(notif.id)}
                      className="ml-auto inline-flex items-center gap-1 text-xs text-[#94A3B8] hover:text-[#EF4444] transition-colors disabled:opacity-50"
                      aria-label="Delete notification"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>

      {notificationsPagination.totalPages > 1 && (
        <div className="flex items-center justify-between text-xs text-[#475569]">
          <span>
            Page{' '}
            <span className="font-semibold text-[#0F172A]">
              {notificationsPagination.page}
            </span>{' '}
            of{' '}
            <span className="font-semibold text-[#0F172A]">
              {notificationsPagination.totalPages}
            </span>
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1 || notificationsLoading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 font-semibold text-[#0F172A] hover:bg-[#F1F5F9] disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={
                page >= notificationsPagination.totalPages || notificationsLoading
              }
              onClick={() =>
                setPage((p) =>
                  Math.min(notificationsPagination.totalPages, p + 1)
                )
              }
              className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1.5 font-semibold text-[#0F172A] hover:bg-[#F1F5F9] disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
