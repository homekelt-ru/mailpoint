import { KeyRound, Laptop, Mail, Plus, Power, Search, Trash2 } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { domainsApi, mailboxesApi, useFetch } from '../api/hooks';
import type { Mailbox } from '../api/types';
import { Badge } from '../components/Badge';
import { Button } from '../components/Button';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { DataTable, type Column } from '../components/DataTable';
import { Input } from '../components/Input';
import { MailboxConnectionModal } from '../components/MailboxConnectionModal';
import { Modal } from '../components/Modal';
import { Pagination } from '../components/Pagination';
import { PageHeader } from '../components/PageHeader';
import { QuotaBar } from '../components/QuotaBar';
import { Select } from '../components/Select';
import {
  canEdit,
  formatDateTime,
  formatRelative,
  gbToBytes,
  generatePassword,
  isValidLocalPart,
} from '../lib/utils';
import { useAuth } from '../store/auth';
import { useToast } from '../store/toast';

const PAGE_SIZE_DEFAULT = 20;

interface MailboxFormValues {
  domainId: string;
  localPart: string;
  password: string;
  quotaGb: string;
  sendOnly: boolean;
  isActive: boolean;
}

const emptyForm: MailboxFormValues = {
  domainId: '',
  localPart: '',
  password: '',
  quotaGb: '1',
  sendOnly: false,
  isActive: true,
};

function MailboxCreateModal({
  open,
  onClose,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const { data: domains } = useFetch(() => domainsApi.list(), []);
  const [form, setForm] = useState<MailboxFormValues>(emptyForm);
  const [errors, setErrors] = useState<Partial<Record<keyof MailboxFormValues, string>>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setForm({ ...emptyForm, password: generatePassword() });
      setErrors({});
    }
  }, [open]);

  function validate(): boolean {
    const next: Partial<Record<keyof MailboxFormValues, string>> = {};
    if (!form.domainId) next.domainId = 'Выберите домен';
    if (!form.localPart.trim()) next.localPart = 'Укажите имя ящика';
    else if (!isValidLocalPart(form.localPart)) next.localPart = 'Допустимы латиница, цифры, . _ + -';
    if (!form.password) next.password = 'Укажите пароль';
    else if (form.password.length < 8) next.password = 'Минимум 8 символов';
    const quotaGb = Number(form.quotaGb);
    if (!Number.isFinite(quotaGb) || quotaGb < 0) next.quotaGb = 'Число ≥ 0 (0 — без лимита)';
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !validate()) return;
    setBusy(true);
    try {
      await mailboxesApi.create({
        domain_id: Number(form.domainId),
        local_part: form.localPart.trim(),
        password: form.password,
        quota_bytes: gbToBytes(Number(form.quotaGb)),
        is_active: form.isActive,
        send_only: form.sendOnly,
      });
      toast.success(`Ящик ${form.localPart.trim()} создан`);
      onSaved();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось создать ящик');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Новый почтовый ящик"
      description="Создайте ящик в выбранном домене. Пароль можно сгенерировать автоматически."
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Отмена
          </Button>
          <Button type="submit" form="mailbox-create-form" loading={busy}>
            Создать ящик
          </Button>
        </>
      }
    >
      <form id="mailbox-create-form" onSubmit={(event) => void handleSubmit(event)} className="space-y-4" noValidate>
        <Select
          label="Домен"
          placeholder="Выберите домен"
          value={form.domainId}
          onChange={(event) => setForm({ ...form, domainId: event.target.value })}
          error={errors.domainId}
          options={(domains ?? []).map((domain) => ({ value: String(domain.id), label: domain.name }))}
        />
        <Input
          label="Имя ящика (local-part)"
          placeholder="info"
          value={form.localPart}
          onChange={(event) => setForm({ ...form, localPart: event.target.value })}
          error={errors.localPart}
          hint="Итоговый адрес: local-part@ваш-домен"
          autoFocus
          required
        />
        <div>
          <div className="flex items-end gap-2">
            <Input
              label="Пароль"
              type="text"
              value={form.password}
              onChange={(event) => setForm({ ...form, password: event.target.value })}
              error={errors.password}
              containerClassName="flex-1"
              required
            />
            <Button
              variant="secondary"
              type="button"
              icon={<KeyRound className="h-4 w-4" />}
              onClick={() => setForm({ ...form, password: generatePassword() })}
            >
              Сгенерировать
            </Button>
          </div>
        </div>
        <Input
          label="Квота, ГБ"
          type="number"
          min={0}
          step={0.5}
          value={form.quotaGb}
          onChange={(event) => setForm({ ...form, quotaGb: event.target.value })}
          error={errors.quotaGb}
          hint="0 — без ограничений"
        />
        <div className="space-y-2.5 rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 dark:border-slate-800/80 dark:bg-slate-950/40">
          <label className="flex cursor-pointer items-center gap-2.5 text-sm text-slate-700 dark:text-slate-200">
            <input
              type="checkbox"
              checked={form.isActive}
              onChange={(event) => setForm({ ...form, isActive: event.target.checked })}
              className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500/40"
            />
            Ящик активен
          </label>
          <label className="flex cursor-pointer items-center gap-2.5 text-sm text-slate-700 dark:text-slate-200">
            <input
              type="checkbox"
              checked={form.sendOnly}
              onChange={(event) => setForm({ ...form, sendOnly: event.target.checked })}
              className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500/40"
            />
            Только для отправки (send-only)
          </label>
        </div>
      </form>
    </Modal>
  );
}

