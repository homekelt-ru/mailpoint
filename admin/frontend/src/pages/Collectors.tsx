import { Inbox, Pencil, Play, Plus, Trash2 } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { collectorsApi, mailboxesApi, useFetch } from '../api/hooks';
import type { CollectorProtocol, MailCollector, Mailbox } from '../api/types';
import { Badge } from '../components/Badge';
import { Button } from '../components/Button';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { DataTable, type Column } from '../components/DataTable';
import { Input } from '../components/Input';
import { Modal } from '../components/Modal';
import { PageHeader } from '../components/PageHeader';
import { Select } from '../components/Select';
import { canEdit, formatRelative } from '../lib/utils';
import { useAuth } from '../store/auth';
import { useToast } from '../store/toast';

type Preset = 'yandex_imap' | 'yandex_pop3' | 'custom';

interface FormValues {
  mailboxId: string;
  label: string;
  preset: Preset;
  protocol: CollectorProtocol;
  host: string;
  port: string;
  username: string;
  password: string;
  folder: string;
  deleteAfterFetch: boolean;
  onlyNew: boolean;
  isActive: boolean;
  interval: string;
}

const emptyForm: FormValues = {
  mailboxId: '',
  label: 'Яндекс',
  preset: 'yandex_imap',
  protocol: 'imap',
  host: 'imap.yandex.ru',
  port: '993',
  username: '',
  password: '',
  folder: 'INBOX',
  deleteAfterFetch: false,
  onlyNew: false,
  isActive: true,
  interval: '15',
};

const PRESETS: Record<Exclude<Preset, 'custom'>, Pick<FormValues, 'protocol' | 'host' | 'port'>> = {
  yandex_imap: { protocol: 'imap', host: 'imap.yandex.ru', port: '993' },
  yandex_pop3: { protocol: 'pop3', host: 'pop.yandex.ru', port: '995' },
};

function statusBadge(collector: MailCollector) {
  if (!collector.is_active) return <Badge tone="muted" dot>Отключён</Badge>;
  switch (collector.last_status) {
    case 'running':
      return <Badge tone="info" dot>Работает</Badge>;
    case 'ok':
      return <Badge tone="ok" dot>Успешно</Badge>;
    case 'error':
      return <Badge tone="error" dot>Ошибка</Badge>;
    default:
      return <Badge tone="muted" dot>Не запускался</Badge>;
  }
}

