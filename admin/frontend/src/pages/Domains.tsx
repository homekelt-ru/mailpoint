import { Ban, Globe, Pencil, Plus, ShieldCheck, Shield, Trash2 } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { domainsApi, useFetch } from '../api/hooks';
import type { Domain } from '../api/types';
import { Badge } from '../components/Badge';
import { Button } from '../components/Button';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { DataTable, type Column } from '../components/DataTable';
import { Input } from '../components/Input';
import { Modal } from '../components/Modal';
import { PageHeader } from '../components/PageHeader';
import { Tabs } from '../components/Tabs';
import { bytesToGb, canEdit, formatBytes, formatDateTime, gbToBytes, isValidDomain } from '../lib/utils';
import { useAuth } from '../store/auth';
import { useToast } from '../store/toast';
import { SenderListSection } from './SenderListSection';

interface DomainFormValues {
  name: string;
  mxHost: string;
  clientHost: string;
  description: string;
  quotaGb: string;
  maxMailboxes: string;
  maxAliases: string;
}

const emptyForm: DomainFormValues = {
  name: '',
  mxHost: '',
  clientHost: '',
  description: '',
  quotaGb: '5',
  maxMailboxes: '25',
  maxAliases: '50',
};

function DomainFormModal({
  open,
  domain,
  onClose,
  onSaved,
}: {
  open: boolean;
  domain: Domain | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [form, setForm] = useState<DomainFormValues>(emptyForm);
  const [errors, setErrors] = useState<Partial<Record<keyof DomainFormValues, string>>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setErrors({});
    setForm(
      domain
        ? {
            name: domain.name,
            mxHost: domain.mx_host ?? '',
            clientHost: domain.client_host ?? '',
            description: domain.description ?? '',
            quotaGb: bytesToGb(domain.quota_bytes),
            maxMailboxes: String(domain.max_mailboxes),
            maxAliases: String(domain.max_aliases),
          }
        : emptyForm,
    );
  }, [open, domain]);

  function validate(): boolean {
    const next: Partial<Record<keyof DomainFormValues, string>> = {};
    if (!form.name.trim()) next.name = 'Укажите доменное имя';
    else if (!isValidDomain(form.name)) next.name = 'Некорректное имя домена (пример: example.com)';
    const mx = form.mxHost.trim().replace(/\.$/, '');
    const client = form.clientHost.trim().replace(/\.$/, '');
    if (form.clientHost.trim() && (!isValidDomain(client) || /\.\d+$/.test(client))) {
      next.clientHost = 'Укажите имя сервера без протокола и порта';
    }
    if (form.mxHost.trim() && (!isValidDomain(mx) || /\.\d+$/.test(mx))) {
      next.mxHost = 'Укажите имя хоста без приоритета, порта или IP';
    }
    const quotaGb = Number(form.quotaGb);
    if (!Number.isFinite(quotaGb) || quotaGb < 0) next.quotaGb = 'Квота должна быть числом ≥ 0';
    const maxMailboxes = Number(form.maxMailboxes);
    if (!Number.isInteger(maxMailboxes) || maxMailboxes < 0) next.maxMailboxes = 'Целое число ≥ 0';
    const maxAliases = Number(form.maxAliases);
    if (!Number.isInteger(maxAliases) || maxAliases < 0) next.maxAliases = 'Целое число ≥ 0';
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !validate()) return;
    setBusy(true);
    try {
      const payload = {
        name: form.name.trim(),
        mx_host: form.mxHost.trim() || null,
        client_host: form.clientHost.trim() || null,
        description: form.description.trim(),
        quota_bytes: gbToBytes(Number(form.quotaGb)),
        max_mailboxes: Number(form.maxMailboxes),
        max_aliases: Number(form.maxAliases),
      };
      if (domain) {
        await domainsApi.update(domain.id, payload);
        toast.success(`Домен ${payload.name} обновлён`);
      } else {
        await domainsApi.create(payload);
        toast.success(`Домен ${payload.name} добавлен`);
      }
      onSaved();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось сохранить домен');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={domain ? 'Редактирование домена' : 'Новый домен'}
      description={
        domain
          ? 'Измените параметры домена и его лимиты.'
          : 'Добавьте домен, для которого будет приниматься почта.'
      }
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Отмена
          </Button>
          <Button type="submit" form="domain-form" loading={busy}>
            {domain ? 'Сохранить' : 'Создать домен'}
          </Button>
        </>
      }
    >
      <form id="domain-form" onSubmit={(event) => void handleSubmit(event)} className="space-y-4" noValidate>
        <Input
          label="Доменное имя"
          placeholder="example.com"
          value={form.name}
          onChange={(event) => setForm({ ...form, name: event.target.value })}
          error={errors.name}
          hint="Например: mail.example.com не нужен — только зона приёма почты"
          autoFocus
          required
        />
        <Input
          label="Имя подключения (SAN)"
          placeholder={`mail.${form.name.trim() || 'example.com'}`}
          value={form.clientHost}
          onChange={(event) => setForm({ ...form, clientHost: event.target.value })}
          error={errors.clientHost}
          hint="Для веб-почты, IMAP и SMTP. Автоматически включается в сертификат после проверки DNS."
        />
        <Input
          label="Ожидаемый MX (необязательно)"
          placeholder={form.clientHost.trim() || `mail.${form.name.trim() || 'example.com'}`}
          value={form.mxHost}
          onChange={(event) => setForm({ ...form, mxHost: event.target.value })}
          error={errors.mxHost}
          hint="Имя шлюза без приоритета. Используется только для проверки DNS. Оставьте пустым для стандартной проверки."
        />
        <Input
          label="Описание"
          placeholder="Короткий комментарий для администраторов"
          value={form.description}
          onChange={(event) => setForm({ ...form, description: event.target.value })}
        />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Input
            label="Квота домена, ГБ"
            type="number"
            min={0}
            step={1}
            value={form.quotaGb}
            onChange={(event) => setForm({ ...form, quotaGb: event.target.value })}
            error={errors.quotaGb}
            hint="0 — без ограничений"
          />
          <Input
            label="Макс. ящиков"
            type="number"
            min={0}
            value={form.maxMailboxes}
            onChange={(event) => setForm({ ...form, maxMailboxes: event.target.value })}
            error={errors.maxMailboxes}
          />
          <Input
            label="Макс. алиасов"
            type="number"
            min={0}
            value={form.maxAliases}
            onChange={(event) => setForm({ ...form, maxAliases: event.target.value })}
            error={errors.maxAliases}
          />
        </div>
      </form>
    </Modal>
  );
}

