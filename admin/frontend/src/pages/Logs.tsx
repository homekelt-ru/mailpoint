import { AlertTriangle, FileText, RefreshCw, ScrollText, Search, Terminal } from 'lucide-react';
import { useEffect, useState } from 'react';
import { logsApi, useFetch } from '../api/hooks';
import type { LogSource } from '../api/types';
import { Badge } from '../components/Badge';
import { Button } from '../components/Button';
import { Card, CardBody, CardHeader } from '../components/Card';
import { PageHeader } from '../components/PageHeader';
import { Select } from '../components/Select';
import { Tabs } from '../components/Tabs';
import { cn, formatTime } from '../lib/utils';

const sources: Array<{ id: LogSource; label: string; icon: typeof Terminal }> = [
  { id: 'postfix', label: 'Postfix', icon: Terminal },
  { id: 'dovecot', label: 'Dovecot', icon: FileText },
  { id: 'rspamd', label: 'Rspamd', icon: ScrollText },
];

const errorPattern = /error|reject|deny|fatal|panic/i;
const warningPattern = /warn|warning|greylist|deferred/i;

function lineTone(text: string): 'error' | 'warn' | 'normal' {
  if (errorPattern.test(text)) return 'error';
  if (warningPattern.test(text)) return 'warn';
  return 'normal';
}

/** Логи Postfix / Dovecot / Rspamd с поиском и подсветкой ошибок. */
export function Logs() {
  const [source, setSource] = useState<LogSource>('postfix');
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState('200');

  useEffect(() => {
    const timer = setTimeout(() => setQuery(search.trim()), 400);
    return () => clearTimeout(timer);
  }, [search]);

  const { data, loading, error, refetch } = useFetch(
    () => logsApi.get({ source, q: query || undefined, limit: Number(limit) }),
    [source, query, limit],
  );

  return (
    <div>
      <PageHeader
        title="Логи"
        description="Журналы почтового стека. Строки с ошибками и отказами подсвечиваются красным."
      >
        <Button
          variant="secondary"
          icon={<RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />}
          onClick={refetch}
        >
          Обновить
        </Button>
      </PageHeader>

      <Tabs
        items={sources.map((item) => ({ id: item.id, label: item.label, icon: <item.icon className="h-4 w-4" /> }))}
        active={source}
        onChange={(id) => setSource(id as LogSource)}
        className="mb-4"
      />

      <Card>
        <CardHeader
          title={`Журнал ${sources.find((item) => item.id === source)?.label ?? ''}`}
          description="Последние записи в формате: время — сообщение"
          actions={
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={data?.truncated ? 'warn' : 'muted'}>
                {data ? `${data.lines.length} строк` : '—'}
              </Badge>
              {data?.truncated ? <Badge tone="warn">Вывод усечён</Badge> : null}
            </div>
          }
        />
        <CardBody className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative w-full max-w-md">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Поиск по записям (например: reject, timeout)…"
                className="w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-900/80 dark:text-slate-100 dark:placeholder:text-slate-500"
              />
            </div>
            <Select
              label=""
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
              containerClassName="w-[150px]"
              options={[
                { value: '50', label: '50 строк' },
                { value: '200', label: '200 строк' },
                { value: '500', label: '500 строк' },
              ]}
            />
          </div>

          {error ? (
            <div className="flex items-center gap-2 rounded-xl border border-rose-500/25 bg-rose-500/5 px-3 py-2.5 text-sm text-rose-600 dark:text-rose-300">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              Не удалось загрузить логи: {error}
            </div>
          ) : null}

          <div className="overflow-hidden rounded-xl border border-slate-200/80 bg-slate-950 dark:border-slate-800">
            <div className="flex items-center gap-2 border-b border-slate-800 bg-slate-900/80 px-4 py-2">
              <span className="h-2.5 w-2.5 rounded-full bg-rose-500/80" />
              <span className="h-2.5 w-2.5 rounded-full bg-amber-500/80" />
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-500/80" />
              <span className="ml-2 font-mono text-[11px] text-slate-500">
                /var/log/mailpoint/{source}.log
              </span>
            </div>
            <div className="max-h-[560px] overflow-y-auto px-3 py-2">
              {loading && !data ? (
                <div className="space-y-1.5 py-3">
                  {Array.from({ length: 12 }, (_, index) => (
                    <div
                      key={index}
                      className={cn(
                        'h-3 animate-pulse rounded-full bg-slate-800/80',
                        index % 3 === 0 ? 'w-11/12' : index % 3 === 1 ? 'w-9/12' : 'w-7/12',
                      )}
                    />
                  ))}
                </div>
              ) : (data?.lines.length ?? 0) === 0 ? (
                <div className="flex flex-col items-center gap-2 py-12 text-center">
                  <Terminal className="h-8 w-8 text-slate-700" />
                  <p className="text-sm font-medium text-slate-400">Записей не найдено</p>
                  <p className="text-xs text-slate-500">
                    {query ? 'Попробуйте изменить поисковый запрос.' : 'Журнал пока пуст.'}
                  </p>
                </div>
              ) : (
                data?.lines.map((line, index) => {
                  const tone = lineTone(line.text);
                  return (
                    <div
                      key={`${line.ts}-${index}`}
                      className={cn(
                        'flex gap-3 rounded-md px-2 py-1 font-mono text-[11px] leading-relaxed',
                        tone === 'error' && 'bg-rose-500/10 text-rose-300',
                        tone === 'warn' && 'bg-amber-500/10 text-amber-200',
                        tone === 'normal' && 'text-slate-300 hover:bg-slate-800/50',
                      )}
                    >
                      <span className="shrink-0 select-none text-slate-500">{formatTime(line.ts)}</span>
                      <span className="break-all whitespace-pre-wrap">{line.text}</span>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs text-slate-400">
            <AlertTriangle className="h-3.5 w-3.5 text-rose-400" />
            Красным выделены строки с error / reject / deny / fatal / panic, жёлтым — предупреждения.
          </div>
        </CardBody>
      </Card>
    </div>
  );
}
