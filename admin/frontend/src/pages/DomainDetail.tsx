import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  CircleDashed,
  Globe,
  KeyRound,
  Lock,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { domainsApi, tlsApi, useFetch } from '../api/hooks';
import type { DnsRecord, DkimKey, Domain, TlsStatus } from '../api/types';
import { Badge } from '../components/Badge';
import { Button } from '../components/Button';
import { Card, CardBody, CardHeader } from '../components/Card';
import { CodeBlock } from '../components/CodeBlock';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { DataTable, type Column } from '../components/DataTable';
import { Input } from '../components/Input';
import { Modal } from '../components/Modal';
import { PageHeader } from '../components/PageHeader';
import { Select } from '../components/Select';
import { Tabs } from '../components/Tabs';
import { formatDateTime, formatRelative, parseServerDate } from '../lib/utils';
import { useToast } from '../store/toast';
import { useAuth } from '../store/auth';

function DnsStatusBadge({ ok }: { ok: boolean | null }) {
  if (ok === true) return <Badge tone="ok" dot>ОК</Badge>;
  if (ok === false) return <Badge tone="error" dot>Ошибка</Badge>;
  return <Badge tone="muted" dot>Не проверено</Badge>;
}

function DnsTab({ domain }: { domain: Domain }) {
  const { data, loading, error, refetch } = useFetch(() => domainsApi.dns(domain.id), [domain.id]);

  const columns: Column<DnsRecord>[] = [
    {
      key: 'type',
      header: 'Тип',
      className: 'w-20',
      render: (row) => (
        <span className="inline-flex rounded-md border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">
          {row.type}
        </span>
      ),
    },
    {
      key: 'host',
      header: 'Хост',
      render: (row) => <span className="font-mono text-xs text-slate-700 dark:text-slate-200">{row.host}</span>,
    },
    {
      key: 'value',
      header: 'Ожидаемое значение',
      render: (row) => (
        <CodeBlock
          code={row.value}
          tone={row.ok === false ? 'error' : row.ok === true ? 'ok' : 'default'}
          className="max-w-xl"
          copyable={!row.value.includes('<')}
        />
      ),
    },
    {
      key: 'status',
      header: 'Статус',
      className: 'w-32',
      render: (row) => <DnsStatusBadge ok={row.ok} />,
    },
    {
      key: 'actual',
      header: 'Фактическое значение',
      hideBelow: 'lg',
      render: (row) =>
        row.actual ? (
          <CodeBlock code={row.actual} tone={row.ok === false ? 'error' : 'default'} className="max-w-md" />
        ) : (
          <span className="text-xs text-slate-400">—</span>
        ),
    },
  ];

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="DNS-записи"
          description={domain.mx_host
            ? `Ожидаемый MX: ${domain.mx_host}. Совпадение имени не подтверждает пересылку почты со шлюза на MailPoint.`
            : 'Свой MX можно указать в списке доменов → Редактировать. Приоритет MX может быть любым.'}
          actions={
            <>
              {data?.verified_at ? (
                <span className="text-xs text-slate-400">
                  Проверено {formatRelative(data.verified_at)}
                </span>
              ) : null}
              <Button variant="secondary" size="sm" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={refetch}>
                Обновить
              </Button>
            </>
          }
        />
        <CardBody>
          {error ? (
            <div className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/5 px-3 py-2.5 text-sm text-rose-600 dark:text-rose-300">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              {error}
            </div>
          ) : null}
          <DataTable
            columns={columns}
            data={data?.records ?? []}
            rowKey={(row) => `${row.type}-${row.host}-${row.value}`}
            loading={loading}
            emptyTitle="DNS-записи не найдены"
            emptyDescription="Записи появятся после настройки домена."
            emptyIcon={<Globe className="h-6 w-6" />}
            skeletonRows={4}
            tableClassName="min-w-[640px]"
          />
        </CardBody>
      </Card>

      <div className="flex items-start gap-2.5 rounded-2xl border border-slate-200/80 bg-white px-4 py-3.5 text-xs text-slate-500 dark:border-slate-800/80 dark:bg-slate-900/60 dark:text-slate-400">
        <CircleDashed className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
        <p className="leading-relaxed">
          Записи со статусом «Не проверено» ещё не проверялись сервером. Изменения в DNS
          распространяются от нескольких минут до 24 часов. Значения можно копировать кнопкой справа.
        </p>
      </div>
    </div>
  );
}

