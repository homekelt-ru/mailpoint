import type { ReactNode } from 'react';
import { cn } from '../lib/utils';

export type BadgeTone = 'ok' | 'warn' | 'error' | 'muted' | 'info' | 'accent';

export interface BadgeProps {
  tone?: BadgeTone;
  children: ReactNode;
  className?: string;
  dot?: boolean;
}

const toneClasses: Record<BadgeTone, string> = {
  ok: 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  warn: 'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  error: 'border-rose-500/25 bg-rose-500/10 text-rose-700 dark:text-rose-300',
  muted: 'border-slate-500/20 bg-slate-500/10 text-slate-600 dark:text-slate-300',
  info: 'border-sky-500/25 bg-sky-500/10 text-sky-700 dark:text-sky-300',
  accent: 'border-indigo-500/25 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300',
};

const dotClasses: Record<BadgeTone, string> = {
  ok: 'bg-emerald-500',
  warn: 'bg-amber-500',
  error: 'bg-rose-500',
  muted: 'bg-slate-400',
  info: 'bg-sky-500',
  accent: 'bg-indigo-500',
};

export function Badge({ tone = 'muted', children, className, dot = false }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium',
        toneClasses[tone],
        className,
      )}
    >
      {dot ? <span className={cn('h-1.5 w-1.5 rounded-full', dotClasses[tone])} /> : null}
      {children}
    </span>
  );
}
