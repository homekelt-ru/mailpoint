import {
  Activity,
  KeyRound,
  Lock,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Trash2,
  UserCog,
  Users,
} from 'lucide-react';
import { QRCodeSVG } from 'qrcode.react';
import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { adminsApi, auditApi, authApi, useFetch } from '../api/hooks';
import type { AdminUser, AuditEntry, Role, TwofaSetupResponse } from '../api/types';
import { Badge } from '../components/Badge';
import { Button } from '../components/Button';
import { Card, CardBody, CardHeader } from '../components/Card';
import { CodeBlock } from '../components/CodeBlock';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { DataTable, type Column } from '../components/DataTable';
import { Input } from '../components/Input';
import { Modal } from '../components/Modal';
import { Pagination } from '../components/Pagination';
import { Select } from '../components/Select';
import {
  canManageAdmins,
  formatDateTime,
  generatePassword,
  roleBadgeTone,
  roleLabels,
} from '../lib/utils';
import { useAuth } from '../store/auth';
import { useToast } from '../store/toast';

/* ------------------------------- Профиль ------------------------------- */

function ProfileSection() {
  const { user, refresh } = useAuth();
  const toast = useToast();

  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [passwordError, setPasswordError] = useState<string | undefined>(undefined);
  const [passwordBusy, setPasswordBusy] = useState(false);

  const [setup, setSetup] = useState<TwofaSetupResponse | null>(null);
  const [setupBusy, setSetupBusy] = useState(false);
  const [code, setCode] = useState('');
  const [enableBusy, setEnableBusy] = useState(false);

  async function handlePasswordChange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (passwordBusy) return;
    if (newPassword.length < 8) {
      setPasswordError('Новый пароль должен содержать минимум 8 символов');
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError('Пароли не совпадают');
      return;
    }
    setPasswordError(undefined);
    setPasswordBusy(true);
    try {
      await authApi.changePassword(oldPassword, newPassword);
      toast.success('Пароль успешно изменён');
      setOldPassword('');
      setNewPassword('');
      setConfirmPassword('');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось изменить пароль');
    } finally {
      setPasswordBusy(false);
    }
  }

  async function handleStartSetup() {
    setSetupBusy(true);
    try {
      const result = await authApi.twofaSetup();
      setSetup(result);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось начать настройку 2FA');
    } finally {
      setSetupBusy(false);
    }
  }

  async function handleEnable(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (enableBusy) return;
    if (!/^\d{6}$/.test(code.trim())) {
      toast.error('Код должен состоять из 6 цифр');
      return;
    }
    setEnableBusy(true);
    try {
      await authApi.twofaEnable(code.trim());
      toast.success('Двухфакторная аутентификация включена');
      setSetup(null);
      setCode('');
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Неверный код подтверждения');
    } finally {
      setEnableBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title="Профиль"
        description="Учётные данные и безопасность вашего аккаунта."
        actions={
          user ? <Badge tone={roleBadgeTone(user.role)}>{roleLabels[user.role]}</Badge> : null
        }
      />
      <CardBody className="space-y-6">
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 dark:border-slate-800/80 dark:bg-slate-950/40">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-indigo-500/12 text-indigo-500 dark:bg-indigo-500/15">
            <UserCog className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-medium text-slate-800 dark:text-slate-100">
              {user?.email}
            </div>
            <div className="text-xs text-slate-400">
              2FA:{' '}
              {user?.totp_enabled ? (
                <span className="font-medium text-emerald-500">включена</span>
              ) : (
                <span className="font-medium text-amber-500">выключена</span>
              )}
            </div>
          </div>
        </div>

        {/* Смена пароля */}
        <form onSubmit={(event) => void handlePasswordChange(event)} className="space-y-4" noValidate>
          <h4 className="flex items-center gap-2 text-sm font-semibold text-slate-800 dark:text-slate-100">
            <Lock className="h-4 w-4 text-slate-400" />
            Смена пароля
          </h4>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <Input
              label="Текущий пароль"
              type="password"
              autoComplete="current-password"
              value={oldPassword}
              onChange={(event) => setOldPassword(event.target.value)}
              required
            />
            <Input
              label="Новый пароль"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              error={passwordError}
              hint="Минимум 8 символов"
              required
            />
            <Input
              label="Повторите новый пароль"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              required
            />
          </div>
          <div>
            <Button type="submit" variant="secondary" loading={passwordBusy} icon={<Save className="h-4 w-4" />}>
              Сохранить пароль
            </Button>
          </div>
        </form>

        <div className="border-t border-slate-100 pt-6 dark:border-slate-800/80">
          <h4 className="flex items-center gap-2 text-sm font-semibold text-slate-800 dark:text-slate-100">
            <ShieldCheck className="h-4 w-4 text-slate-400" />
            Двухфакторная аутентификация (TOTP)
          </h4>

          {!setup ? (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200/80 px-4 py-3.5 dark:border-slate-800/80">
              <p className="max-w-xl text-sm text-slate-500 dark:text-slate-400">
                {user?.totp_enabled
                  ? 'Для входа требуется одноразовый код из приложения-аутентификатора.'
                  : 'Добавьте дополнительную защиту: при входе потребуется одноразовый код из приложения-аутентификатора.'}
              </p>
              {!user?.totp_enabled ? (
                <Button
                  variant="secondary"
                  loading={setupBusy}
                  onClick={() => void handleStartSetup()}
                  icon={<ShieldCheck className="h-4 w-4" />}
                >
                  Настроить 2FA
                </Button>
              ) : (
                <Badge tone="ok" dot>
                  2FA активна
                </Badge>
              )}
            </div>
          ) : (
            <div className="mt-3 rounded-xl border border-indigo-500/25 bg-indigo-500/5 p-4">
              <div className="flex flex-wrap items-start gap-5">
                <div className="rounded-xl bg-white p-2.5 shadow-sm">
                  <QRCodeSVG value={setup.otpauth_url} size={148} level="M" bgColor="#ffffff" fgColor="#0f172a" />
                </div>
                <div className="min-w-[220px] flex-1 space-y-3">
                  <div>
                    <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                      Шаг 1. Отсканируйте QR-код в приложении (Google Authenticator, Aegis, 1Password)
                    </p>
                    <div className="mt-2">
                      <CodeBlock code={setup.otpauth_url} className="text-[10px]" />
                    </div>
                  </div>
                  <div>
                    <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                      Или введите секретный ключ вручную
                    </p>
                    <div className="mt-2">
                      <CodeBlock code={setup.secret} />
                    </div>
                  </div>
                </div>
              </div>

              <form onSubmit={(event) => void handleEnable(event)} className="mt-4 flex flex-wrap items-end gap-3" noValidate>
                <Input
                  label="Шаг 2. Код из приложения"
                  inputMode="numeric"
                  placeholder="123456"
                  maxLength={6}
                  value={code}
                  onChange={(event) => setCode(event.target.value.replace(/\D/g, ''))}
                  className="w-40 text-center font-mono tracking-[0.3em]"
                  containerClassName="w-40"
                  autoFocus
                />
                <Button type="submit" loading={enableBusy} icon={<ShieldCheck className="h-4 w-4" />}>
                  Включить 2FA
                </Button>
                <Button variant="ghost" onClick={() => setSetup(null)} disabled={enableBusy}>
                  Отмена
                </Button>
              </form>
            </div>
          )}
        </div>
      </CardBody>
    </Card>
  );
}