function DkimGenerateModal({
  open,
  domainId,
  onClose,
  onCreated,
}: {
  open: boolean;
  domainId: number;
  onClose: () => void;
  onCreated: () => void;
}) {
  const toast = useToast();
  const [selector, setSelector] = useState('mailpoint');
  const [bits, setBits] = useState('2048');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setSelector('mailpoint');
      setBits('2048');
    }
  }, [open]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (!/^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/i.test(selector.trim())) {
      toast.error('Селектор: латиница, цифры и дефис (например: mailpoint)');
      return;
    }
    setBusy(true);
    try {
      const created = await domainsApi.dkimCreate(domainId, { selector: selector.trim(), bits: Number(bits) });
      toast.success(
        created.is_active
          ? `DKIM-ключ ${selector.trim()} активирован`
          : `DKIM-ключ ${selector.trim()} создан неактивным. Опубликуйте TXT-запись и нажмите «Активировать».`,
      );
      onCreated();
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось сгенерировать ключ');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Генерация DKIM-ключа"
      description="Ключ подписи исходящих писем. Рекомендуем 2048 бит."
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Отмена
          </Button>
          <Button type="submit" form="dkim-form" loading={busy} icon={<KeyRound className="h-4 w-4" />}>
            Сгенерировать
          </Button>
        </>
      }
    >
      <form id="dkim-form" onSubmit={(event) => void handleSubmit(event)} className="space-y-4">
        <Input
          label="Селектор"
          value={selector}
          onChange={(event) => setSelector(event.target.value)}
          hint="Например: mailpoint, dkim, year2026"
          autoFocus
          required
        />
        <Select
          label="Длина ключа"
          value={bits}
          onChange={(event) => setBits(event.target.value)}
          options={[
            { value: '1024', label: '1024 бит (совместимость)' },
            { value: '2048', label: '2048 бита (рекомендуется)' },
          ]}
        />
      </form>
    </Modal>
  );
}

