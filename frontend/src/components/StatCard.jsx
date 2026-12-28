import React from 'react';

export default function StatCard({
  label,
  value,
  subtext,
  icon: Icon,
  accent = 'indigo',
  badge,
}) {
  const accentMap = {
    indigo: {
      iconBg: 'bg-[#EEF2FF]',
      iconText: 'text-[#4F46E5]',
      ring: 'ring-[#C7D2FE]/60',
    },
    emerald: {
      iconBg: 'bg-[#ECFDF5]',
      iconText: 'text-[#10B981]',
      ring: 'ring-[#A7F3D0]/60',
    },
    amber: {
      iconBg: 'bg-[#FFFBEB]',
      iconText: 'text-[#F59E0B]',
      ring: 'ring-[#FDE68A]/60',
    },
    red: {
      iconBg: 'bg-[#FEF2F2]',
      iconText: 'text-[#EF4444]',
      ring: 'ring-[#FECACA]/60',
    },
    slate: {
      iconBg: 'bg-[#F1F5F9]',
      iconText: 'text-[#475569]',
      ring: 'ring-[#E2E8F0]',
    },
  };

  const style = accentMap[accent] || accentMap.indigo;

  return (
    <div className="card-hover p-5 flex flex-col justify-between gap-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
            {label}
          </p>
          <p className="mt-1.5 text-3xl font-bold tracking-tight text-[#0F172A] tabular-nums">
            {value}
          </p>
        </div>
        {Icon && (
          <div
            className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ring-1 ${style.iconBg} ${style.iconText} ${style.ring}`}
          >
            <Icon className="h-5 w-5" />
          </div>
        )}
      </div>
      {(subtext || badge) && (
        <div className="flex items-center justify-between gap-2 pt-1 border-t border-[#F1F5F9]">
          <span className="text-xs text-[#475569]">{subtext}</span>
          {badge && (
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-[#EEF2FF] text-[#4F46E5] whitespace-nowrap">
              {badge}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
