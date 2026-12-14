import { cn } from '../lib/utils';
import { CopyButton } from './CopyButton';

export interface CodeBlockProps {
  code: string;
  copyable?: boolean;
  wrap?: boolean;
  className?: string;
  /** Подсветить блок как проблемный (например, непроверенная DNS-запись). */
  tone?: 'default' | 'error' | 'ok';
}

/** Моноширинный блок кода/записи с кнопкой копирования. */
export function CodeBlock({ code, copyable = true, wrap = true, className, tone = 'default' }: CodeBlockProps) {
  return (
    <div
      className={cn(
        'group relative rounded-lg border px-3 py-2 pr-10',
        tone === 'default' &&
          'border-slate-200/80 bg-slate-50 dark:border-slate-800 dark:bg-slate-950/60',
        tone === 'error' &&
          'border-rose-500/30 bg-rose-500/5 dark:border-rose-500/25 dark:bg-rose-500/5',
        tone === 'ok' &&
          'border-emerald-500/25 bg-emerald-500/5 dark:border-emerald-500/20 dark:bg-emerald-500/5',
        className,
      )}
    >
      <pre
        className={cn(
          'font-mono text-[11px] leading-relaxed text-slate-700 dark:text-slate-300',
          wrap ? 'whitespace-pre-wrap break-all' : 'overflow-x-auto whitespace-pre',
        )}
      >
        {code}
      </pre>
      {copyable ? (
        <div className="absolute right-1.5 top-1.5">
          <CopyButton value={code} />
        </div>
      ) : null}
    </div>
  );
}