function PasswordModal({
  mailbox,
  onClose,
  onSaved,
}: {
  mailbox: Mailbox | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | undefined>(undefined);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (mailbox) {
      setPassword(generatePassword());
      setError(undefined);
    }
  }, [mailbox]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!mailbox || busy) return;
    if (password.length < 8) {
      setError('Минимум 8 символов');
      return;
    }
    setBusy(true);
    try {
      await mailboxesApi.setPassword(mailbox.id, password);
      toast.success(`Пароль для ${mailbox.email} обновлён`);
      onSaved();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось сменить пароль');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={mailbox !== null}
      onClose={onClose}
      title="Смена пароля"
      description={mailbox ? `Ящик: ${mailbox.email}` : undefined}
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Отмена
          </Button>
          <Button type="submit" form="password-form" loading={busy}>
            Сохранить пароль
          </Button>
        </>
      }
    >
      <form id="password-form" onSubmit={(event) => void handleSubmit(event)} className="space-y-4" noValidate>
        <div className="flex items-end gap-2">
          <Input
            label="Новый пароль"
            type="text"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            error={error}
            containerClassName="flex-1"
            autoFocus
            required
          />
          <Button
            variant="secondary"
            type="button"
            icon={<KeyRound className="h-4 w-4" />}
            onClick={() => setPassword(generatePassword())}
          >
            Сгенерировать
          </Button>
        </div>
      </form>
    </Modal>
  );
}