function DkimTab({ domain }: { domain: Domain }) {
  const toast = useToast();
  const { data: keys, loading, error, refetch } = useFetch(() => domainsApi.dkim(domain.id), [domain.id]);
  const [generateOpen, setGenerateOpen] = useState(false);
  const [rotating, setRotating] = useState<DkimKey | null>(null);
  const [rotateBusy, setRotateBusy] = useState(false);
  const [activatingId, setActivatingId] = useState<number | null>(null);

  async function handleRotate() {
    if (!rotating) return;
    setRotateBusy(true);
    try {
      await domainsApi.dkimRotate(rotating.id);
      toast.success('Новый ключ создан. Опубликуйте TXT-запись в DNS и активируйте его.');
      setRotating(null);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось ротировать ключ');
    } finally {
      setRotateBusy(false);
    }
  }

  async function handleActivate(key: DkimKey) {
    if (activatingId !== null) return;
    setActivatingId(key.id);
    try {
      await domainsApi.dkimActivate(key.id);
      toast.success(`Ключ ${key.selector} активирован`);
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось активировать ключ');
    } finally {
      setActivatingId(null);
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="DKIM-ключи"
          description="Ключи подписи исходящих писем для домена."
          actions={
            <>
              <Button
                variant="secondary"
                size="sm"
                icon={<RefreshCw className="h-3.5 w-3.5" />}
                onClick={refetch}
              >
                Обновить
              </Button>
              <Button size="sm" icon={<KeyRound className="h-3.5 w-3.5" />} onClick={() => setGenerateOpen(true)}>
                Сгенерировать ключ
              </Button>
            </>
          }
        />
        <CardBody className="space-y-4">
          {error ? (
            <div className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/5 px-3 py-2.5 text-sm text-rose-600 dark:text-rose-300">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              {error}
            </div>
          ) : null}

          {loading ? (
            Array.from({ length: 2 }, (_, index) => (
              <div key={index} className="animate-pulse rounded-xl border border-slate-200/80 p-4 dark:border-slate-800/80">
                <div className="h-4 w-40 rounded-full bg-slate-200/90 dark:bg-slate-700/70" />
                <div className="mt-3 h-3 w-full rounded-full bg-slate-200/70 dark:bg-slate-700/50" />
                <div className="mt-2 h-3 w-2/3 rounded-full bg-slate-200/70 dark:bg-slate-700/50" />
              </div>
            ))
          ) : (keys?.length ?? 0) === 0 ? (
            <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-slate-300 px-4 py-10 text-center dark:border-slate-700">
              <ShieldCheck className="h-8 w-8 text-slate-300 dark:text-slate-600" />
              <p className="text-sm font-medium text-slate-600 dark:text-slate-300">DKIM-ключей нет</p>
              <p className="max-w-xs text-xs text-slate-400">
                Сгенерируйте ключ, чтобы письма подписывались и проходили проверку подлинности.
              </p>
            </div>
          ) : (
            keys?.map((key) => (
              <div
                key={key.id}
                className="rounded-xl border border-slate-200/80 bg-slate-50/60 p-4 transition-colors dark:border-slate-800/80 dark:bg-slate-950/40"
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-500/10 text-indigo-500 dark:bg-indigo-500/15">
                      <ShieldCheck className="h-5 w-5" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-sm font-semibold text-slate-900 dark:text-white">
                          {key.selector}
                        </span>
                        <Badge tone="info">{key.bits} бит</Badge>
                        {key.is_active ? (
                          <Badge tone="ok" dot>Активен</Badge>
                        ) : (
                          <Badge tone="muted" dot>Неактивен</Badge>
                        )}
                      </div>
                      <div className="mt-1 text-xs text-slate-400">
                        Создан {formatDateTime(key.created_at)}
                        {key.rotated_at ? ` · ротация ${formatDateTime(key.rotated_at)}` : ''}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {!key.is_active ? (
                      <Button
                        size="sm"
                        icon={<CheckCircle2 className="h-3.5 w-3.5" />}
                        loading={activatingId === key.id}
                        onClick={() => void handleActivate(key)}
                      >
                        Активировать
                      </Button>
                    ) : null}
                    {key.is_active ? (
                      <Button variant="secondary" size="sm" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={() => setRotating(key)}>
                        Ротация
                      </Button>
                    ) : null}
                  </div>
                </div>
                <div className="mt-3">
                  <p className="mb-1.5 text-xs font-medium text-slate-500 dark:text-slate-400">
                    TXT-запись для DNS
                  </p>
                  <CodeBlock code={key.txt_record} />
                </div>
              </div>
            ))
          )}
        </CardBody>
      </Card>

      <DkimGenerateModal
        open={generateOpen}
        domainId={domain.id}
        onClose={() => setGenerateOpen(false)}
        onCreated={refetch}
      />

      <ConfirmDialog
        open={rotating !== null}
        title="Ротировать DKIM-ключ?"
        message={`Будет создан новый ключ со следующим селектором. Текущий ключ продолжит подписывать письма, пока вы не опубликуете новую TXT-запись в DNS и не нажмёте «Активировать».`}
        confirmLabel="Ротировать"
        loading={rotateBusy}
        onConfirm={() => void handleRotate()}
        onClose={() => setRotating(null)}
      />
    </div>
  );
}

/* ---------------------------------- TLS ---------------------------------- */

function tlsIssuerBadge(issuerType: TlsStatus['issuer_type']) {
  switch (issuerType) {
    case 'letsencrypt':
      return <Badge tone="ok" dot>Let's Encrypt</Badge>;
    case 'selfsigned':
      return <Badge tone="warn" dot>Самоподписанный</Badge>;
    case 'other':
      return <Badge tone="info" dot>Другой CA</Badge>;
    default:
      return <Badge tone="muted" dot>Нет данных</Badge>;
  }
}

function TlsFact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="mt-1 text-sm text-slate-900 dark:text-slate-100">{children}</dd>
    </div>
  );
}

