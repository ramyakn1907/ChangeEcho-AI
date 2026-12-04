import React from 'react';

export interface MetricCardProps {
  label: string;
  value: string | number | null;
  helperText?: string;
  unavailable?: boolean;
  loading?: boolean;
  icon?: React.ReactNode;
}

export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  helperText,
  unavailable = false,
  loading = false,
  icon,
}) => (
  <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4">
    <div className="flex items-center justify-between gap-2">
      <p className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</p>
      {icon && <span className="text-slate-400">{icon}</span>}
    </div>
    <div className="mt-2">
      {loading ? (
        <div className="h-7 w-20 animate-pulse rounded bg-slate-800" />
      ) : unavailable || value === null ? (
        <p className="text-sm font-medium text-slate-400">Unavailable</p>
      ) : (
        <p className="text-2xl font-semibold text-white">{value}</p>
      )}
    </div>
    {helperText && <p className="mt-1 text-xs text-slate-500">{helperText}</p>}
  </div>
);