/** Почтовые ящики: таблица с поиском, фильтром по домену и управлением квотами. */
export function Mailboxes() {
  const { user } = useAuth();
  const toast = useToast();
  const editable = canEdit(user?.role);

  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [domainFilter, setDomainFilter] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(PAGE_SIZE_DEFAULT);

  const [createOpen, setCreateOpen] = useState(false);
  const [passwordFor, setPasswordFor] = useState<Mailbox | null>(null);
  const [connectionFor, setConnectionFor] = useState<Mailbox | null>(null);
  const [deleting, setDeleting] = useState<Mailbox | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const { data: domains } = useFetch(() => domainsApi.list(), []);

  const { data, loading, error, refetch } = useFetch(
    () =>
      mailboxesApi.list({
        domain_id: domainFilter ? Number(domainFilter) : undefined,
        q: query || undefined,
        limit: pageSize,
        offset: (page - 1) * pageSize,
      }),
    [domainFilter, query, page, pageSize],
  );

  async function handleToggleActive(mailbox: Mailbox) {
    setActionBusy(true);
    try {
      await mailboxesApi.update(mailbox.id, { is_active: !mailbox.is_active });
      toast.success(mailbox.is_active ? `Ящик ${mailbox.email} отключён` : `Ящик ${mailbox.email} включён`);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось изменить статус ящика');
    } finally {
      setActionBusy(false);
    }
  }

  async function handleDelete() {
    if (!deleting) return;
    setActionBusy(true);
    try {
      await mailboxesApi.remove(deleting.id);
      toast.success(`Ящик ${deleting.email} удалён`);
      setDeleting(null);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось удалить ящик');
    } finally {
      setActionBusy(false);
    }
  }

  const columns: Column<Mailbox>[] = [
    {
      key: 'email',
      header: 'Ящик',
      render: (row) => (
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-sky-500/10 text-sky-500 dark:bg-sky-500/15">
            <Mail className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="truncate font-medium text-slate-900 dark:text-white">{row.email}</div>
            <div className="text-xs text-slate-400">
              {row.quota_used_messages.toLocaleString('ru-RU')} писем
            </div>
          </div>
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Статус',
      render: (row) => (
        <div className="flex flex-wrap items-center gap-1.5">
          {row.is_active ? <Badge tone="ok" dot>Активен</Badge> : <Badge tone="muted" dot>Отключён</Badge>}
          {row.send_only ? <Badge tone="warn">Только отправка</Badge> : null}
        </div>
      ),
    },
    {
      key: 'quota',
      header: 'Квота',
      hideBelow: 'md',
      className: 'w-52',
      render: (row) => <QuotaBar used={row.quota_used_bytes} total={row.quota_bytes} />,
    },
    {
      key: 'last_login',
      header: 'Последний вход',
      hideBelow: 'lg',
      render: (row) => (
        <span className="text-xs text-slate-400" title={formatDateTime(row.last_login_at)}>
          {formatRelative(row.last_login_at)}
        </span>
      ),
    },
    {
      key: 'created',
      header: 'Создан',
      hideBelow: 'xl',
      render: (row) => <span className="text-xs text-slate-400">{formatDateTime(row.created_at)}</span>,
    },
    {
      key: 'actions',
      header: '',
      className: 'w-40',
      render: (row) => (
        <div className="flex items-center justify-end gap-1">
          <button
            type="button"
            title="Настройки подключения"
            onClick={() => setConnectionFor(row)}
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-indigo-500/10 hover:text-indigo-500"
          >
            <Laptop className="h-4 w-4" />
          </button>
          {editable ? (
            <>
              <button
                type="button"
                title="Сменить пароль"
                onClick={() => setPasswordFor(row)}
                className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
              >
                <KeyRound className="h-4 w-4" />
              </button>
              <button
                type="button"
                title={row.is_active ? 'Отключить ящик' : 'Включить ящик'}
                disabled={actionBusy}
                onClick={() => void handleToggleActive(row)}
                className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-amber-500/10 hover:text-amber-500 disabled:opacity-50"
              >
                <Power className="h-4 w-4" />
              </button>
              <button
                type="button"
                title="Удалить"
                onClick={() => setDeleting(row)}
                className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-rose-500/10 hover:text-rose-500"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </>
          ) : null}
        </div>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        title="Почтовые ящики"
        description="Ящики для приёма и отправки почты, квоты и статусы. Значок ноутбука открывает настройки для почтовых клиентов."
      >
        {editable ? (
          <Button icon={<Plus className="h-4 w-4" />} onClick={() => setCreateOpen(true)}>
            Создать ящик
          </Button>
        ) : null}
      </PageHeader>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Поиск по адресу…"
            className="w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900/80 dark:text-slate-100 dark:placeholder:text-slate-500"
          />
        </div>
        <Select
          value={domainFilter}
          onChange={(event) => {
            setDomainFilter(event.target.value);
            setPage(1);
          }}
          placeholder="Все домены"
          containerClassName="w-full max-w-[220px]"
          options={(domains ?? []).map((domain) => ({ value: String(domain.id), label: domain.name }))}
        />
      </div>

      {error ? (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/5 px-4 py-3 text-sm text-rose-600 dark:text-rose-300">
          <span>Не удалось загрузить ящики: {error}</span>
          <Button variant="secondary" size="sm" onClick={refetch}>
            Повторить
          </Button>
        </div>
      ) : null}

      <DataTable
        columns={columns}
        data={data?.items ?? []}
        rowKey={(row) => row.id}
        loading={loading}
        emptyTitle="Почтовых ящиков нет"
        emptyDescription="Создайте первый ящик или измените параметры поиска."
        emptyIcon={<Mail className="h-6 w-6" />}
      />

      <Pagination
        className="mt-4"
        page={page}
        total={data?.total ?? 0}
        pageSize={pageSize}
        onPageChange={setPage}
        onPageSizeChange={(size) => {
          setPageSize(size);
          setPage(1);
        }}
      />

      <MailboxCreateModal open={createOpen} onClose={() => setCreateOpen(false)} onSaved={refetch} />
      <PasswordModal mailbox={passwordFor} onClose={() => setPasswordFor(null)} onSaved={refetch} />
      <MailboxConnectionModal mailbox={connectionFor} editable={editable} onClose={() => setConnectionFor(null)} />

      <ConfirmDialog
        open={deleting !== null}
        title="Удалить почтовый ящик?"
        message={`Ящик «${deleting?.email ?? ''}» и все его письма будут удалены безвозвратно.`}
        confirmLabel="Удалить"
        danger
        loading={actionBusy}
        onConfirm={() => void handleDelete()}
        onClose={() => setDeleting(null)}
      />
    </div>
  );
}
