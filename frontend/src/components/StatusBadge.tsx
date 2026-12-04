import React from 'react';

interface StatusBadgeProps {
  label: string;
  variant: 'success' | 'warning' | 'error' | 'neutral';
}

const VARIANT_CLASSES: Record<StatusBadgeProps['variant'], string> = {
  success: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  warning: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  error: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  neutral: 'bg-slate-800 text-slate-300 border-slate-700',
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({ label, variant }) => {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${VARIANT_CLASSES[variant]}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          variant === 'success'
            ? 'bg-emerald-400'
            : variant === 'warning'
              ? 'bg-amber-400'
              : variant === 'error'
                ? 'bg-rose-400'
                : 'bg-slate-400'
        }`}
      />
      {label}
    </span>
  );
};
