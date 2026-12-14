import { ArrowRight, Forward, Pencil, Plus, Trash2 } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { aliasesApi, domainsApi, useFetch } from '../api/hooks';
import type { Alias } from '../api/types';
import { Badge } from '../components/Badge';
import { Button } from '../components/Button';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { DataTable, type Column } from '../components/DataTable';
import { Input } from '../components/Input';
import { Modal } from '../components/Modal';
import { PageHeader } from '../components/PageHeader';
import { Select } from '../components/Select';
import { canEdit, formatDateTime } from '../lib/utils';
import { useAuth } from '../store/auth';
import { useToast } from '../store/toast';

interface AliasFormValues {
  domainId: string;
  source: string;
  destination: string;
  isActive: boolean;
}

const emptyForm: AliasFormValues = {
  domainId: '',
  source: '',
  destination: '',
  isActive: true,
};

function AliasFormModal({
  open,
  alias,
  onClose,
  onSaved,
}: {
  open: boolean;
  alias: Alias | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const { data: domains } = useFetch(() => domainsApi.list(), []);
  const [form, setForm] = useState<AliasFormValues>(emptyForm);
  const [errors, setErrors] = useState<Partial<Record<keyof AliasFormValues, string>>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setErrors({});
    setForm(
      alias
        ? {
            domainId: String(alias.domain_id),
            source: alias.source,
            destination: alias.destination,
            isActive: alias.is_active,
          }
        : emptyForm,
    );
  }, [open, alias]);

  function validate(): boolean {
    const next: Partial<Record<keyof AliasFormValues, string>> = {};
    if (!form.domainId) next.domainId = 'Выберите домен';
    if (!form.source.trim()) next.source = 'Укажите источник';
    if (!form.destination.trim()) next.destination = 'Укажите получателя';
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !validate()) return;
    setBusy(true);
    try {
      const payload = {
        source: form.source.trim(),
        destination: form.destination.trim(),
        is_active: form.isActive,
      };
      if (alias) {
        await aliasesApi.update(alias.id, payload);
        toast.success(`Алиас ${payload.source} обновлён`);
      } else {
        await aliasesApi.create({ domain_id: Number(form.domainId), ...payload });
        toast.success(`Алиас ${payload.source} создан`);
      }
      onSaved();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось сохранить алиас');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={alias ? 'Редактирование алиаса' : 'Новый алиас'}
      description="Письма с адреса-источника перенаправляются на адрес получателя."
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Отмена
          </Button>
          <Button type="submit" form="alias-form" loading={busy}>
            {alias ? 'Сохранить' : 'Создать алиас'}
          </Button>
        </>
      }
    >
      <form id="alias-form" onSubmit={(event) => void handleSubmit(event)} className="space-y-4" noValidate>
        <Select
          label="Домен"
          placeholder="Выберите домен"
          value={form.domainId}
          onChange={(event) => setForm({ ...form, domainId: event.target.value })}
          error={errors.domainId}
          options={(domains ?? []).map((domain) => ({ value: String(domain.id), label: domain.name }))}
          disabled={alias !== null}
        />
        <Input
          label="Источник (source)"
          placeholder="info@example.com"
          value={form.source}
          onChange={(event) => setForm({ ...form, source: event.target.value })}
          error={errors.source}
          hint="Адрес или локальная часть, на которую приходит почта"
          autoFocus
          required
        />
        <Input
          label="Получатель (destination)"
          placeholder="user@example.com"
          value={form.destination}
          onChange={(event) => setForm({ ...form, destination: event.target.value })}
          error={errors.destination}
          hint="Куда перенаправлять письма: ящик или внешний адрес"
          required
        />
        <label className="flex cursor-pointer items-center gap-2.5 rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 text-sm text-slate-700 dark:border-slate-800/80 dark:bg-slate-950/40 dark:text-slate-200">
          <input
            type="checkbox"
            checked={form.isActive}
            onChange={(event) => setForm({ ...form, isActive: event.target.checked })}
            className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500/40"
          />
          Алиас активен
        </label>
      </form>
    </Modal>
  );
}

