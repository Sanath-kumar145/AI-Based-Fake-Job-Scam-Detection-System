import React from 'react';
import { ShieldCheck } from 'lucide-react';

export default function BrandLogo({ collapsed = false, light = false }) {
  return (
    <div className="inline-flex items-center gap-2.5 select-none">
      <div
        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl shadow-sm ${
          light
            ? 'bg-white/15 text-white ring-1 ring-white/25'
            : 'bg-[#4F46E5] text-white'
        }`}
      >
        <ShieldCheck className="h-5 w-5" strokeWidth={2.2} />
      </div>
      {!collapsed && (
        <div className="leading-tight">
          <div
            className={`text-[15px] font-bold tracking-tight ${
              light ? 'text-white' : 'text-[#0F172A]'
            }`}
          >
            JobShield <span className={light ? 'text-indigo-200' : 'text-[#4F46E5]'}>AI</span>
          </div>
          <div
            className={`text-[10px] font-medium tracking-wide uppercase ${
              light ? 'text-indigo-100/80' : 'text-[#64748B]'
            }`}
          >
            Scam Detection
          </div>
        </div>
      )}
    </div>
  );
}
