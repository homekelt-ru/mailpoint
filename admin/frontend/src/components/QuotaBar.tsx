import { cn, formatBytes } from '../lib/utils';

export interface QuotaBarProps {
  used: number;
  total: number;
  className?: string;
  showText?: boolean;
  size?: 'sm' | 'md';
}

/** Полоса использования квоты с цветовой индикацией. */
export function QuotaBar({ used, total, className, showText = true, size = 'md' }: QuotaBarProps) {
  const hasLimit = total > 0;
  const percent = hasLimit ? Math.min(100, Math.round((used / total) * 100)) : 0;
  const tone =
    !hasLimit ? 'bg-slate-400 dark:bg-slate-500' : percent >= 90 ? 'bg-rose-500' : percent >= 70 ? 'bg-amber-500' : 'bg-emerald-500';

  return (
    <div className={cn('space-y-1', className)}>
      {showText ? (
        <div className="flex items-center justify-between gap-2 text-[11px] text-slate-500 dark:text-slate-400">
          <span className="tabular-nums">{formatBytes(used)}</span>
          <span className="tabular-nums">
            {hasLimit ? `${percent}% · ${formatBytes(total)}` : 'без лимита'}
          </span>
        </div>
      ) : null}
      <div
        className={cn(
          'w-full overflow-hidden rounded-full bg-slate-200/80 dark:bg-slate-700/60',
          size === 'sm' ? 'h-1' : 'h-1.5',
        )}
        role="progressbar"
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className={cn('h-full rounded-full transition-all duration-500', tone)}
          style={{ width: hasLimit ? `${Math.max(percent, used > 0 ? 2 : 0)}%` : '0%' }}
        />
      </div>
    </div>
  );
}
