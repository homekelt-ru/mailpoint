import { AlertTriangle, Clock, RefreshCw, Send, Trash2, Zap } from 'lucide-react';
import { useEffect, useState } from 'react';
import { queueApi, useFetch } from '../api/hooks';
import type { QueueItem } from '../api/types';
import { Badge } from '../components/Badge';
import { Button } from '../components/Button';
import { Card, CardBody } from '../components/Card';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { DataTable, type Column } from '../components/DataTable';
import { PageHeader } from '../components/PageHeader';
import { canEdit, formatBytes, formatDateTime } from '../lib/utils';
import { useAuth } from '../store/auth';
import { useToast } from '../store/toast';

const AUTO_REFRESH_MS = 15000;

/** Очередь почты: просмотр, обновление, flush и удаление писем. */
export function Queue() {
  const { user } = useAuth();
  const toast = useToast();
  const editable = canEdit(user?.role);

  const { data, loading, error, refetch } = useFetch(() => queueApi.list(), []);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [flushOpen, setFlushOpen] = useState(false);
  const [deleting, setDeleting] = useState<QueueItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);

  // Автообновление раз в 15 секунд.
  useEffect(() => {
    if (!autoRefresh) return;
    const timer = setInterval(() => {
      refetch();
    }, AUTO_REFRESH_MS);
    return () => clearInterval(timer);
  }, [autoRefresh, refetch]);

  useEffect(() => {
    if (!loading) setUpdatedAt(new Date());
  }, [loading]);

  async function handleFlush() {
    setBusy(true);
    try {
      await queueApi.flush();
      toast.success('Очередь сброшена: все письма поставлены в отправку');
      setFlushOpen(false);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось сбросить очередь');
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete() {
    if (!deleting) return;
    setBusy(true);
    try {
      await queueApi.remove(deleting.id);
      toast.success(`Письмо ${deleting.id} удалено из очереди`);
      setDeleting(null);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось удалить письмо');
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<QueueItem>[] = [
    {
      key: 'id',
      header: 'ID',
      className: 'w-32',
      render: (row) => (
        <span className="font-mono text-xs text-slate-500 dark:text-slate-300">{row.id}</span>
      ),
    },
    {
      key: 'sender',
      header: 'Отправитель',
      render: (row) => (
        <span className="font-mono text-xs text-slate-800 dark:text-slate-100">{row.sender || '—'}</span>
      ),
    },
    {
      key: 'recipients',
      header: 'Получатели',
      hideBelow: 'sm',
      render: (row) => (
        <div className="flex max-w-md flex-wrap items-center gap-1">
          {row.recipients.length === 0 ? (
            <span className="text-xs text-slate-400">—</span>
          ) : (
            row.recipients.map((recipient) => (
              <span
                key={recipient}
                className="rounded-md border border-slate-200/80 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-600 dark:border-slate-700/80 dark:bg-slate-800/60 dark:text-slate-300"
              >
                {recipient}
              </span>
            ))
          )}
        </div>
      ),
    },
    {
      key: 'size',
      header: 'Размер',
      hideBelow: 'md',
      className: 'w-24',
      render: (row) => <span className="tabular-nums text-xs">{formatBytes(row.size)}</span>,
    },
    {
      key: 'arrival',
      header: 'Прибыло',
      hideBelow: 'lg',
      className: 'w-40',
      render: (row) => (
        <span className="text-xs text-slate-400" title={formatDateTime(row.arrival)}>
          {formatDateTime(row.arrival)}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Статус',
      className: 'w-44',
      render: (row) => (
        <div className="space-y-1">
          {row.status === 'active' ? (
            <Badge tone="info" dot>active</Badge>
          ) : (
            <Badge tone="warn" dot>deferred</Badge>
          )}
          {row.error ? (
            <div className="flex items-start gap-1 text-[11px] leading-snug text-rose-500 dark:text-rose-400">
              <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
              <span className="break-all" title={row.error}>
                {row.error.length > 80 ? `${row.error.slice(0, 80)}…` : row.error}
              </span>
            </div>
          ) : null}
        </div>
      ),
    },
    {
      key: 'actions',
      header: '',
      className: 'w-16',
      render: (row) =>
        editable ? (
          <div className="flex items-center justify-end">
            <button
              type="button"
              title="Удалить письмо"
              onClick={() => setDeleting(row)}
              className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-rose-500/10 hover:text-rose-500"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        ) : null,
    },
  ];

  return (
    <div>
      <PageHeader
        title="Очередь писем"
        description="Письма, ожидающие доставки. Очередь обновляется автоматически каждые 15 секунд."
      >
        <Button
          variant="secondary"
          icon={<RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />}
          onClick={refetch}
        >
          Обновить
        </Button>
        {editable ? (
          <Button variant="danger" icon={<Zap className="h-4 w-4" />} onClick={() => setFlushOpen(true)}>
            Сбросить очередь
          </Button>
        ) : null}
      </PageHeader>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <label className="inline-flex cursor-pointer items-center gap-2.5 rounded-xl border border-slate-200/80 bg-white px-3.5 py-2 text-sm text-slate-600 shadow-sm dark:border-slate-800/80 dark:bg-slate-900/60 dark:text-slate-300">
          <input
            type="checkbox"
            checked={autoRefresh}
            onChange={(event) => setAutoRefresh(event.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500/40"
          />
          Автообновление (15 с)
        </label>
        <div className="flex items-center gap-3 text-xs text-slate-400">
          {updatedAt ? (
            <span className="inline-flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5" />
              Обновлено в {updatedAt.toLocaleTimeString('ru-RU')}
            </span>
          ) : null}
          <span className="inline-flex items-center gap-1.5">
            <Send className="h-3.5 w-3.5" />
            Всего: {data?.total ?? 0}
          </span>
        </div>
      </div>

      {error ? (
        <Card className="mb-4 border-rose-500/30">
          <CardBody className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 text-sm text-rose-600 dark:text-rose-300">
              <AlertTriangle className="h-4 w-4" />
              Не удалось загрузить очередь: {error}
            </div>
            <Button variant="secondary" size="sm" onClick={refetch}>
              Повторить
            </Button>
          </CardBody>
        </Card>
      ) : null}

      <DataTable
        columns={columns}
        data={data?.items ?? []}
        rowKey={(row) => row.id}
        loading={loading && (data?.items.length ?? 0) === 0}
        emptyTitle="Очередь пуста"
        emptyDescription="Все письма доставлены — ждать отправки нечего."
        emptyIcon={<Send className="h-6 w-6" />}
      />

      <ConfirmDialog
        open={flushOpen}
        title="Сбросить очередь?"
        message="Все отложенные письма будут немедленно поставлены в отправку. Действие полезно, если доставка была приостановлена."
        confirmLabel="Сбросить очередь"
        loading={busy}
        onConfirm={() => void handleFlush()}
        onClose={() => setFlushOpen(false)}
      />

      <ConfirmDialog
        open={deleting !== null}
        title="Удалить письмо из очереди?"
        message={`Письмо «${deleting?.id ?? ''}» от ${deleting?.sender ?? ''} будет удалено без возможности восстановления.`}
        confirmLabel="Удалить"
        danger
        loading={busy}
        onConfirm={() => void handleDelete()}
        onClose={() => setDeleting(null)}
      />
    </div>
  );
}
