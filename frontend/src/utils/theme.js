/**
 * Centralized Design System & Risk Level Helpers
 */

export const THEME_COLORS = {
  bg: '#F8FAFC',
  card: '#FFFFFF',
  border: '#E2E8F0',
  primary: '#4F46E5',
  primaryHover: '#4338CA',
  textPrimary: '#0F172A',
  textSecondary: '#475569',
  genuine: '#10B981',
  suspicious: '#F59E0B',
  highRisk: '#EF4444',
};

export function getRiskMeta(score) {
  if (score >= 70) {
    return {
      key: 'high',
      label: 'High Risk',
      shortLabel: 'High Risk',
      color: '#EF4444',
      bgClass: 'bg-[#FEF2F2]',
      textClass: 'text-[#DC2626]',
      borderClass: 'border-[#FECACA]',
      dotClass: 'bg-[#EF4444]',
      barClass: 'bg-[#EF4444]',
      description: 'Strong fraud indicators detected. Do not share personal data or send money.',
    };
  }
  if (score >= 40) {
    return {
      key: 'suspicious',
      label: 'Suspicious',
      shortLabel: 'Suspicious',
      color: '#F59E0B',
      bgClass: 'bg-[#FFFBEB]',
      textClass: 'text-[#B45309]',
      borderClass: 'border-[#FDE68A]',
      dotClass: 'bg-[#F59E0B]',
      barClass: 'bg-[#F59E0B]',
      description: 'Unusual signals found. Verify company identity independently before applying.',
    };
  }
  return {
    key: 'genuine',
    label: 'Potentially Genuine',
    shortLabel: 'Genuine',
    color: '#10B981',
    bgClass: 'bg-[#ECFDF5]',
    textClass: 'text-[#047857]',
    borderClass: 'border-[#A7F3D0]',
    dotClass: 'bg-[#10B981]',
    barClass: 'bg-[#10B981]',
    description: 'Posting aligns with standard verified employer patterns. Proceed with normal caution.',
  };
}

export function formatDate(isoString) {
  if (!isoString) return '—';
  const date = new Date(isoString);
  return date.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

export function formatDateTime(isoString) {
  if (!isoString) return '—';
  const date = new Date(isoString);
  return date.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatRelativeTime(isoString) {
  const now = new Date('2026-12-28T15:25:00+05:30').getTime();
  const then = new Date(isoString).getTime();
  const diffMin = Math.max(1, Math.round((now - then) / 60000));
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.round(diffHr / 24);
  if (diffDay === 1) return 'Yesterday';
  if (diffDay < 30) return `${diffDay}d ago`;
  return formatDate(isoString);
}

/**
 * Highlights suspicious keywords inside a raw text string cleanly as segments.
 * Returns array of { text, flagged, phrase }.
 */
export function highlightKeywords(text, phrases = []) {
  if (!text || !phrases.length) return [{ text: text || '', flagged: false }];
  const sorted = [...phrases]
    .filter(Boolean)
    .sort((a, b) => b.length - a.length);
  if (!sorted.length) return [{ text, flagged: false }];

  const escaped = sorted.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const regex = new RegExp(`(${escaped.join('|')})`, 'gi');
  const parts = text.split(regex);
  const lowerSet = new Set(sorted.map((s) => s.toLowerCase()));

  return parts
    .filter((part) => part.length > 0)
    .map((part) => ({
      text: part,
      flagged: lowerSet.has(part.toLowerCase()),
    }));
}
