import { Moon, Sun } from 'lucide-react';
import { useTheme } from '../store/theme';
import { cn } from '../lib/utils';

export interface ThemeToggleProps {
  className?: string;
  withLabel?: boolean;
}

/** Переключатель тёмной/светлой темы. */
export function ThemeToggle({ className, withLabel = false }: ThemeToggleProps) {
  const { theme, toggle } = useTheme();
  const isDark = theme === 'dark';

  return (
    <button
      type="button"
      onClick={toggle}
      title={isDark ? 'Включить светлую тему' : 'Включить тёмную тему'}
      aria-label={isDark ? 'Включить светлую тему' : 'Включить тёмную тему'}
      className={cn(
        'inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2 text-slate-500 transition-colors hover:border-slate-300 hover:text-slate-800',
        'dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300 dark:hover:border-slate-600 dark:hover:text-white',
        withLabel && 'w-full justify-start px-2.5 text-xs font-medium',
        className,
      )}
    >
      {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      {withLabel ? <span>{isDark ? 'Светлая тема' : 'Тёмная тема'}</span> : null}
    </button>
  );
}