/* ---------------------------- Администраторы ---------------------------- */

interface AdminFormValues {
  email: string;
  password: string;
  role: Role;
  isActive: boolean;
}

function AdminFormModal({
  open,
  admin,
  onClose,
  onSaved,
}: {
  open: boolean;
  admin: AdminUser | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [form, setForm] = useState<AdminFormValues>({ email: '', password: '', role: 'admin', isActive: true });
  const [errors, setErrors] = useState<Partial<Record<keyof AdminFormValues, string>>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setErrors({});
    setForm(
      admin
        ? { email: admin.email, password: '', role: admin.role, isActive: admin.is_active }
        : { email: '', password: generatePassword(), role: 'admin', isActive: true },
    );
  }, [open, admin]);

  function validate(): boolean {
    const next: Partial<Record<keyof AdminFormValues, string>> = {};
    if (!form.email.trim()) next.email = 'Укажите email';
    else if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email.trim())) next.email = 'Некорректный email';
    if (!admin && form.password.length < 8) next.password = 'Минимум 8 символов';
    if (admin && form.password && form.password.length < 8) next.password = 'Минимум 8 символов';
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !validate()) return;
    setBusy(true);
    try {
      if (admin) {
        await adminsApi.update(admin.id, {
          role: form.role,
          is_active: form.isActive,
          ...(form.password ? { password: form.password } : {}),
        });
        toast.success(`Администратор ${form.email} обновлён`);
      } else {
        await adminsApi.create({ email: form.email.trim(), password: form.password, role: form.role });
        toast.success(`Администратор ${form.email} добавлен`);
      }
      onSaved();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось сохранить администратора');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={admin ? 'Редактирование администратора' : 'Новый администратор'}
      description={
        admin
          ? 'Измените роль, статус или задайте новый пароль.'
          : 'Учётная запись для доступа к панели MailPoint.'
      }
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Отмена
          </Button>
          <Button type="submit" form="admin-form" loading={busy}>
            {admin ? 'Сохранить' : 'Создать'}
          </Button>
        </>
      }
    >
      <form id="admin-form" onSubmit={(event) => void handleSubmit(event)} className="space-y-4" noValidate>
        <Input
          label="Email"
          type="email"
          placeholder="admin@example.com"
          value={form.email}
          onChange={(event) => setForm({ ...form, email: event.target.value })}
          error={errors.email}
          disabled={admin !== null}
          autoFocus
          required
        />
        <div className="flex items-end gap-2">
          <Input
            label={admin ? 'Новый пароль (необязательно)' : 'Пароль'}
            type="text"
            value={form.password}
            onChange={(event) => setForm({ ...form, password: event.target.value })}
            error={errors.password}
            containerClassName="flex-1"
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
        <Select
          label="Роль"
          value={form.role}
          onChange={(event) => setForm({ ...form, role: event.target.value as Role })}
          options={[
            { value: 'superadmin', label: 'Суперадмин — полный доступ' },
            { value: 'admin', label: 'Администратор — управление без администраторов' },
            { value: 'viewer', label: 'Наблюдатель — только чтение' },
          ]}
        />
        <label className="flex cursor-pointer items-center gap-2.5 rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 text-sm text-slate-700 dark:border-slate-800/80 dark:bg-slate-950/40 dark:text-slate-200">
          <input
            type="checkbox"
            checked={form.isActive}
            onChange={(event) => setForm({ ...form, isActive: event.target.checked })}
            className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500/40"
          />
          Аккаунт активен
        </label>
      </form>
    </Modal>
  );
}

