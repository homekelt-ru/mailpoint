import { Check, Copy, X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { cn } from '../lib/utils';

export interface CopyButtonProps {
  value: string;
  label?: string;
  className?: string;
  size?: 'sm' | 'md';
  /** Показывать текстовую подпись рядом с иконкой. */
  withLabel?: boolean;
}

/**
 * Копирование через выделение: для HTTP без TLS, где Clipboard API недоступен,
 * и для Safari, если он отклонил writeText. WebKit копирует только из
 * сфокусированного поля с явным диапазоном выделения; readonly не даёт
 * открыться экранной клавиатуре на iPad. Поле вставляется внутрь открытого
 * диалога, а фокус возвращается обратно, чтобы не сломать ловушку фокуса.
 */
function copyWithSelection(value: string, anchor: HTMLElement | null): boolean {
  const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const textarea = document.createElement('textarea');
  textarea.value = value;
  textarea.setAttribute('readonly', '');
  textarea.setAttribute('aria-hidden', 'true');
  Object.assign(textarea.style, {
    position: 'fixed',
    top: '0',
    left: '0',
    width: '1px',
    height: '1px',
    padding: '0',
    border: '0',
    opacity: '0',
    fontSize: '16px',
  });
  const host =
    anchor?.closest('[role="dialog"]') ?? previous?.closest('[role="dialog"]') ?? document.body;
  host.appendChild(textarea);
  let ok = false;
  try {
    textarea.focus({ preventScroll: true });
    textarea.select();
    textarea.setSelectionRange(0, value.length);
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  } finally {
    textarea.remove();
    previous?.focus({ preventScroll: true });
  }
  return ok;
}

/** Кнопка копирования значения в буфер обмена с подтверждением. */
export function CopyButton({ value, label = 'Копировать', className, size = 'sm', withLabel = false }: CopyButtonProps) {
  const [status, setStatus] = useState<'idle' | 'copied' | 'failed'>('idle');
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const copied = status === 'copied';

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const copy = useCallback(async (anchor: HTMLElement | null) => {
    // Синхронный запасной путь первым: до любого await пользовательская
    // активация ещё действует и в Safari, где Clipboard API может отказать.
    let ok = copyWithSelection(value, anchor);
    if (!ok && window.isSecureContext && navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(value);
        ok = true;
      } catch {
        ok = false;
      }
    }
    setStatus(ok ? 'copied' : 'failed');
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => setStatus('idle'), ok ? 1600 : 2400);
  }, [value]);

  const statusLabel =
    status === 'copied' ? 'Скопировано' : status === 'failed' ? 'Не удалось скопировать' : label;

  return (
    <button
      type="button"
      onClick={(event) => {
        event.stopPropagation();
        void copy(event.currentTarget);
      }}
      title={statusLabel}
      aria-label={statusLabel}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white text-slate-500 transition-colors hover:border-slate-300 hover:text-slate-800 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300 dark:hover:border-slate-600 dark:hover:text-white',
        size === 'sm' ? 'p-1.5' : 'px-2.5 py-1.5 text-xs',
        copied && 'border-emerald-500/40 text-emerald-600 dark:text-emerald-300',
        status === 'failed' && 'border-rose-500/40 text-rose-600 dark:text-rose-300',
        className,
      )}
    >
      {copied ? (
        <Check className="h-3.5 w-3.5" />
      ) : status === 'failed' ? (
        <X className="h-3.5 w-3.5" />
      ) : (
        <Copy className="h-3.5 w-3.5" />
      )}
      {withLabel ? <span className="text-xs font-medium">{statusLabel}</span> : null}
    </button>
  );
}
