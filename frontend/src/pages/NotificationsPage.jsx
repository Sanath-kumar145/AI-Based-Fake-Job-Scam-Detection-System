import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  Bell,
  CheckCheck,
  CheckCircle2,
  ExternalLink,
  Info,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import { useData } from '../context/DataContext';
import { formatRelativeTime } from '../utils/theme';

export default function NotificationsPage() {
  const {
    notifications,
    unreadCount,
    markNotificationRead,
    markAllNotificationsRead,
    deleteNotification,
  } = useData();
  const [filter, setFilter] = useState('all');

  const visible = notifications.filter((n) =>
    filter === 'unread' ? !n.read : true
  );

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
          onClick={markAllNotificationsRead}
          disabled={unreadCount === 0}
          className="btn-secondary self-start sm:self-auto"
        >
          <CheckCheck className="h-4 w-4" />
          <span>Mark all as read</span>
        </button>
      </div>

      {/* Filter Pills */}
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => setFilter('all')}
          className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
            filter === 'all'
              ? 'bg-[#4F46E5] text-white'
              : 'bg-white border border-[#E2E8F0] text-[#475569] hover:bg-[#F8FAFC]'
          }`}
        >
          All ({notifications.length})
        </button>
        <button
          type="button"
          onClick={() => setFilter('unread')}
          className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
            filter === 'unread'
              ? 'bg-[#4F46E5] text-white'
              : 'bg-white border border-[#E2E8F0] text-[#475569] hover:bg-[#F8FAFC]'
          }`}
        >
          Unread ({unreadCount})
        </button>
      </div>

      {/* List */}
      <div className="card divide-y divide-[#F1F5F9] overflow-hidden">
        {visible.length === 0 ? (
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
          visible.map((notif) => {
            const style = getTypeStyle(notif.type);
            const Icon = style.icon;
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
                        onClick={() => markNotificationRead(notif.id)}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-[#4F46E5] hover:underline"
                      >
                        Open details
                        <ExternalLink className="h-3 w-3" />
                      </Link>
                    )}
                    {!notif.read && (
                      <button
                        type="button"
                        onClick={() => markNotificationRead(notif.id)}
                        className="text-xs font-medium text-[#64748B] hover:text-[#0F172A]"
                      >
                        Mark as read
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => deleteNotification(notif.id)}
                      className="ml-auto inline-flex items-center gap-1 text-xs text-[#94A3B8] hover:text-[#EF4444] transition-colors"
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
    </div>
  );
}
