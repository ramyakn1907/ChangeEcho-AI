import React from 'react';
import type { BadgeVariant } from './Badge';

export const StatusIndicator: React.FC<{ label: string; variant: BadgeVariant }> = ({
  label,
  variant,
}) => {
  const dotClass =
    variant === 'success'
      ? 'bg-emerald-400'
      : variant === 'warning'
        ? 'bg-amber-400'
        : variant === 'error'
          ? 'bg-rose-400'
          : variant === 'info'
            ? 'bg-sky-400'
            : 'bg-slate-400';

  const boxClass =
    variant === 'success'
      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
      : variant === 'warning'
        ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
        : variant === 'error'
          ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
          : variant === 'info'
            ? 'bg-sky-500/15 text-sky-300 border-sky-500/30'
            : 'bg-slate-800 text-slate-300 border-slate-700';

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${boxClass}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dotClass}`} />
      {label}
    </span>
  );
};