function CollectorFormModal({
  open,
  collector,
  mailboxes,
  mailboxesError,
  onClose,
  onSaved,
}: {
  open: boolean;
  collector: MailCollector | null;
  mailboxes: Mailbox[];
  mailboxesError?: string | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [form, setForm] = useState<FormValues>(emptyForm);
  const [errors, setErrors] = useState<Partial<Record<keyof FormValues, string>>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (collector) {
      setForm({
        mailboxId: String(collector.mailbox_id),
        label: collector.label,
        preset: 'custom',
        protocol: collector.protocol,
        host: collector.host,
        port: String(collector.port),
        username: collector.username,
        password: '',
        folder: collector.folder,
        deleteAfterFetch: collector.delete_after_fetch,
        onlyNew: collector.only_new,
        isActive: collector.is_active,
        interval: String(collector.interval_minutes),
      });
    } else {
      setForm(emptyForm);
    }
    setErrors({});
  }, [open, collector]);

  function applyPreset(preset: Preset) {
    if (preset === 'custom') {
      setForm({ ...form, preset });
      return;
    }
    setForm({ ...form, preset, ...PRESETS[preset], label: form.label || 'Яндекс' });
  }

  function validate(): boolean {
    const next: Partial<Record<keyof FormValues, string>> = {};
    if (!form.mailboxId) next.mailboxId = 'Выберите почтовый ящик';
    if (!form.host.trim()) next.host = 'Укажите сервер';
    const port = Number(form.port);
    if (!Number.isInteger(port) || port < 1 || port > 65535) next.port = 'Порт от 1 до 65535';
    if (!form.username.trim()) next.username = 'Укажите логин';
    if (!collector && !form.password) next.password = 'Укажите пароль приложения';
    if (collector && !form.password) {
      const connectionChanged =
        form.protocol !== collector.protocol ||
        form.host.trim().toLowerCase() !== collector.host ||
        Number(form.port) !== collector.port ||
        form.username.trim() !== collector.username;
      if (connectionChanged) next.password = 'Введите пароль для нового сервера или логина';
    }
    if (form.protocol === 'imap' && !form.folder.trim()) next.folder = 'Укажите папку';
    const interval = Number(form.interval);
    if (!Number.isInteger(interval) || interval < 1 || interval > 1440) next.interval = 'От 1 до 1440 минут';
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !validate()) return;
    setBusy(true);
    const payload = {
      label: form.label.trim(),
      protocol: form.protocol,
      host: form.host.trim(),
      port: Number(form.port),
      username: form.username.trim(),
      folder: form.protocol === 'imap' ? form.folder.trim() : 'INBOX',
      delete_after_fetch: form.deleteAfterFetch,
      only_new: form.onlyNew,
      is_active: form.isActive,
      interval_minutes: Number(form.interval),
    };
    try {
      if (collector) {
        await collectorsApi.update(collector.id, {
          ...payload,
          ...(form.password ? { password: form.password } : {}),
        });
        toast.success('Сборщик обновлён');
      } else {
        await collectorsApi.create({
          ...payload,
          mailbox_id: Number(form.mailboxId),
          password: form.password,
        });
        toast.success('Сборщик добавлен');
      }
      onSaved();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось сохранить сборщик');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={collector ? 'Изменить сборщик' : 'Новый сборщик почты'}
      description="Письма из внешнего ящика будут доставляться в выбранный ящик MailPoint."
      size="md"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Отмена
          </Button>
          <Button type="submit" form="collector-form" loading={busy}>
            {collector ? 'Сохранить' : 'Добавить'}
          </Button>
        </>
      }
    >
      <form id="collector-form" onSubmit={(event) => void handleSubmit(event)} className="space-y-4" noValidate>
        <Select
          label="Почтовый ящик MailPoint"
          placeholder="Выберите ящик"
          value={form.mailboxId}
          onChange={(event) => setForm({ ...form, mailboxId: event.target.value })}
          error={errors.mailboxId}
          disabled={!!collector}
          options={mailboxes
            .filter((mailbox) => !mailbox.send_only)
            .map((mailbox) => ({ value: String(mailbox.id), label: mailbox.email }))}
          hint={collector ? 'Ящик нельзя изменить после создания сборщика' : undefined}
        />
        {mailboxesError ? (
          <p className="text-xs text-rose-500">Не удалось загрузить ящики: {mailboxesError}</p>
        ) : null}
        <Input
          label="Название"
          value={form.label}
          onChange={(event) => setForm({ ...form, label: event.target.value })}
          placeholder="Например, Яндекс"
          maxLength={255}
          hint="Отображается в списке сборщиков"
        />
        <Select
          label="Профиль"
          value={form.preset}
          onChange={(event) => applyPreset(event.target.value as Preset)}
          options={[
            { value: 'yandex_imap', label: 'Яндекс — IMAP (рекомендуется)' },
            { value: 'yandex_pop3', label: 'Яндекс — POP3' },
            { value: 'custom', label: 'Другой сервер' },
          ]}
        />
        {form.preset === 'custom' ? (
          <Select
            label="Протокол"
            value={form.protocol}
            onChange={(event) => setForm({ ...form, protocol: event.target.value as CollectorProtocol })}
            options={[
              { value: 'imap', label: 'IMAP' },
              { value: 'pop3', label: 'POP3' },
            ]}
          />
        ) : null}
        {form.preset !== 'custom' ? (
          <div className="rounded-xl border border-sky-500/25 bg-sky-500/5 px-4 py-3 text-xs leading-relaxed text-sky-700 dark:text-sky-300">
            Для Яндекс Почты создайте пароль приложения в{' '}
            <a
              href="https://id.yandex.ru/security/app-passwords"
              target="_blank"
              rel="noreferrer"
              className="font-medium underline underline-offset-2"
            >
              Яндекс ID
            </a>
            . Обычный пароль не подойдёт, если включена двухфакторная аутентификация. Доступ по IMAP/POP3
            должен быть разрешён в настройках Почты.
          </div>
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <Input
            label="Сервер"
            value={form.host}
            onChange={(event) => setForm({ ...form, preset: 'custom', host: event.target.value })}
            error={errors.host}
            disabled={form.preset !== 'custom'}
            required
          />
          <Input
            label="Порт"
            type="number"
            min={1}
            max={65535}
            value={form.port}
            onChange={(event) => setForm({ ...form, preset: 'custom', port: event.target.value })}
            error={errors.port}
            disabled={form.preset !== 'custom'}
            required
          />
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input
            label="Логин"
            placeholder="you@yandex.ru"
            value={form.username}
            onChange={(event) => setForm({ ...form, username: event.target.value })}
            error={errors.username}
            autoComplete="username"
            required
          />
          <Input
            label={collector ? 'Новый пароль' : 'Пароль приложения'}
            type="password"
            value={form.password}
            onChange={(event) => setForm({ ...form, password: event.target.value })}
            error={errors.password}
            hint={collector ? 'Оставьте пустым, чтобы не менять' : undefined}
            autoComplete="new-password"
            required={!collector}
          />
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {form.protocol === 'imap' ? (
            <Input
              label="Папка"
              value={form.folder}
              onChange={(event) => setForm({ ...form, folder: event.target.value })}
              error={errors.folder}
              hint="Обычно INBOX"
              required
            />
          ) : (
            <div className="hidden sm:block" />
          )}
          <div>
            <Select
              label="Интервал проверки"
              value={form.interval}
              onChange={(event) => setForm({ ...form, interval: event.target.value })}
              error={errors.interval}
              options={[
                { value: '5', label: 'Каждые 5 минут' },
                { value: '15', label: 'Каждые 15 минут' },
                { value: '30', label: 'Каждые 30 минут' },
                { value: '60', label: 'Каждый час' },
                { value: '120', label: 'Каждые 2 часа' },
              ]}
            />
          </div>
        </div>
        <div className="space-y-2.5 rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 dark:border-slate-800/80 dark:bg-slate-950/40">
          <label className="flex cursor-pointer items-start gap-2.5 text-sm text-slate-700 dark:text-slate-200">
            <input
              type="checkbox"
              checked={form.isActive}
              onChange={(event) => setForm({ ...form, isActive: event.target.checked })}
              className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500/40"
            />
            Сборщик включён
          </label>
          <label className="flex cursor-pointer items-start gap-2.5 text-sm text-slate-700 dark:text-slate-200">
            <input
              type="checkbox"
              checked={form.onlyNew}
              onChange={(event) => setForm({ ...form, onlyNew: event.target.checked })}
              className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500/40"
            />
            <span>
              Только новые письма
              <span className="mt-0.5 block text-xs text-slate-400">
                При первом запуске существующие письма на внешнем сервере не загружаются — забираются только новые.
              </span>
            </span>
          </label>
          <label className="flex cursor-pointer items-start gap-2.5 text-sm text-slate-700 dark:text-slate-200">
            <input
              type="checkbox"
              checked={form.deleteAfterFetch}
              onChange={(event) => setForm({ ...form, deleteAfterFetch: event.target.checked })}
              className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500/40"
            />
            <span>
              Удалять письма на внешнем сервере после доставки
              <span className="mt-0.5 block text-xs text-slate-400">
                Письма останутся только в MailPoint. По умолчанию внешняя копия сохраняется.
              </span>
            </span>
          </label>
        </div>
      </form>
    </Modal>
  );
}

