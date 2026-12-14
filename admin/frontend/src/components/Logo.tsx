import { Mail } from 'lucide-react';
import { cn } from '../lib/utils';

export interface LogoProps {
  compact?: boolean;
  className?: string;
}

/** Логотип MailPoint. */
export function Logo({ compact = false, className }: LogoProps) {
  return (
    <div className={cn('flex items-center gap-2.5', className)}>
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-sky-500 text-white shadow-glow">
        <Mail className="h-[18px] w-[18px]" />
      </div>
      {!compact ? (
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold tracking-tight text-slate-900 dark:text-white">
            MailPoint
          </div>
          <div className="truncate text-[10px] font-medium uppercase tracking-widest text-slate-400 dark:text-slate-500">
            Admin
          </div>
        </div>
      ) : null}
    </div>
  );
}