function TlsTab({ domain }: { domain: Domain }) {
  const { user } = useAuth();
  const toast = useToast();
  const [sending, setSending] = useState(false);
  const { data, loading, error, refetch } = useFetch(
    () => domainsApi.tls(domain.id),
    [domain.id],
  );
  const job = data?.automation;
  const busy = !!job && ['queued', 'checking', 'issuing'].includes(job.phase);
  const active = data?.issuer_type === 'letsencrypt' && data.mail_host_covered
    && (data.days_left ?? -1) >= 0 && (parseServerDate(data.not_before)?.getTime() ?? Infinity) <= Date.now();
  useEffect(() => {
    if (!job || loading) return;
    const timer = window.setTimeout(refetch, busy ? 3000 : 30000);
    return () => window.clearTimeout(timer);
  }, [job, busy, loading, refetch]);

  async function reconcile() {
    setSending(true);
    try {
      await tlsApi.reconcile();
      toast.success('Проверка всех активных доменов запрошена');
      refetch();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Не удалось запустить проверку');
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="TLS-сертификат"
          description={`Общий сертификат для веб-почты, SMTP и IMAP. Домен: ${domain.name}.`}
          actions={
            <>
              {data ? tlsIssuerBadge(data.issuer_type) : null}
              <Button variant="secondary" size="sm" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={refetch}>
                Обновить данные
              </Button>
            </>
          }
        />
        <CardBody className="space-y-4">
          {error ? (
            <div className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/5 px-3 py-2.5 text-sm text-rose-600 dark:text-rose-300">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              {error}
            </div>
          ) : null}

          {loading && !data ? (
            <div className="animate-pulse space-y-3">
              <div className="h-4 w-40 rounded-full bg-slate-200/90 dark:bg-slate-700/70" />
              <div className="h-3 w-full rounded-full bg-slate-200/70 dark:bg-slate-700/50" />
              <div className="h-3 w-2/3 rounded-full bg-slate-200/70 dark:bg-slate-700/50" />
            </div>
          ) : null}

          {job && data ? (
            <section className="space-y-3 rounded-xl border border-slate-200 p-4 dark:border-slate-700" aria-live="polite">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-sm">{data.mail_host}</span>
                  {!domain.is_active ? <Badge tone="muted">Домен отключён</Badge>
                    : job.pending.includes(data.mail_host) ? <Badge tone="warn" dot>Ожидает DNS</Badge>
                    : active ? <Badge tone="ok" dot>Активен</Badge>
                    : job.phase === 'error' ? <Badge tone="error" dot>Ошибка</Badge>
                    : <Badge tone="info" dot>{job.phase === 'issuing' ? 'Выпускается' : 'Ожидает выпуска'}</Badge>}
                </div>
                {user && user.role !== 'viewer' && domain.is_active ? (
                  <Button size="sm" loading={sending || busy} onClick={() => void reconcile()}>
                    {busy ? 'Проверка SAN' : 'Выпустить / обновить SAN'}
                  </Button>
                ) : null}
              </div>
              <p className="text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                Проверяем DNS всех активных доменов. Запрашиваем сертификат только при добавлении готовых имён или продлении.
              </p>
              <p className={job.phase === 'error' ? 'text-sm text-rose-500' : 'text-sm'}>
                {job.message}
              </p>
              <details className="text-xs text-slate-500 dark:text-slate-400">
                <summary className="cursor-pointer">Журнал общего сертификата · {job.history.length}</summary>
                <ul className="mt-2 space-y-2">
                  {job.history.map((item) => (
                    <li key={item.at} className="flex flex-wrap gap-x-3">
                      <time dateTime={item.at}>{formatDateTime(item.at)}</time>
                      <span className={item.phase === 'error' ? 'text-rose-500' : ''}>{item.message}</span>
                    </li>
                  ))}
                </ul>
              </details>
            </section>
          ) : null}

          {data && !data.available ? (
            <div className="flex items-start gap-2 rounded-xl border border-rose-500/25 bg-rose-500/5 px-3 py-2.5 text-sm text-rose-600 dark:text-rose-300">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>
                Файл сертификата не читается — проверьте контейнер{' '}
                <span className="font-mono">acme</span> и том <span className="font-mono">certs</span>.
              </span>
            </div>
          ) : null}

          {data?.available ? (
            <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <TlsFact label="Выпустил">
                {data.issuer_type === 'selfsigned' ? (
                  <span>Самоподписан (выдан самому себе)</span>
                ) : (
                  <span className="font-mono text-xs">{data.issuer ?? '—'}</span>
                )}
              </TlsFact>
              <TlsFact label="Имя (CN)">
                <span className="font-mono text-xs">{(data.subject ?? '—').replace(/^CN=/, '')}</span>
              </TlsFact>
              <TlsFact label="Действителен">
                <div className="flex flex-wrap items-center gap-2">
                  <span>
                    {formatDateTime(data.not_before)} — {formatDateTime(data.not_after)}
                  </span>
                  {data.days_left !== null ? (
                    data.days_left < 0 ? (
                      <Badge tone="error">истёк</Badge>
                    ) : (
                      <Badge tone={data.days_left <= 30 ? 'warn' : 'ok'}>осталось {data.days_left} дн.</Badge>
                    )
                  ) : null}
                </div>
              </TlsFact>
              <TlsFact label="Хост для подключения к MailPoint">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs">{data.mail_host}</span>
                  {data.mail_host_covered ? (
                    <Badge tone="ok">покрыт сертификатом</Badge>
                  ) : (
                    <Badge tone="error">не покрыт</Badge>
                  )}
                </div>
              </TlsFact>
              <TlsFact label="Имя сервера (HELO)">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs">{data.hostname}</span>
                  {data.hostname_covered ? (
                    <Badge tone="ok">покрыт сертификатом</Badge>
                  ) : (
                    <Badge tone="error">не покрыт</Badge>
                  )}
                </div>
              </TlsFact>
              <TlsFact label={`Все имена сертификата (SAN) · ${data.sans.length}`}>
                <div className="flex flex-wrap gap-1.5">
                  {data.sans.length ? (
                    data.sans.map((name) => (
                      <Badge key={name} tone={data.matching_sans.includes(name) ? 'info' : 'muted'} className="font-mono">
                        {name}
                      </Badge>
                    ))
                  ) : (
                    <span className="text-xs text-slate-400">
                      нет — клиенты подключаются к общему хосту {data.hostname}
                    </span>
                  )}
                </div>
              </TlsFact>
              {Object.keys(data.served).length > 0 && (
                <TlsFact label="Сертификат на сервисах">
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(data.served).map(([name, same]) => (
                      <Badge key={name} tone={same === null ? 'warn' : same ? 'ok' : 'error'}>
                        {name}: {same === null ? 'нет ответа' : same ? 'совпадает' : 'отличается'}
                      </Badge>
                    ))}
                  </div>
                </TlsFact>
              )}
              <TlsFact label="Выпуск">
                <div className="flex flex-wrap items-center gap-2">
                  <span>
                    {data.mode === 'acme'
                      ? "Let's Encrypt (автопродление)"
                      : 'Самоподписанный (поддерживается автоматически)'}
                  </span>
                  {data.acme_managed ? <Badge tone="info">контейнер acme</Badge> : null}
                </div>
              </TlsFact>
            </dl>
          ) : null}

          {data && data.warnings.length ? (
            <div className="space-y-1.5 rounded-xl border border-amber-500/25 bg-amber-500/5 px-3 py-2.5">
              {data.warnings.map((warning) => (
                <p key={warning} className="flex items-start gap-2 text-sm text-amber-700 dark:text-amber-300">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{warning}</span>
                </p>
              ))}
            </div>
          ) : null}
        </CardBody>
      </Card>

      <div className="flex items-start gap-2.5 rounded-2xl border border-slate-200/80 bg-white px-4 py-3.5 text-xs text-slate-500 dark:border-slate-800/80 dark:bg-slate-900/60 dark:text-slate-400">
        <CircleDashed className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
        <p className="leading-relaxed">
          Имена для подключений:{' '}
          <span className="font-mono">{data?.mail_host ?? `mail.${domain.name}`}</span> — веб-почта, IMAP и SMTP.
          Выбранный MX проверяется отдельно. <span className="font-mono">{data?.hostname ?? 'MAIL_HOSTNAME'}</span> — HELO
          сервера. Сертификат должен покрывать эти имена. Имена{' '}
          подключения всех активных доменов включаются в
          сертификат <b>автоматически</b> (единый SAN) — при добавлении домена достаточно его DNS.
        </p>
      </div>
    </div>
  );
}

