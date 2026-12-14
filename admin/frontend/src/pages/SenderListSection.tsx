import { Plus, RefreshCw, ShieldOff, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { fail2banApi, senderListApi, useFetch, type Fail2banBan, type SenderEntry, type SenderList } from '../api/hooks';
import { Badge } from '../components/Badge';
import { Button } from '../components/Button';
import { Card, CardBody, CardHeader } from '../components/Card';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { Input } from '../components/Input';
import { Select } from '../components/Select';
import { canManageAdmins } from '../lib/utils';
import { useAuth } from '../store/auth';
import { useToast } from '../store/toast';

export function SenderListSection({ list }: { list: SenderList }) {
  const blocked = list === 'blocklist';
  const fail2ban = list === 'fail2ban';
  const api = senderListApi(list);
  const { user } = useAuth();
  const editable = canManageAdmins(user?.role);
  const toast = useToast();
  const { data, error, loading, refetch } = useFetch(api.list, [list]);
  const {
    data: bans,
    error: bansError,
    loading: bansLoading,
    refetch: refetchBans,
  } = useFetch<Fail2banBan[]>(
    () => (fail2ban ? fail2banApi.bans() : Promise.resolve([])),
    [list],
  );
  const [kind, setKind] = useState<SenderEntry['kind']>(fail2ban ? 'ip' : 'domain');
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [unbanBusy, setUnbanBusy] = useState<string | null>(null);
  const [removing, setRemoving] = useState<SenderEntry | null>(null);

  async function save(remove?: SenderEntry) {
    if (busy) return;
    setBusy(true);
    try {
      if (remove) {
        await api.remove(remove);
        setRemoving(null);
      } else {
        await api.add({ kind, value: value.trim() });
        setValue('');
      }
      refetch();
      if (fail2ban && !remove) {
        refetchBans();
        window.setTimeout(refetchBans, 3000);
      }
      toast.success(remove ? 'Запись удалена' : fail2ban ? 'IP добавлен в исключения Fail2ban'
        : blocked ? 'Отправитель заблокирован' : 'Отправитель добавлен в белый список');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось сохранить список');
    } finally {
      setBusy(false);
    }
  }

  async function liftBan(ip: string) {
    if (unbanBusy) return;
    setUnbanBusy(ip);
    try {
      await fail2banApi.unban(ip);
      toast.success(`IP ${ip} разблокирован`);
      refetchBans();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось разблокировать IP');
    } finally {
      setUnbanBusy(null);
    }
  }

  return (
    <Card>
      <CardHeader
        title={fail2ban ? 'Исключения Fail2ban' : blocked ? 'Заблокированные отправители' : 'Доверенные отправители'}
        description={fail2ban
          ? 'После 5 ошибок входа за 10 минут Fail2ban блокирует IP на час. Ошибки считаются отдельно для SMTP, IMAP, POP3 и SSH.'
          : blocked
          ? 'Rspamd отклоняет входящие письма для всех доменов до доставки в ящик. Чёрный список имеет приоритет над белым.'
          : 'Исключения Rspamd применяются автоматически ко всем ящикам всех доменов.'}
      />
      <CardBody className="space-y-4">
        {fail2ban ? <p className="text-sm text-slate-500 dark:text-slate-400">
          Эти адреса исключены из блокировок всех четырёх служб. Добавление IP также снимает действующие блокировки Fail2ban в течение нескольких секунд. На антиспам это не влияет.
        </p> : <p className="text-sm text-slate-500 dark:text-slate-400">
          {blocked ? 'Проверяется точное совпадение домена в поле «От» без поддоменов. '
            : 'Домен должен точно совпадать с доменом отправителя и пройти DMARC. '}
          Для IP проверяется адрес SMTP-сервера, который передаёт письмо.
        </p>}
        {editable && (
          <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
            {!fail2ban && <Select label="Тип" value={kind} onChange={(event) => setKind(event.target.value as SenderEntry['kind'])}
              options={[{ value: 'domain', label: 'Домен' }, { value: 'ip', label: 'IP-адрес' }]} />}
            <div className="min-w-0 flex-1 basis-56">
              <Input label={kind === 'domain' ? 'Домен отправителя' : 'IPv4 или IPv6'} required maxLength={254}
                placeholder={kind === 'domain' ? 'example.org' : '192.0.2.10'}
                value={value} onChange={(event) => setValue(event.target.value)} />
            </div>
            <Button type="submit" variant={blocked ? 'danger' : 'primary'} icon={<Plus className="h-4 w-4" />} loading={busy} disabled={!value.trim()}>
              {blocked ? 'Заблокировать' : 'Добавить'}
            </Button>
          </form>
        )}
        {error && <p className="text-sm text-rose-500">{error}</p>}
        {!error && !loading && !data?.length && <p className="text-sm text-slate-400">{blocked ? 'Заблокированных отправителей пока нет' : 'Исключений пока нет'}</p>}
        <ul className="divide-y divide-slate-200 dark:divide-slate-800">
          {data?.map((item) => (
            <li key={`${item.kind}:${item.value}`} className="flex items-center gap-3 py-2">
              <Badge tone={item.kind === 'domain' ? 'info' : 'muted'}>{item.kind === 'domain' ? 'Домен' : 'IP'}</Badge>
              <code className="flex-1 break-all text-sm">{item.value}</code>
              {editable && <Button variant="ghost" size="sm" aria-label={`Удалить ${item.value}`}
                onClick={() => setRemoving(item)}><Trash2 className="h-4 w-4" /></Button>}
            </li>
          ))}
        </ul>
        {fail2ban ? (
          <div className="mt-6 border-t border-slate-200 pt-5 dark:border-slate-800">
            <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Заблокированные IP</h3>
                  {bans?.length ? <Badge tone="error">{bans.length}</Badge> : null}
                </div>
                <p className="mt-1 text-xs text-slate-400">
                  Действующие блокировки. Разбанивание снимает блокировку во всех службах, но не добавляет IP в исключения.
                </p>
              </div>
              <Button variant="secondary" size="sm" icon={<RefreshCw className="h-4 w-4" />}
                loading={bansLoading} onClick={refetchBans}>
                Обновить
              </Button>
            </div>
            {bansError ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-500/30 bg-rose-500/5 px-4 py-3 text-sm text-rose-600 dark:text-rose-300">
                <span>{bansError}</span>
                <Button variant="secondary" size="sm" onClick={refetchBans}>Повторить</Button>
              </div>
            ) : bansLoading && !bans ? (
              <p className="py-2 text-sm text-slate-400">Загрузка…</p>
            ) : bans?.length ? (
              <ul className="divide-y divide-slate-200 dark:divide-slate-800">
                {bans.map((ban) => (
                  <li key={ban.ip} className="flex flex-wrap items-center gap-3 py-2">
                    <Badge tone="error">IP</Badge>
                    <code className="min-w-0 flex-1 break-all text-sm">{ban.ip}</code>
                    <div className="flex flex-wrap gap-1">
                      {ban.jails.map((jail) => <Badge key={jail} tone="muted">{jail.toUpperCase()}</Badge>)}
                    </div>
                    {ban.until ? <span className="text-xs text-slate-400">до {ban.until}</span> : null}
                    {editable ? (
                      <Button variant="secondary" size="sm" icon={<ShieldOff className="h-3.5 w-3.5" />}
                        loading={unbanBusy === ban.ip} disabled={unbanBusy !== null && unbanBusy !== ban.ip}
                        onClick={() => void liftBan(ban.ip)}>
                        Разбанить
                      </Button>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="py-2 text-sm text-slate-400">Заблокированных IP нет</p>
            )}
          </div>
        ) : null}
        <ConfirmDialog open={!!removing} title={blocked ? 'Снять блокировку?' : 'Убрать исключение?'} danger confirmLabel="Удалить"
          message={fail2ban ? `Fail2ban снова сможет блокировать ${removing?.value} при ошибках входа.`
            : `Для ${removing?.value} снова будут действовать обычные правила проверки спама.`}
          loading={busy} onClose={() => setRemoving(null)} onConfirm={() => void save(removing!)} />
      </CardBody>
    </Card>
  );
}
