import { Inbox } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '../lib/utils';

export interface Column<T> {
  key: string;
  header: ReactNode;
  render: (row: T) => ReactNode;
  className?: string;
  /** Скрыть колонку на узких экранах. */
  hideBelow?: 'sm' | 'md' | 'lg' | 'xl';
}

export interface DataTableProps<T> {
  columns: Column<T>[];
  data: T[];
  rowKey: (row: T) => string | number;
  loading?: boolean;
  onRowClick?: (row: T) => void;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyIcon?: ReactNode;
  skeletonRows?: number;
  tableClassName?: string;
}

const hideClasses: Record<NonNullable<Column<unknown>['hideBelow']>, string> = {
  sm: 'hidden sm:table-cell',
  md: 'hidden md:table-cell',
  lg: 'hidden lg:table-cell',
  xl: 'hidden xl:table-cell',
};

const skeletonWidths = ['w-24', 'w-32', 'w-16', 'w-40', 'w-20', 'w-28'];

/** Универсальная таблица со скелетоном загрузки и пустым состоянием. */
export function DataTable<T>({
  columns,
  data,
  rowKey,
  loading = false,
  onRowClick,
  emptyTitle = 'Нет данных',
  emptyDescription = 'Здесь появятся данные, когда они будут добавлены.',
  emptyIcon,
  skeletonRows = 5,
  tableClassName,
}: DataTableProps<T>) {
  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-card dark:border-slate-800/80 dark:bg-slate-900/60">
      <div className="overflow-x-auto">
        <table className={cn('min-w-full divide-y divide-slate-200 text-sm dark:divide-slate-800', tableClassName)}>
          <thead className="bg-slate-50/80 dark:bg-slate-800/40">
            <tr>
              {columns.map((column) => (
                <th
                  key={column.key}
                  scope="col"
                  className={cn(
                    'px-4 py-3 text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400',
                    column.hideBelow && hideClasses[column.hideBelow],
                    column.className,
                  )}
                >
                  {column.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
            {loading
              ? Array.from({ length: skeletonRows }, (_, rowIndex) => (
                  <tr key={`skeleton-${rowIndex}`} className="animate-pulse">
                    {columns.map((column, columnIndex) => (
                      <td
                        key={column.key}
                        className={cn(
                          'px-4 py-3.5',
                          column.hideBelow && hideClasses[column.hideBelow],
                          column.className,
                        )}
                      >
                        <div
                          className={cn(
                            'h-3.5 rounded-full bg-slate-200/90 dark:bg-slate-700/70',
                            skeletonWidths[(rowIndex + columnIndex) % skeletonWidths.length],
                          )}
                        />
                      </td>
                    ))}
                  </tr>
                ))
              : data.length === 0
                ? (
                    <tr>
                      <td colSpan={columns.length} className="px-4 py-14">
                        <div className="flex flex-col items-center justify-center gap-2 text-center">
                          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-400 dark:bg-slate-800 dark:text-slate-500">
                            {emptyIcon ?? <Inbox className="h-6 w-6" />}
                          </div>
                          <p className="text-sm font-semibold text-slate-700 dark:text-slate-200">{emptyTitle}</p>
                          <p className="max-w-sm text-xs text-slate-500 dark:text-slate-400">{emptyDescription}</p>
                        </div>
                      </td>
                    </tr>
                  )
                : data.map((row) => (
                    <tr
                      key={rowKey(row)}
                      onClick={onRowClick ? () => onRowClick(row) : undefined}
                      className={cn(
                        'transition-colors',
                        onRowClick && 'cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/40',
                      )}
                    >
                      {columns.map((column) => (
                        <td
                          key={column.key}
                          className={cn(
                            'px-4 py-3.5 align-middle text-slate-700 dark:text-slate-200',
                            column.hideBelow && hideClasses[column.hideBelow],
                            column.className,
                          )}
                        >
                          {column.render(row)}
                        </td>
                      ))}
                    </tr>
                  ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
