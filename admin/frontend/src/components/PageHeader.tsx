import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { useTopbarTarget } from '../layouts/DashboardLayout';
import { cn } from '../lib/utils';

export interface PageHeaderProps {
  title: string;
  description?: string;
  actions?: ReactNode;
  children?: ReactNode;
  className?: string;
}

/**
 * Заголовок страницы. Кнопки-действия рендерятся в topbar (через портал),
 * а если цель недоступна — под заголовком.
 */
export function PageHeader({ title, description, actions, children, className }: PageHeaderProps) {
  const topbarTarget = useTopbarTarget();
  const actionsNode = actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null;

  return (
    <div className={cn('mb-6', className)}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">{title}</h1>
          {description ? (
            <p className="mt-1.5 max-w-2xl text-sm text-slate-500 dark:text-slate-400">{description}</p>
          ) : null}
        </div>
        {actionsNode && !topbarTarget ? actionsNode : null}
      </div>
      {children ? <div className="mt-4">{children}</div> : null}
      {actionsNode && topbarTarget ? createPortal(actionsNode, topbarTarget) : null}
    </div>
  );
}