export function Domains() {
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab');
  const active = tab === 'allowlist' || tab === 'blocklist' || tab === 'fail2ban' ? tab : 'list';
  return (
    <div>
      <PageHeader title="Домены">
        <Tabs
          items={[
            { id: 'list', label: 'Список доменов', icon: <Globe className="h-4 w-4" /> },
            { id: 'allowlist', label: 'Белый список', icon: <ShieldCheck className="h-4 w-4" /> },
            { id: 'blocklist', label: 'Чёрный список', icon: <Ban className="h-4 w-4" /> },
            { id: 'fail2ban', label: 'Fail2ban', icon: <Shield className="h-4 w-4" /> },
          ]}
          active={active}
          onChange={(tab) => setParams(tab === 'list' ? {} : { tab })}
        />
      </PageHeader>
      {active === 'list' ? <DomainList /> : <SenderListSection key={active} list={active} />}
    </div>
  );
}

function DomainList() {
  const { user } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const editable = canEdit(user?.role);

  const { data: domains, loading, error, refetch } = useFetch(() => domainsApi.list(), []);

  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Domain | null>(null);
  const [deleting, setDeleting] = useState<Domain | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  async function handleDelete() {
    if (!deleting) return;
    setDeleteBusy(true);
    try {
      await domainsApi.remove(deleting.id);
      toast.success(`Домен ${deleting.name} удалён`);
      setDeleting(null);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось удалить домен');
    } finally {
      setDeleteBusy(false);
    }
  }

  const columns: Column<Domain>[] = [
    {
      key: 'name',
      header: 'Домен',
      render: (row) => (
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-500/10 text-indigo-500 dark:bg-indigo-500/15">
            <Globe className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="truncate font-medium text-slate-900 dark:text-white">{row.name}</div>
            {row.description ? (
              <div className="truncate text-xs text-slate-400">{row.description}</div>
            ) : null}
          </div>
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Статус',
      render: (row) => (row.is_active ? <Badge tone="ok" dot>Активен</Badge> : <Badge tone="muted" dot>Отключён</Badge>),
    },
    {
      key: 'mailboxes',
      header: 'Ящики',
      hideBelow: 'sm',
      render: (row) => (
        <span className="tabular-nums text-sm">
          {row.mailboxes_count}
          <span className="text-slate-400"> / {row.max_mailboxes || '∞'}</span>
        </span>
      ),
    },
    {
      key: 'aliases',
      header: 'Алиасы',
      hideBelow: 'md',
      render: (row) => (
        <span className="tabular-nums text-sm">
          {row.aliases_count}
          <span className="text-slate-400"> / {row.max_aliases || '∞'}</span>
        </span>
      ),
    },
    {
      key: 'quota',
      header: 'Квота',
      hideBelow: 'lg',
      render: (row) => (
        <span className="text-sm text-slate-500 dark:text-slate-300">
          {row.quota_bytes > 0 ? formatBytes(row.quota_bytes) : 'без лимита'}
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
      className: 'w-24',
      render: (row) => (
        <div className="flex items-center justify-end gap-1">
          {editable ? (
            <>
              <button
                type="button"
                title="Редактировать"
                onClick={(event) => {
                  event.stopPropagation();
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
                onClick={(event) => {
                  event.stopPropagation();
                  setDeleting(row);
                }}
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
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Откройте домен, чтобы проверить DNS, DKIM и TLS.
        </p>
        {editable ? (
          <Button
            icon={<Plus className="h-4 w-4" />}
            onClick={() => {
              setEditing(null);
              setFormOpen(true);
            }}
          >
            Добавить домен
          </Button>
        ) : null}
      </div>

      {error ? (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/5 px-4 py-3 text-sm text-rose-600 dark:text-rose-300">
          <span>Не удалось загрузить домены: {error}</span>
          <Button variant="secondary" size="sm" onClick={refetch}>
            Повторить
          </Button>
        </div>
      ) : null}

      <DataTable
        columns={columns}
        data={domains ?? []}
        rowKey={(row) => row.id}
        loading={loading}
        onRowClick={(row) => navigate(`/domains/${row.id}`)}
        emptyTitle="Доменов пока нет"
        emptyDescription="Добавьте первый домен, чтобы начать принимать почту."
        emptyIcon={<Globe className="h-6 w-6" />}
      />

      <DomainFormModal
        open={formOpen}
        domain={editing}
        onClose={() => setFormOpen(false)}
        onSaved={refetch}
      />

      <ConfirmDialog
        open={deleting !== null}
        title="Удалить домен?"
        message={`Домен «${deleting?.name ?? ''}» будет удалён вместе со связанными настройками. Это действие нельзя отменить.`}
        confirmLabel="Удалить"
        danger
        loading={deleteBusy}
        onConfirm={() => void handleDelete()}
        onClose={() => setDeleting(null)}
      />
    </div>
  );
}