export function Collectors() {
  const { user } = useAuth();
  const toast = useToast();
  const editable = canEdit(user?.role);
  const { data, error, loading, refetch } = useFetch(collectorsApi.list, []);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<MailCollector | null>(null);
  const [deleting, setDeleting] = useState<MailCollector | null>(null);
  const [busy, setBusy] = useState(false);
  const [running, setRunning] = useState<number | null>(null);
  const { data: mailboxes, error: mailboxesError } = useFetch(() => mailboxesApi.list({ limit: 500 }), []);

  useEffect(() => {
    if (!data?.some((collector) => collector.last_status === 'running')) return;
    const timer = window.setInterval(refetch, 3000);
    return () => window.clearInterval(timer);
  }, [data, refetch]);

  async function handleRun(collector: MailCollector) {
    if (running !== null) return;
    setRunning(collector.id);
    try {
      await collectorsApi.run(collector.id);
      toast.success(`Сборщик ${collector.username} запущен`);
      window.setTimeout(refetch, 2500);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось запустить сборщик');
    } finally {
      setRunning(null);
    }
  }

  async function handleDelete() {
    if (!deleting || busy) return;
    setBusy(true);
    try {
      await collectorsApi.remove(deleting.id);
      toast.success('Сборщик удалён');
      setDeleting(null);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось удалить сборщик');
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<MailCollector>[] = [
    {
      key: 'account',
      header: 'Сборщик',
      render: (row) => (
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-500/10 text-indigo-500">
            <Inbox className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="truncate font-medium text-slate-900 dark:text-white">
              {row.label || row.username}
            </div>
            <div className="truncate text-xs text-slate-400">{row.username}</div>
            {row.only_new ? (
              <div className="mt-1">
                <Badge tone="info">Только новые</Badge>
              </div>
            ) : null}
          </div>
        </div>
      ),
    },
    {
      key: 'mailbox',
      header: 'Ящик MailPoint',
      render: (row) => <span className="text-sm">{row.mailbox_email}</span>,
    },
    {
      key: 'server',
      header: 'Сервер',
      hideBelow: 'md',
      render: (row) => (
        <div className="space-y-1">
          <Badge tone={row.protocol === 'imap' ? 'info' : 'accent'}>{row.protocol.toUpperCase()}</Badge>
          <div className="break-all font-mono text-xs text-slate-500 dark:text-slate-400">
            {row.host}:{row.port}
          </div>
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Статус',
      render: (row) => (
        <div className="space-y-1">
          {statusBadge(row)}
          <div className="text-xs text-slate-400" title={row.last_run_at ?? undefined}>
            {row.last_run_at ? formatRelative(row.last_run_at) : 'ещё не запускался'}
          </div>
          {row.last_error ? (
            <div className="max-w-[220px] truncate text-xs text-rose-500" title={row.last_error}>
              {row.last_error}
            </div>
          ) : null}
        </div>
      ),
    },
    {
      key: 'messages',
      header: 'Писем',
      hideBelow: 'lg',
      render: (row) => <span className="text-sm">{row.last_messages}</span>,
    },
    {
      key: 'schedule',
      header: 'Расписание',
      hideBelow: 'xl',
      render: (row) => <span className="text-xs text-slate-400">каждые {row.interval_minutes} мин</span>,
    },
    {
      key: 'actions',
      header: '',
      className: 'w-36',
      render: (row) =>
        editable ? (
          <div className="flex items-center justify-end gap-1">
            <button
              type="button"
              title="Собрать сейчас"
              disabled={!row.is_active || running !== null}
              onClick={() => void handleRun(row)}
              className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-emerald-500/10 hover:text-emerald-500 disabled:opacity-40"
            >
              <Play className="h-4 w-4" />
            </button>
            <button
              type="button"
              title="Изменить"
              onClick={() => {
                setEditing(row);
                setFormOpen(true);
              }}
              className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
            >
              <Pencil className="h-4 w-4" />
            </button>
            <button
              type="button"
              title="Удалить"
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
        title="Сборщики почты"
        description="Сбор писем из внешних ящиков — Яндекс, Mail.ru, Gmail и других — в ящики MailPoint."
      >
        {editable ? (
          <Button
            icon={<Plus className="h-4 w-4" />}
            onClick={() => {
              setEditing(null);
              setFormOpen(true);
            }}
          >
            Добавить сборщик
          </Button>
        ) : null}
      </PageHeader>

      {error ? (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/5 px-4 py-3 text-sm text-rose-600 dark:text-rose-300">
          <span>Не удалось загрузить сборщики: {error}</span>
          <Button variant="secondary" size="sm" onClick={refetch}>
            Повторить
          </Button>
        </div>
      ) : null}

      <DataTable
        columns={columns}
        data={data ?? []}
        rowKey={(row) => row.id}
        loading={loading}
        emptyTitle="Сборщиков пока нет"
        emptyDescription="Добавьте внешний ящик, чтобы письма автоматически попадали в MailPoint."
        emptyIcon={<Inbox className="h-6 w-6" />}
      />

      <CollectorFormModal
        open={formOpen}
        collector={editing}
        mailboxes={mailboxes?.items ?? []}
        mailboxesError={mailboxesError}
        onClose={() => setFormOpen(false)}
        onSaved={refetch}
      />

      <ConfirmDialog
        open={deleting !== null}
        title="Удалить сборщик?"
        message={`Сбор писем из ${deleting?.username ?? ''} будет остановлен. Уже доставленные письма останутся в ящике.`}
        confirmLabel="Удалить"
        danger
        loading={busy}
        onConfirm={() => void handleDelete()}
        onClose={() => setDeleting(null)}
      />
    </div>
  );
}
