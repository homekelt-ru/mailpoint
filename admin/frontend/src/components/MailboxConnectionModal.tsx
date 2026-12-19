import { ExternalLink, Laptop } from 'lucide-react';
import { useState } from 'react';
import { mailboxesApi, useFetch } from '../api/hooks';
import type { Mailbox, MailboxConnection } from '../api/types';
import { cn } from '../lib/utils';
import { Button } from './Button';
import { CopyButton } from './CopyButton';
import { Modal } from './Modal';

type ClientId = 'thunderbird' | 'outlook' | 'apple' | 'ios' | 'android';

const CLIENTS: Array<{ id: ClientId; label: string }> = [
  { id: 'thunderbird', label: 'Thunderbird' },
  { id: 'outlook', label: 'Outlook' },
  { id: 'apple', label: 'Apple Mail (Mac)' },
  { id: 'ios', label: 'iPhone / iPad' },
  { id: 'android', label: 'Android' },
];

function profileText(profile: MailboxConnection): string {
  return [
    `Почта: ${profile.email}`,
    `Логин: ${profile.username}`,
    `IMAP: ${profile.imap_host}, порт ${profile.imap_port}, ${profile.imap_security}`,
    `POP3: ${profile.pop3_host}, порт ${profile.pop3_port}, ${profile.pop3_security}`,
    `SMTP: ${profile.smtp_host}, порт ${profile.smtp_port}, ${profile.smtp_security}`,
    `SMTP STARTTLS: ${profile.smtp_host}, порт ${profile.smtp_starttls_port}`,
    `Веб-почта: ${profile.webmail_url}`,
  ].join('\n');
}

function ProtocolCard({
  name,
  host,
  port,
  security,
  note,
}: {
  name: string;
  host: string;
  port: number;
  security: string;
  note?: string;
}) {
  return (
    <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-slate-800/80 dark:bg-slate-950/40">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">{name}</span>
        <CopyButton value={`${host}:${port}`} />
      </div>
      <div className="mt-1.5 break-all font-mono text-sm text-slate-800 dark:text-slate-100">{host}</div>
      <div className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
        Порт {port} · {security}
      </div>
      {note ? <div className="mt-1 text-[11px] text-slate-400">{note}</div> : null}
    </div>
  );
}

function ClientSteps({ client, profile }: { client: ClientId; profile: MailboxConnection }) {
  const imap = `${profile.imap_host}:${profile.imap_port} (${profile.imap_security})`;
  const smtp = `${profile.smtp_host}:${profile.smtp_port} (${profile.smtp_security})`;
  const smtpStarttls = `${profile.smtp_host}:${profile.smtp_starttls_port} (STARTTLS)`;

  const steps: Record<ClientId, string[]> = {
    thunderbird: [
      'Откройте «Меню» → «Создать» → «Учётная запись почты».',
      'Укажите имя, полный адрес и пароль, затем нажмите «Продолжить».',
      `Если автоматический поиск не сработал, выберите «Настроить вручную»: IMAP — ${imap}, SMTP — ${smtp} или ${smtpStarttls}.`,
      'В поле «Имя пользователя» используйте полный адрес почты.',
    ],
    outlook: [
      'Откройте «Файл» → «Добавить учётную запись».',
      'Введите адрес и выберите «Дополнительные параметры» → «Настроить вручную».',
      `Выберите IMAP: входящая — ${imap}, исходящая — ${smtp} или ${smtpStarttls}.`,
      'В качестве имени пользователя укажите полный адрес почты.',
    ],
    apple: [
      'Откройте приложение «Почта» и выберите в строке меню «Почта» → «Добавить учётную запись…». Другой путь: «Системные настройки» → «Учётные записи интернета» → «Добавить учётную запись…».',
      'Выберите «Другая учётная запись Почты…», введите имя, полный адрес и пароль ящика и нажмите «Войти».',
      `Если Почта сообщит «Не удалось проверить имя или пароль учётной записи», заполните поля вручную: тип — IMAP, имя пользователя — ${profile.username}, сервер входящей почты — ${profile.imap_host}, сервер исходящей почты — ${profile.smtp_host}.`,
      `Порты задаются после добавления: «Почта» → «Настройки…» → «Учётные записи» → «Настройки сервера». Снимите флажок «Автоматически управлять настройками подключения» и укажите входящую ${imap}, исходящую ${smtp} или ${smtpStarttls}. Включите «Использовать TLS/SSL», аутентификация — «Пароль».`,
    ],
    ios: [
      'Откройте «Настройки» → «Приложения» → «Почта» → «Учётные записи почты» → «Новая учётная запись». В iOS 17 и старше: «Настройки» → «Почта» → «Учётные записи».',
      'Выберите «Другое» → «Новая учётная запись», введите имя, полный адрес и пароль и нажмите «Далее».',
      `Выберите IMAP. Сервер входящей почты — ${profile.imap_host}, сервер исходящей — ${profile.smtp_host}. Имя пользователя в обоих разделах — ${profile.username}.`,
      `Если подключение не удалось, откройте учётную запись → «Дополнительно» и проверьте входящую ${imap}, затем «Сервер исходящей почты» → основной сервер: ${smtp} или ${smtpStarttls}. «Использовать SSL» должно быть включено.`,
    ],
    android: [
      'Откройте Gmail → «Добавить учётную запись» → «Другая».',
      'Введите адрес почты и выберите «Настроить вручную» → IMAP.',
      `Входящая — ${imap}, исходящая — ${smtp} или ${smtpStarttls}.`,
      'Логин и пароль — как у почтового ящика.',
    ],
  };

  return (
    <ol className="space-y-2 text-sm text-slate-600 dark:text-slate-300">
      {steps[client].map((step, index) => (
        <li key={step} className="flex gap-2.5">
          <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-indigo-500/10 text-[11px] font-semibold text-indigo-500">
            {index + 1}
          </span>
          <span>{step}</span>
        </li>
      ))}
    </ol>
  );
}

