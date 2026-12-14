import type { ReactNode } from 'react';
import { cn } from '../lib/utils';

export interface StatCardProps {
  label: string;
  value: string | number;
  icon: ReactNode;
  hint?: ReactNode;
  loading?: boolean;
  tone?: 'default' | 'accent' | 'warn' | 'danger' | 'success';
}

const toneClasses: Record<NonNullable<StatCardProps['tone']>, string> = {
  default: 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300',
  accent: 'bg-indigo-500/12 text-indigo-600 dark:bg-indigo-500/15 dark:text-indigo-300',
  warn: 'bg-amber-500/12 text-amber-600 dark:bg-amber-500/15 dark:text-amber-300',
  danger: 'bg-rose-500/12 text-rose-600 dark:bg-rose-500/15 dark:text-rose-300',
  success: 'bg-emerald-500/12 text-emerald-600 dark:bg-emerald-500/15 dark:text-emerald-300',
};

/** Карточка ключевого показателя с иконкой и подсказкой. */
export function StatCard({ label, value, icon, hint, loading = false, tone = 'default' }: StatCardProps) {
  return (
    <div className="group relative overflow-hidden rounded-2xl border border-slate-200/80 bg-white p-5 shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:shadow-panel dark:border-slate-800/80 dark:bg-slate-900/70">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
            {label}
          </p>
          {loading ? (
            <div className="mt-2.5 h-8 w-24 animate-pulse rounded-lg bg-slate-200/90 dark:bg-slate-700/70" />
          ) : (
            <p className="mt-2 truncate text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">
              {value}
            </p>
          )}
        </div>
        <div className={cn('flex h-10 w-10 shrink-0 items-center justify-center rounded-xl', toneClasses[tone])}>
          {icon}
        </div>
      </div>
      {hint ? (
        <div className="mt-2 text-xs text-slate-500 dark:text-slate-400">{hint}</div>
      ) : null}
    </div>
  );
}
