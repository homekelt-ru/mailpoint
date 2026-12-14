import { CheckCircle2, Info, TriangleAlert, X, XCircle } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '../lib/utils';

export type ToastType = 'success' | 'error' | 'info' | 'warning';

export interface ToastItemData {
  id: number;
  type: ToastType;
  message: string;
}

const typeStyles: Record<ToastType, { icon: ReactNode; classes: string; accent: string }> = {
  success: {
    icon: <CheckCircle2 className="h-[18px] w-[18px]" />,
    classes: 'border-emerald-500/30 bg-emerald-50 text-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-200',
    accent: 'text-emerald-500',
  },
  error: {
    icon: <XCircle className="h-[18px] w-[18px]" />,
    classes: 'border-rose-500/30 bg-rose-50 text-rose-700 dark:bg-rose-950/70 dark:text-rose-200',
    accent: 'text-rose-500',
  },
  warning: {
    icon: <TriangleAlert className="h-[18px] w-[18px]" />,
    classes: 'border-amber-500/30 bg-amber-50 text-amber-700 dark:bg-amber-950/70 dark:text-amber-200',
    accent: 'text-amber-500',
  },
  info: {
    icon: <Info className="h-[18px] w-[18px]" />,
    classes: 'border-sky-500/30 bg-sky-50 text-sky-700 dark:bg-sky-950/70 dark:text-sky-200',
    accent: 'text-sky-500',
  },
};

export function ToastItem({
  toast,
  onDismiss,
}: {
  toast: ToastItemData;
  onDismiss: (id: number) => void;
}) {
  const style = typeStyles[toast.type];
  return (
    <div
      role="status"
      className={cn(
        'pointer-events-auto flex w-full max-w-sm items-start gap-2.5 rounded-xl border p-3 shadow-panel backdrop-blur-md animate-toast-in',
        style.classes,
      )}
    >
      <span className={cn('mt-0.5 shrink-0', style.accent)}>{style.icon}</span>
      <p className="flex-1 break-words text-sm font-medium leading-snug">{toast.message}</p>
      <button
        type="button"
        onClick={() => onDismiss(toast.id)}
        className="shrink-0 rounded-md p-0.5 opacity-60 transition-opacity hover:opacity-100"
        aria-label="Закрыть уведомление"
      >
        <X className="h-4 w-4" />
      </button>
    </div>
  );
}

export function ToastContainer({
  toasts,
  onDismiss,
}: {
  toasts: ToastItemData[];
  onDismiss: (id: number) => void;
}) {
  return (
    <div className="pointer-events-none fixed right-4 top-4 z-[100] flex w-full max-w-sm flex-col gap-2 sm:right-6 sm:top-6">
      {toasts.map((toast) => (
        <ToastItem key={toast.id} toast={toast} onDismiss={onDismiss} />
      ))}
    </div>
  );
}