function AdminsSection() {
  const { user } = useAuth();
  const toast = useToast();
  const { data: admins, loading, error, refetch } = useFetch(() => adminsApi.list(), []);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [deleting, setDeleting] = useState<AdminUser | null>(null);
  const [busy, setBusy] = useState(false);

  if (!canManageAdmins(user?.role)) return null;

  async function handleDelete() {
    if (!deleting) return;
    setBusy(true);
    try {
      await adminsApi.remove(deleting.id);
      toast.success(`Администратор ${deleting.email} удалён`);
      setDeleting(null);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось удалить администратора');
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<AdminUser>[] = [
    {
      key: 'email',
      header: 'Администратор',
      render: (row) => (
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-full bg-slate-100 text-xs font-semibold text-slate-500 dark:bg-slate-800 dark:text-slate-300">
            {row.email.slice(0, 2).toUpperCase()}
          </div>
          <div className="min-w-0">
            <div className="truncate font-medium text-slate-900 dark:text-white">{row.email}</div>
            <div className="text-xs text-slate-400">создан {formatDateTime(row.created_at)}</div>
          </div>
        </div>
      ),
    },
    {
      key: 'role',
      header: 'Роль',
      className: 'w-36',
      render: (row) => <Badge tone={roleBadgeTone(row.role)}>{roleLabels[row.role]}</Badge>,
    },
    {
      key: 'flags',
      header: 'Статус',
      className: 'w-44',
      render: (row) => (
        <div className="flex flex-wrap items-center gap-1.5">
          {row.is_active ? <Badge tone="ok" dot>Активен</Badge> : <Badge tone="muted" dot>Отключён</Badge>}
          {row.totp_enabled ? <Badge tone="info">2FA</Badge> : null}
        </div>
      ),
    },
    {
      key: 'last_login',
      header: 'Последний вход',
      hideBelow: 'md',
      className: 'w-40',
      render: (row) => (
        <span className="text-xs text-slate-400">{formatDateTime(row.last_login_at)}</span>
      ),
    },
    {
      key: 'actions',
      header: '',
      className: 'w-24',
      render: (row) => (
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
          {row.id !== user?.id ? (
            <button
              type="button"
              title="Удалить"
              onClick={() => setDeleting(row)}
              className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-rose-500/10 hover:text-rose-500"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          ) : null}
        </div>
      ),
    },
  ];

  return (
    <Card>
      <CardHeader
        title="Администраторы"
        description="Учётные записи с доступом к панели MailPoint."
        actions={
          <Button
            size="sm"
            icon={<Plus className="h-3.5 w-3.5" />}
            onClick={() => {
              setEditing(null);
              setFormOpen(true);
            }}
          >
            Добавить
          </Button>
        }
      />
      <CardBody className="p-0">
        {error ? (
          <div className="m-5 flex items-center justify-between gap-3 rounded-xl border border-rose-500/25 bg-rose-500/5 px-3 py-2.5 text-sm text-rose-600 dark:text-rose-300">
            <span>Не удалось загрузить администраторов: {error}</span>
            <Button variant="secondary" size="sm" onClick={refetch}>
              Повторить
            </Button>
          </div>
        ) : null}
        <div className="overflow-hidden">
          <DataTable
            columns={columns}
            data={admins ?? []}
            rowKey={(row) => row.id}
            loading={loading}
            emptyTitle="Администраторов нет"
            emptyDescription="Добавьте учётную запись для доступа к панели."
            emptyIcon={<Users className="h-6 w-6" />}
          />
        </div>
      </CardBody>

      <AdminFormModal
        open={formOpen}
        admin={editing}
        onClose={() => setFormOpen(false)}
        onSaved={refetch}
      />

      <ConfirmDialog
        open={deleting !== null}
        title="Удалить администратора?"
        message={`Учётная запись «${deleting?.email ?? ''}» потеряет доступ к панели MailPoint.`}
        confirmLabel="Удалить"
        danger
        loading={busy}
        onConfirm={() => void handleDelete()}
        onClose={() => setDeleting(null)}
      />
    </Card>
  );
}

/* --------------------------------- Аудит --------------------------------- */

const AUDIT_FETCH_LIMIT = 100;
const AUDIT_PAGE_SIZE = 25;

/** details приходит то строкой, то JSON-объектом — нормализуем для рендера. */
function detailsText(details: AuditEntry['details']): string {
  if (details === null || details === undefined) return '';
  return typeof details === 'string' ? details : JSON.stringify(details);
}

function AuditSection() {
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState('');

  const { data, loading, error, refetch } = useFetch(
    () => auditApi.list({ limit: AUDIT_FETCH_LIMIT, offset: 0 }),
    [],
  );

  const filtered = useMemo(() => {
    const items = data?.items ?? [];
    const needle = filter.trim().toLowerCase();
    if (!needle) return items;
    return items.filter(
      (entry) =>
        entry.admin_email.toLowerCase().includes(needle) ||
        entry.action.toLowerCase().includes(needle) ||
        entry.entity.toLowerCase().includes(needle) ||
        (detailsText(entry.details) ?? '').toLowerCase().includes(needle) ||
        entry.ip.includes(needle),
    );
  }, [data, filter]);

  const pageItems = filtered.slice((page - 1) * AUDIT_PAGE_SIZE, page * AUDIT_PAGE_SIZE);

  const columns: Column<AuditEntry>[] = [
    {
      key: 'created_at',
      header: 'Время',
      className: 'w-40',
      render: (row) => <span className="text-xs text-slate-400">{formatDateTime(row.created_at)}</span>,
    },
    {
      key: 'admin',
      header: 'Администратор',
      render: (row) => (
        <span className="text-sm font-medium text-slate-800 dark:text-slate-100">{row.admin_email}</span>
      ),
    },
    {
      key: 'action',
      header: 'Действие',
      className: 'w-40',
      render: (row) => (
        <span className="inline-flex rounded-md border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">
          {row.action}
        </span>
      ),
    },
    {
      key: 'entity',
      header: 'Сущность',
      className: 'w-40',
      render: (row) => (
        <span className="text-xs text-slate-500 dark:text-slate-300">
          {row.entity}
          {row.entity_id !== null && row.entity_id !== undefined && row.entity_id !== ''
            ? ` #${row.entity_id}`
            : ''}
        </span>
      ),
    },
    {
      key: 'details',
      header: 'Детали',
      hideBelow: 'lg',
      render: (row) =>
        row.details ? (
          <span
            className="line-clamp-2 max-w-md text-xs text-slate-400"
            title={detailsText(row.details)}
          >
            {detailsText(row.details)}
          </span>
        ) : (
          <span className="text-xs text-slate-300 dark:text-slate-600">—</span>
        ),
    },
    {
      key: 'ip',
      header: 'IP',
      hideBelow: 'xl',
      className: 'w-32',
      render: (row) => <span className="font-mono text-xs text-slate-400">{row.ip}</span>,
    },
  ];

  return (
    <Card>
      <CardHeader
        title="Аудит"
        description="История действий администраторов в панели."
        actions={
          <>
            <Badge tone="muted">{data?.total ?? 0} записей</Badge>
            <Button variant="secondary" size="sm" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={refetch}>
              Обновить
            </Button>
          </>
        }
      />
      <CardBody className="space-y-4">
        <div className="relative w-full max-w-xs">
          <input
            type="search"
            value={filter}
            onChange={(event) => {
              setFilter(event.target.value);
              setPage(1);
            }}
            placeholder="Фильтр: админ, действие, IP…"
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900/80 dark:text-slate-100 dark:placeholder:text-slate-500"
          />
        </div>

        {error ? (
          <div className="flex items-center justify-between gap-3 rounded-xl border border-rose-500/25 bg-rose-500/5 px-3 py-2.5 text-sm text-rose-600 dark:text-rose-300">
            <span>Не удалось загрузить журнал аудита: {error}</span>
            <Button variant="secondary" size="sm" onClick={refetch}>
              Повторить
            </Button>
          </div>
        ) : null}

        <DataTable
          columns={columns}
          data={pageItems}
          rowKey={(row) => row.id}
          loading={loading}
          emptyTitle="Записей аудита нет"
          emptyDescription="Операции администраторов появятся здесь автоматически."
          emptyIcon={<Activity className="h-6 w-6" />}
        />

        <Pagination
          page={page}
          total={filtered.length}
          pageSize={AUDIT_PAGE_SIZE}
          onPageChange={setPage}
        />
        {(data?.total ?? 0) > AUDIT_FETCH_LIMIT ? (
          <p className="text-xs text-slate-400">
            Показаны первые {AUDIT_FETCH_LIMIT} записей журнала. Используйте фильтр для поиска.
          </p>
        ) : null}
      </CardBody>
    </Card>
  );
}

/** Настройки: профиль, администраторы и аудит. */
export function Settings() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">Настройки</h1>
        <p className="mt-1.5 text-sm text-slate-500 dark:text-slate-400">
          Безопасность аккаунта, управление администраторами и журнал действий.
        </p>
      </div>

      <ProfileSection />
      <AdminsSection />
      <AuditSection />
    </div>
  );
}
