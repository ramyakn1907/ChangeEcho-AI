import React from 'react';
import { CheckCircle2, X, AlertCircle } from 'lucide-react';
import { IconButton } from '../common/IconButton';

export interface ToastMessage {
  type: 'success' | 'error';
  message: string;
  actionLabel?: string;
  onAction?: () => void;
}

export const ToastNotification: React.FC<{
  toast: ToastMessage | null;
  onDismiss: () => void;
}> = ({ toast, onDismiss }) => {
  if (!toast) return null;
  const isSuccess = toast.type === 'success';

  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm shadow-lg ${
        isSuccess
          ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
          : 'border-rose-500/30 bg-rose-500/10 text-rose-200'
      }`}
    >
      <div className="flex items-center gap-2.5">
        {isSuccess ? (
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
        ) : (
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
        )}
        <span>{toast.message}</span>
      </div>
      <div className="flex items-center gap-2">
        {toast.actionLabel && toast.onAction && (
          <button
            type="button"
            onClick={toast.onAction}
            className="text-xs font-semibold underline hover:text-white"
          >
            {toast.actionLabel}
          </button>
        )}
        <IconButton label="Dismiss notification" onClick={onDismiss}>
          <X className="h-3.5 w-3.5" />
        </IconButton>
      </div>
    </div>
  );
};
