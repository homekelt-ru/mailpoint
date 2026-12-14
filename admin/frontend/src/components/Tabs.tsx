import type { ReactNode } from 'react';
import { cn } from '../lib/utils';

export interface TabItem {
  id: string;
  label: string;
  icon?: ReactNode;
  count?: number;
}

export interface TabsProps {
  items: TabItem[];
  active: string;
  onChange: (id: string) => void;
  className?: string;
}

/** Вкладки в стиле подчёркивания (underline tabs). */
export function Tabs({ items, active, onChange, className }: TabsProps) {
  return (
    <div className={cn('flex items-center gap-1 overflow-x-auto border-b border-slate-200/80 dark:border-slate-800/80', className)}>
      {items.map((item) => {
        const isActive = item.id === active;
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => onChange(item.id)}
            className={cn(
              'relative inline-flex items-center gap-1.5 whitespace-nowrap px-3.5 py-2.5 text-sm font-medium transition-colors',
              isActive
                ? 'text-indigo-600 dark:text-indigo-300'
                : 'text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200',
            )}
          >
            {item.icon}
            {item.label}
            {item.count !== undefined ? (
              <span
                className={cn(
                  'rounded-full px-1.5 py-0.5 text-[10px] tabular-nums',
                  isActive
                    ? 'bg-indigo-500/12 text-indigo-600 dark:text-indigo-300'
                    : 'bg-slate-500/10 text-slate-500 dark:text-slate-400',
                )}
              >
                {item.count}
              </span>
            ) : null}
            <span
              className={cn(
                'absolute inset-x-2 -bottom-px h-0.5 rounded-full transition-colors',
                isActive ? 'bg-indigo-500' : 'bg-transparent',
              )}
            />
          </button>
        );
      })}
    </div>
  );
}
