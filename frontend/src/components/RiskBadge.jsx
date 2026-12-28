import React from 'react';
import { AlertTriangle, CheckCircle2, ShieldAlert } from 'lucide-react';
import { getRiskMeta } from '../utils/theme';

export default function RiskBadge({ score, showScore = false, size = 'sm' }) {
  const meta = getRiskMeta(score);
  const Icon =
    meta.key === 'high'
      ? ShieldAlert
      : meta.key === 'suspicious'
      ? AlertTriangle
      : CheckCircle2;

  const sizeClass =
    size === 'lg'
      ? 'px-3.5 py-1.5 text-sm gap-2'
      : size === 'xs'
      ? 'px-2 py-0.5 text-[11px] gap-1'
      : 'px-2.5 py-1 text-xs gap-1.5';

  return (
    <span
      className={`inline-flex items-center font-semibold rounded-full border whitespace-nowrap ${meta.bgClass} ${meta.textClass} ${meta.borderClass} ${sizeClass}`}
    >
      <Icon className={size === 'lg' ? 'h-4 w-4' : 'h-3.5 w-3.5'} />
      <span>{meta.label}</span>
      {showScore && <span className="font-bold opacity-85">· {score}</span>}
    </span>
  );
}
