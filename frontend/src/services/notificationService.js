import { apiRequest } from './apiClient';

/**
 * Map a backend snake_case notification object to the camelCase shape used by UI components.
 */
export function normalizeNotification(raw) {
  if (!raw || typeof raw !== 'object') return null;

  return {
    id: raw.id,
    type: raw.type || 'info',
    title: raw.title || '',
    message: raw.message || '',
    link: raw.link ?? null,
    read: Boolean(raw.read),
    readAt: raw.read_at ?? null,
    createdAt: raw.created_at || null,
  };
}

function normalizePagination(pagination, fallbackPage, fallbackLimit) {
  return {
    page: Number(pagination?.page ?? fallbackPage),
    limit: Number(pagination?.limit ?? fallbackLimit),
    total: Number(pagination?.total ?? 0),
    totalPages: Number(pagination?.total_pages ?? 0),
  };
}

export async function getNotifications({
  filter = 'all',
  page = 1,
  limit = 20,
} = {}) {
  const params = new URLSearchParams();
  params.set('filter', filter === 'unread' ? 'unread' : 'all');
  params.set('page', String(page));
  params.set('limit', String(limit));

  const response = await apiRequest(`/notifications?${params.toString()}`, {
    method: 'GET',
    auth: true,
  });

  const data = response?.data || {};
  return {
    items: Array.isArray(data.items)
      ? data.items.map(normalizeNotification).filter(Boolean)
      : [],
    unreadCount: Number(data.unread_count ?? 0),
    pagination: normalizePagination(data.pagination, page, limit),
  };
}

export async function getUnreadCount() {
  const response = await apiRequest('/notifications/unread-count', {
    method: 'GET',
    auth: true,
  });
  return Number(response?.data?.unread_count ?? 0);
}

export async function markNotificationRead(notificationId) {
  const response = await apiRequest(
    `/notifications/${encodeURIComponent(notificationId)}/read`,
    {
      method: 'PATCH',
      auth: true,
    }
  );
  return normalizeNotification(response?.data?.notification);
}

export async function markAllNotificationsRead() {
  const response = await apiRequest('/notifications/read-all', {
    method: 'POST',
    auth: true,
  });
  const data = response?.data || {};
  return {
    modifiedCount: Number(data.modified_count ?? 0),
    unreadCount: Number(data.unread_count ?? 0),
  };
}

export async function deleteNotification(notificationId) {
  const response = await apiRequest(
    `/notifications/${encodeURIComponent(notificationId)}`,
    {
      method: 'DELETE',
      auth: true,
    }
  );
  return response?.data?.id || notificationId;
}