/** Подсказка по настройке популярных почтовых клиентов для выбранного ящика. */
export function MailboxConnectionModal({
  mailbox,
  editable,
  onClose,
}: {
  mailbox: Mailbox | null;
  editable: boolean;
  onClose: () => void;
}) {
  const [client, setClient] = useState<ClientId>('thunderbird');
  const { data: profile, loading, error } = useFetch<MailboxConnection | null>(
    () => (mailbox ? mailboxesApi.connection(mailbox.id) : Promise.resolve(null)),
    [mailbox?.id],
  );

  return (
    <Modal
      open={mailbox !== null}
      onClose={onClose}
      title="Подключение почтового клиента"
      description={mailbox ? `Ящик: ${mailbox.email}` : undefined}
      size="lg"
      footer={
        <>
          {profile && !loading && !error && profile.email === mailbox?.email ? (
            <CopyButton value={profileText(profile)} label="Скопировать настройки" size="md" withLabel />
          ) : null}
          <Button variant="secondary" onClick={onClose}>
            Закрыть
          </Button>
        </>
      }
    >
      {loading ? (
        <div className="py-10 text-center text-sm text-slate-400">Загрузка настроек…</div>
      ) : error ? (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/5 px-4 py-3 text-sm text-rose-600 dark:text-rose-300">
          Не удалось загрузить настройки: {error}
        </div>
      ) : profile && mailbox && profile.email === mailbox.email ? (
        <div className="space-y-5">
          {!mailbox.is_active || mailbox.send_only ? (
            <div className="space-y-1 rounded-xl border border-amber-500/30 bg-amber-500/5 px-4 py-3 text-sm text-amber-700 dark:text-amber-300">
              {!mailbox.is_active ? (
                <p>Ящик отключён: вход по IMAP, POP3 и SMTP не работает, пока его не включат.</p>
              ) : null}
              {mailbox.send_only ? (
                <p>Режим «только отправка»: входящие письма для этого ящика не принимаются.</p>
              ) : null}
            </div>
          ) : null}
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3 dark:border-slate-800/80 dark:bg-slate-950/40">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                Адрес и логин
              </span>
              <CopyButton value={profile.username} label="Скопировать логин" />
            </div>
            <div className="mt-1.5 break-all font-mono text-sm text-slate-800 dark:text-slate-100">
              {profile.email}
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
              {editable
                ? 'Пароль — тот, который задан для ящика. Если он забыт, смените его кнопкой с ключом в списке ящиков.'
                : 'Пароль — тот, который задан для ящика. Если он забыт, обратитесь к администратору.'}
            </p>
          </div>

          <div>
            <div className="mb-2 flex items-center gap-2 text-sm font-medium text-slate-700 dark:text-slate-200">
              <Laptop className="h-4 w-4 text-slate-400" />
              Серверы и порты
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <ProtocolCard
                name="IMAP"
                host={profile.imap_host}
                port={profile.imap_port}
                security={profile.imap_security}
              />
              <ProtocolCard
                name="POP3"
                host={profile.pop3_host}
                port={profile.pop3_port}
                security={profile.pop3_security}
              />
              <ProtocolCard
                name="SMTP"
                host={profile.smtp_host}
                port={profile.smtp_port}
                security={profile.smtp_security}
                note={`Порт ${profile.smtp_starttls_port} · STARTTLS`}
              />
            </div>
          </div>

          <div>
            <div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1 dark:bg-slate-800/60">
              {CLIENTS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setClient(item.id)}
                  className={cn(
                    'flex-1 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors',
                    client === item.id
                      ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white'
                      : 'text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200',
                  )}
                >
                  {item.label}
                </button>
              ))}
            </div>
            <div className="mt-3 rounded-xl border border-slate-200/80 p-4 dark:border-slate-800/80">
              <ClientSteps client={client} profile={profile} />
            </div>
          </div>

          <a
            href={profile.webmail_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-300"
          >
            Открыть веб-почту
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </div>
      ) : null}
    </Modal>
  );
}