/** Алиасы: перенаправление почты source → destination. */
export function Aliases() {
  const { user } = useAuth();
  const toast = useToast();
  const editable = canEdit(user?.role);

  const [domainFilter, setDomainFilter] = useState('');
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');

  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Alias | null>(null);
  const [deleting, setDeleting] = useState<Alias | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(search.trim()), 300);
    return () => clearTimeout(timer);
  }, [search]);

  const { data: domains } = useFetch(() => domainsApi.list(), []);
  const { data, loading, error, refetch } = useFetch(
    () =>
      aliasesApi.list({
        domain_id: domainFilter ? Number(domainFilter) : undefined,
        q: query || undefined,
      }),
    [domainFilter, query],
  );

  async function handleDelete() {
    if (!deleting) return;
    setBusy(true);
    try {
      await aliasesApi.remove(deleting.id);
      toast.success(`Алиас ${deleting.source} удалён`);
      setDeleting(null);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось удалить алиас');
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<Alias>[] = [
    {
      key: 'route',
      header: 'Перенаправление',
      render: (row) => (
        <div className="flex items-center gap-2.5 text-sm">
          <span className="font-mono text-slate-900 dark:text-white">{row.source}</span>
          <ArrowRight className="h-4 w-4 shrink-0 text-slate-400" />
          <span className="font-mono text-slate-600 dark:text-slate-300">{row.destination}</span>
        </div>
      ),
    },
    {
      key: 'status',
      header: 'Статус',
      className: 'w-32',
      render: (row) => (row.is_active ? <Badge tone="ok" dot>Активен</Badge> : <Badge tone="muted" dot>Отключён</Badge>),
    },
    {
      key: 'created',
      header: 'Создан',
      hideBelow: 'md',
      className: 'w-40',
      render: (row) => <span className="text-xs text-slate-400">{formatDateTime(row.created_at)}</span>,
    },
    {
      key: 'actions',
      header: '',
      className: 'w-24',
      render: (row) =>
        editable ? (
          <div className="flex items-center justify-end gap-1">
            <button
              type="button"
              title="Редактировать"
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
        title="Алиасы"
        description="Правила перенаправления почты: источник → получатель."
      >
        {editable ? (
          <Button
            icon={<Plus className="h-4 w-4" />}
            onClick={() => {
              setEditing(null);
              setFormOpen(true);
            }}
          >
            Создать алиас
          </Button>
        ) : null}
      </PageHeader>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-full max-w-xs">
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Поиск по адресу…"
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900/80 dark:text-slate-100 dark:placeholder:text-slate-500"
          />
        </div>
        <Select
          value={domainFilter}
          onChange={(event) => setDomainFilter(event.target.value)}
          placeholder="Все домены"
          containerClassName="w-full max-w-[220px]"
          options={(domains ?? []).map((domain) => ({ value: String(domain.id), label: domain.name }))}
        />
      </div>

      {error ? (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/5 px-4 py-3 text-sm text-rose-600 dark:text-rose-300">
          <span>Не удалось загрузить алиасы: {error}</span>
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
        emptyTitle="Алиасов нет"
        emptyDescription="Создайте правило перенаправления, чтобы письма уходили на нужный адрес."
        emptyIcon={<Forward className="h-6 w-6" />}
      />

      <AliasFormModal
        open={formOpen}
        alias={editing}
        onClose={() => setFormOpen(false)}
        onSaved={refetch}
      />

      <ConfirmDialog
        open={deleting !== null}
        title="Удалить алиас?"
        message={`Правило «${deleting?.source ?? ''} → ${deleting?.destination ?? ''}» будет удалено. Письма перестанут перенаправляться.`}
        confirmLabel="Удалить"
        danger
        loading={busy}
        onConfirm={() => void handleDelete()}
        onClose={() => setDeleting(null)}
      />
    </div>
  );
}