/** Карточка домена с вкладками DNS, DKIM и TLS. */
export function DomainDetail() {
  const params = useParams<{ id: string }>();
  const domainId = Number(params.id);
  const [tab, setTab] = useState<'dns' | 'dkim' | 'tls'>('dns');

  const { data: domains, loading, error } = useFetch(() => domainsApi.list(), []);
  const domain = (domains ?? []).find((item) => item.id === domainId) ?? null;

  return (
    <div>
      <PageHeader
        title={domain ? domain.name : loading ? 'Загрузка…' : 'Домен'}
        description={
          domain
            ? domain.description ?? 'DNS-записи, DKIM-ключи и TLS-сертификат домена.'
            : 'Информация о домене и его криптографических ключах.'
        }
      >
        <Link
          to="/domains"
          className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3.5 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800/80 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <ArrowLeft className="h-4 w-4" />
          К доменам
        </Link>
      </PageHeader>

      {!loading && !domain ? (
        <Card>
          <CardBody className="flex flex-col items-center gap-3 py-12 text-center">
            <XCircle className="h-10 w-10 text-rose-400" />
            <div>
              <p className="text-sm font-semibold text-slate-800 dark:text-slate-100">Домен не найден</p>
              <p className="mt-1 text-xs text-slate-500">
                {error ? `Ошибка загрузки: ${error}` : 'Возможно, домен был удалён.'}
              </p>
            </div>
            <Link
              to="/domains"
              className="text-sm font-medium text-indigo-500 hover:text-indigo-400"
            >
              Вернуться к списку доменов
            </Link>
          </CardBody>
        </Card>
      ) : (
        <>
          {domain ? (
            <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-2xl border border-slate-200/80 bg-white px-4 py-3 dark:border-slate-800/80 dark:bg-slate-900/60">
                <div className="text-xs text-slate-400">Статус</div>
                <div className="mt-1">
                  {domain.is_active ? <Badge tone="ok" dot>Активен</Badge> : <Badge tone="muted" dot>Отключён</Badge>}
                </div>
              </div>
              <div className="rounded-2xl border border-slate-200/80 bg-white px-4 py-3 dark:border-slate-800/80 dark:bg-slate-900/60">
                <div className="text-xs text-slate-400">Ящики</div>
                <div className="mt-1 text-sm font-semibold tabular-nums text-slate-800 dark:text-slate-100">
                  {domain.mailboxes_count} / {domain.max_mailboxes || '∞'}
                </div>
              </div>
              <div className="rounded-2xl border border-slate-200/80 bg-white px-4 py-3 dark:border-slate-800/80 dark:bg-slate-900/60">
                <div className="text-xs text-slate-400">Алиасы</div>
                <div className="mt-1 text-sm font-semibold tabular-nums text-slate-800 dark:text-slate-100">
                  {domain.aliases_count} / {domain.max_aliases || '∞'}
                </div>
              </div>
              <div className="rounded-2xl border border-slate-200/80 bg-white px-4 py-3 dark:border-slate-800/80 dark:bg-slate-900/60">
                <div className="text-xs text-slate-400">Создан</div>
                <div className="mt-1 text-sm font-semibold text-slate-800 dark:text-slate-100">
                  {formatDateTime(domain.created_at)}
                </div>
              </div>
            </div>
          ) : null}

          <Tabs
            items={[
              { id: 'dns', label: 'DNS-записи', icon: <Globe className="h-4 w-4" /> },
              { id: 'dkim', label: 'DKIM', icon: <ShieldCheck className="h-4 w-4" /> },
              { id: 'tls', label: 'TLS-сертификат', icon: <Lock className="h-4 w-4" /> },
            ]}
            active={tab}
            onChange={(id) => setTab(id as 'dns' | 'dkim' | 'tls')}
            className="mb-6"
          />

          {domain ? (
            tab === 'dns' ? (
              <DnsTab domain={domain} />
            ) : tab === 'dkim' ? (
              <DkimTab domain={domain} />
            ) : (
              <TlsTab domain={domain} />
            )
          ) : (
            <div className="flex items-center gap-2 text-sm text-slate-500">
              <CheckCircle2 className="h-4 w-4" /> Загрузка данных домена…
            </div>
          )}
        </>
      )}
    </div>
  );
}
