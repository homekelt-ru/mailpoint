import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Database,
  Globe,
  History,
  Mail,
  Send,
  UserCheck,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Link } from 'react-router-dom';
import { Badge } from '../components/Badge';
import { Card, CardBody, CardHeader } from '../components/Card';
import { PageHeader } from '../components/PageHeader';
import { StatCard } from '../components/StatCard';
import { useFetch, statsApi } from '../api/hooks';
import { formatBytes, formatRelative } from '../lib/utils';

const tooltipStyle = {
  backgroundColor: '#0f172a',
  border: '1px solid #1e293b',
  borderRadius: '12px',
  color: '#f1f5f9',
  fontSize: '12px',
  padding: '8px 12px',
};

/** Главная страница: ключевые показатели, статистика rspamd и последние события. */
export function Dashboard() {
  const { data: stats, loading, error, refetch } = useFetch(() => statsApi.overview(), []);
  const disk = stats?.mail_disk;
  const used = (free: number, total: number) => total ? Math.floor(100 * (1 - free / total)) : 0;
  const space = disk ? used(disk.available_bytes, disk.total_bytes) : 0;
  const inodes = disk ? used(disk.available_inodes, disk.total_inodes) : 0;
  const peak = Math.max(space, inodes);

  const rspamdData = [
    { name: 'Спам', value: stats?.rspamd.spam ?? 0, color: '#f43f5e' },
    { name: 'Не спам', value: stats?.rspamd.ham ?? 0, color: '#10b981' },
    { name: 'Проверено', value: stats?.rspamd.scanned ?? 0, color: '#6366f1' },
  ];

  return (
    <div>
      <PageHeader
        title="Обзор"
        description="Состояние почтового сервера: домены, ящики, очередь и статистика фильтрации спама."
      >
        <Link
          to="/logs"
          className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3.5 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800/80 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <Activity className="h-4 w-4" />
          Открыть логи
          <ArrowUpRight className="h-3.5 w-3.5" />
        </Link>
      </PageHeader>

      {error ? (
        <Card className="mb-6 border-rose-500/30">
          <CardBody className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 text-sm text-rose-600 dark:text-rose-300">
              <AlertTriangle className="h-4 w-4" />
              Не удалось загрузить статистику: {error}
            </div>
            <button
              type="button"
              onClick={refetch}
              className="text-sm font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-300"
            >
              Повторить
            </button>
          </CardBody>
        </Card>
      ) : null}

      {/* Ключевые показатели */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Домены"
          value={stats?.domains ?? 0}
          icon={<Globe className="h-5 w-5" />}
          tone="accent"
          loading={loading}
          hint={stats ? `${stats.aliases} алиасов настроено` : undefined}
        />
        <StatCard
          label="Почтовые ящики"
          value={stats?.mailboxes ?? 0}
          icon={<Mail className="h-5 w-5" />}
          tone="success"
          loading={loading}
          hint={<Link to="/mailboxes" className="font-medium text-indigo-500 hover:text-indigo-400">Управление ящиками</Link>}
        />
        <StatCard
          label="Писем в очереди"
          value={stats?.queue_size ?? 0}
          icon={<Send className="h-5 w-5" />}
          tone={stats && stats.queue_size > 0 ? 'warn' : 'default'}
          loading={loading}
          hint={<Link to="/queue" className="font-medium text-indigo-500 hover:text-indigo-400">Открыть очередь</Link>}
        />
        <StatCard
          label="Хранилище"
          value={formatBytes(stats?.storage_bytes ?? 0)}
          icon={<Database className="h-5 w-5" />}
          loading={loading}
          hint="Использовано почтовыми ящиками"
        />
      </div>

      <Card className="mt-6">
        <CardHeader title="Диск почтового хранилища"
          description={disk
            ? `Свободно ${formatBytes(disk.available_bytes)} из ${formatBytes(disk.total_bytes)} · занято ${space}%` +
              (disk.total_inodes ? ` · inode: занято ${inodes}%, свободно ${disk.available_inodes.toLocaleString('ru-RU')}` : '')
            : 'Нет данных о диске'}
          actions={disk && <Badge tone={peak >= 90 ? 'error' : peak >= 80 ? 'warn' : 'ok'} dot>
            {peak >= 95 ? 'Критично: ≥ 95%' : peak >= 90 ? 'Срочно: ≥ 90%' : peak >= 80 ? 'Внимание: ≥ 80%' : 'В норме'}
          </Badge>}
        />
      </Card>

      {/* Статистика rspamd */}
      <div className="mt-6">
        <Card>
          <CardHeader
            title="Фильтрация спама (Rspamd)"
            description={stats?.rspamd.drop_updated
              ? `Spamhaus DROP: ${stats.rspamd.drop_count} сетей · обновлено ${formatRelative(stats.rspamd.drop_updated)}`
              : 'Мониторинг Spamhaus DROP'}
            actions={
              <Badge tone={stats?.rspamd.drop_state === 'ok' ? 'ok' : 'warn'} dot>
                {({ ok: 'DROP актуален', stale: 'DROP устарел', missing: 'DROP пуст', unknown: 'Нет данных DROP' })[stats?.rspamd.drop_state ?? 'unknown']}
              </Badge>
            }
          />
          <CardBody>
            {loading ? (
              <div className="h-[220px] w-full animate-pulse rounded-xl bg-slate-100 dark:bg-slate-800/60" />
            ) : (
              <div className="h-[220px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={rspamdData} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.25)" vertical={false} />
                    <XAxis
                      dataKey="name"
                      tick={{ fontSize: 12, fill: '#94a3b8' }}
                      tickLine={false}
                      axisLine={false}
                    />
                    <YAxis
                      tick={{ fontSize: 12, fill: '#94a3b8' }}
                      tickLine={false}
                      axisLine={false}
                      allowDecimals={false}
                    />
                    <Tooltip cursor={{ fill: 'rgba(99,102,241,0.08)' }} contentStyle={tooltipStyle} />
                    <Bar dataKey="value" name="Писем" radius={[8, 8, 0, 0]} maxBarSize={72}>
                      {rspamdData.map((entry) => (
                        <Cell key={entry.name} fill={entry.color} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardBody>
        </Card>
      </div>

      {/* Последние события */}
      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader
            title="Последние входы"
            description="Активность пользователей почтовых ящиков"
            actions={<UserCheck className="h-4 w-4 text-slate-400" />}
          />
          <CardBody className="space-y-1 p-2">
            {loading ? (
              Array.from({ length: 5 }, (_, index) => (
                <div key={index} className="flex items-center gap-3 rounded-xl px-3 py-2.5">
                  <div className="h-8 w-8 animate-pulse rounded-full bg-slate-200/90 dark:bg-slate-700/70" />
                  <div className="flex-1 space-y-1.5">
                    <div className="h-3 w-40 animate-pulse rounded-full bg-slate-200/90 dark:bg-slate-700/70" />
                    <div className="h-2.5 w-24 animate-pulse rounded-full bg-slate-200/70 dark:bg-slate-700/50" />
                  </div>
                </div>
              ))
            ) : (stats?.recent_logins.length ?? 0) === 0 ? (
              <p className="px-3 py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                Пока нет записей о входах
              </p>
            ) : (
              stats?.recent_logins.map((loginEntry, index) => (
                <div
                  key={`${loginEntry.email}-${index}`}
                  className="flex items-center gap-3 rounded-xl px-3 py-2.5 transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/40"
                >
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-emerald-500/10 text-emerald-500">
                    <UserCheck className="h-4 w-4" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-slate-800 dark:text-slate-100">
                      {loginEntry.email}
                    </div>
                    <div className="truncate font-mono text-[11px] text-slate-400">{loginEntry.ip}</div>
                  </div>
                  <span className="shrink-0 text-xs text-slate-400 dark:text-slate-500">
                    {formatRelative(loginEntry.at)}
                  </span>
                </div>
              ))
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="Последние действия"
            description="Операции администраторов в панели"
            actions={<History className="h-4 w-4 text-slate-400" />}
          />
          <CardBody className="space-y-1 p-2">
            {loading ? (
              Array.from({ length: 5 }, (_, index) => (
                <div key={index} className="flex items-center gap-3 rounded-xl px-3 py-2.5">
                  <div className="h-8 w-8 animate-pulse rounded-full bg-slate-200/90 dark:bg-slate-700/70" />
                  <div className="flex-1 space-y-1.5">
                    <div className="h-3 w-44 animate-pulse rounded-full bg-slate-200/90 dark:bg-slate-700/70" />
                    <div className="h-2.5 w-28 animate-pulse rounded-full bg-slate-200/70 dark:bg-slate-700/50" />
                  </div>
                </div>
              ))
            ) : (stats?.recent_audit.length ?? 0) === 0 ? (
              <p className="px-3 py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                Аудит пока пуст
              </p>
            ) : (
              stats?.recent_audit.map((entry) => (
                <div
                  key={entry.id}
                  className="flex items-center gap-3 rounded-xl px-3 py-2.5 transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/40"
                >
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-indigo-500/10 text-indigo-500">
                    <Activity className="h-4 w-4" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm text-slate-800 dark:text-slate-100">
                      <span className="font-medium">{entry.admin_email}</span>
                      <span className="text-slate-400"> · </span>
                      <span className="font-mono text-xs">{entry.action}</span>
                    </div>
                    <div className="truncate text-[11px] text-slate-400">
                      {entry.entity}
                      {entry.entity_id !== null && entry.entity_id !== undefined && entry.entity_id !== ''
                        ? ` #${entry.entity_id}`
                        : ''}
                    </div>
                  </div>
                  <span className="shrink-0 text-xs text-slate-400 dark:text-slate-500">
                    {formatRelative(entry.created_at)}
                  </span>
                </div>
              ))
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
