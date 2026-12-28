import React, { useEffect, useState } from 'react';
import { getRiskMeta } from '../utils/theme';

export default function RiskGauge({ score = 0, size = 196, strokeWidth = 14 }) {
  const [animatedScore, setAnimatedScore] = useState(0);
  const clamped = Math.max(0, Math.min(100, Number(score) || 0));
  const meta = getRiskMeta(clamped);

  useEffect(() => {
    const raf = requestAnimationFrame(() => {
      setAnimatedScore(clamped);
    });
    return () => cancelAnimationFrame(raf);
  }, [clamped]);

  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference - (animatedScore / 100) * circumference;

  return (
    <div
      className="relative inline-flex items-center justify-center"
      style={{ width: size, height: size }}
    >
      <svg
        width={size}
        height={size}
        className="-rotate-90 transform"
        aria-label={`Fraud risk score ${clamped} out of 100`}
      >
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#E2E8F0"
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={meta.color}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          style={{
            transition: 'stroke-dashoffset 850ms cubic-bezier(0.22, 1, 0.36, 1)',
          }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center px-3">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
          Risk Score
        </span>
        <span
          className="text-4xl font-extrabold tracking-tight tabular-nums leading-none mt-1"
          style={{ color: meta.color }}
        >
          {clamped}
        </span>
        <span className="text-xs font-medium text-[#64748B] mt-1">out of 100</span>
      </div>
    </div>
  );
}
