/**
 * Типы ответов API MailPoint (база запросов: /admin/api).
 */

export type Role = 'superadmin' | 'admin' | 'viewer';

/* ------------------------------ Аутентификация ------------------------------ */

export interface AuthMe {
  id: number;
  email: string;
  role: Role;
  totp_enabled: boolean;
}

export interface LoginResponse {
  twofa_required: boolean;
}

export interface TwofaResponse {
  ok: boolean;
}

export interface TwofaSetupResponse {
  secret: string;
  otpauth_url: string;
}

/* -------------------------------- Домены -------------------------------- */

export interface Domain {
  id: number;
  name: string;
  mx_host: string | null;
  client_host: string | null;
  description: string | null;
  is_active: boolean;
  quota_bytes: number;
  max_mailboxes: number;
  max_aliases: number;
  mailboxes_count: number;
  aliases_count: number;
  created_at: string;
}

export interface DomainInput {
  client_host?: string | null;
  name: string;
  mx_host?: string | null;
  description?: string | null;
  quota_bytes: number;
  max_mailboxes: number;
  max_aliases: number;
}

export interface DomainPatch {
  client_host?: string | null;
  name?: string;
  mx_host?: string | null;
  description?: string | null;
  quota_bytes?: number;
  max_mailboxes?: number;
  max_aliases?: number;
  is_active?: boolean;
}

export interface DnsRecord {
  type: string;
  host: string;
  value: string;
  ok: boolean | null;
  actual: string | null;
}

export interface DnsResponse {
  records: DnsRecord[];
  verified_at: string | null;
}

export interface DkimKey {
  id: number;
  selector: string;
  bits: number;
  is_active: boolean;
  created_at: string;
  rotated_at: string | null;
  txt_record: string;
}

export interface DkimKeyInput {
  selector: string;
  bits: number;
}

/* ------------------------------ Почтовые ящики ------------------------------ */

export interface Mailbox {
  id: number;
  domain_id: number;
  local_part: string;
  email: string;
  quota_bytes: number;
  is_active: boolean;
  send_only: boolean;
  created_at: string;
  last_login_at: string | null;
  quota_used_bytes: number;
  quota_used_messages: number;
}

export interface MailboxListParams {
  domain_id?: number;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface MailboxListResponse {
  items: Mailbox[];
  total: number;
}

export interface MailboxConnection {
  email: string;
  username: string;
  imap_host: string;
  imap_port: number;
  imap_security: string;
  pop3_host: string;
  pop3_port: number;
  pop3_security: string;
  smtp_host: string;
  smtp_port: number;
  smtp_security: string;
  smtp_starttls_port: number;
  webmail_url: string;
}

export type CollectorProtocol = 'imap' | 'pop3';

export interface MailCollector {
  id: number;
  mailbox_id: number;
  mailbox_email: string;
  label: string;
  protocol: CollectorProtocol;
  host: string;
  port: number;
  username: string;
  folder: string;
  delete_after_fetch: boolean;
  only_new: boolean;
  is_active: boolean;
  interval_minutes: number;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: string;
  last_error: string;
  last_messages: number;
  created_at: string | null;
}

export interface CollectorInput {
  mailbox_id: number;
  label: string;
  protocol: CollectorProtocol;
  host: string;
  port: number;
  username: string;
  password: string;
  folder: string;
  delete_after_fetch: boolean;
  only_new: boolean;
  is_active: boolean;
  interval_minutes: number;
}

export type CollectorPatch = Partial<Omit<CollectorInput, 'mailbox_id'>>;

export interface MailboxInput {
  domain_id: number;
  local_part: string;
  password: string;
  quota_bytes: number;
  is_active: boolean;
  send_only: boolean;
}

export interface MailboxPatch {
  quota_bytes?: number;
  is_active?: boolean;
  send_only?: boolean;
}

/* -------------------------------- Алиасы -------------------------------- */

export interface Alias {
  id: number;
  domain_id: number;
  source: string;
  destination: string;
  is_active: boolean;
  created_at: string;
}

export interface AliasListParams {
  domain_id?: number;
  q?: string;
}

export interface AliasListResponse {
  items: Alias[];
  total: number;
}

export interface AliasInput {
  domain_id: number;
  source: string;
  destination: string;
  is_active: boolean;
}

export interface AliasPatch {
  source?: string;
  destination?: string;
  is_active?: boolean;
}

/* -------------------------------- Очередь -------------------------------- */

export type QueueStatus = 'active' | 'deferred';

export interface QueueItem {
  id: string;
  sender: string;
  recipients: string[];
  size: number;
  arrival: string;
  status: QueueStatus;
  error: string | null;
}

export interface QueueResponse {
  items: QueueItem[];
  total: number;
}

/* --------------------------------- Логи --------------------------------- */

export type LogSource = 'postfix' | 'dovecot' | 'rspamd';

export interface LogLine {
  ts: string;
  text: string;
}

export interface LogsParams {
  source: LogSource;
  q?: string;
  limit?: number;
}

export interface LogsResponse {
  lines: LogLine[];
  truncated: boolean;
}

/* ------------------------------- Статистика ------------------------------- */

export interface RecentLogin {
  email: string;
  at: string;
  ip: string;
}

export interface RecentAuditEntry {
  id: number;
  admin_email: string;
  action: string;
  entity: string;
  entity_id: string | number | null;
  ip: string;
  created_at: string;
}

export interface StatsOverview {
  domains: number;
  mailboxes: number;
  aliases: number;
  queue_size: number;
  rspamd: {
    drop_updated: string | null;
    drop_count: number;
    drop_state: 'ok' | 'stale' | 'missing' | 'unknown';
    scanned: number;
    spam: number;
    ham: number;
  };
  storage_bytes: number;
  mail_disk?: {
    total_bytes: number;
    available_bytes: number;
    total_inodes: number;
    available_inodes: number;
  } | null;
  recent_logins: RecentLogin[];
  recent_audit: RecentAuditEntry[];
}

/* ---------------------------- Администраторы ---------------------------- */

export interface AdminUser {
  id: number;
  email: string;
  role: Role;
  is_active: boolean;
  totp_enabled: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AdminInput {
  email: string;
  password: string;
  role: Role;
}

export interface AdminPatch {
  role?: Role;
  is_active?: boolean;
  password?: string;
}

/* --------------------------------- Аудит --------------------------------- */

export interface AuditEntry {
  id: number;
  admin_email: string;
  action: string;
  entity: string;
  entity_id: string | number | null;
  details: string | Record<string, unknown> | null;
  ip: string;
  created_at: string;
}

export interface AuditParams {
  limit?: number;
  offset?: number;
}

export interface AuditResponse {
  items: AuditEntry[];
  total: number;
}

/* --------------------------------- TLS --------------------------------- */

export type TlsIssuerType = 'letsencrypt' | 'selfsigned' | 'other' | 'unknown';

export interface TlsStatus {
  available: boolean;
  mode: 'selfsigned' | 'acme';
  issuer_type: TlsIssuerType;
  acme_managed: boolean;
  subject: string | null;
  issuer: string | null;
  not_before: string | null;
  not_after: string | null;
  days_left: number | null;
  sans: string[];
  hostname: string;
  hostname_covered: boolean;
  served: Record<string, boolean | null>;
  warnings: string[];
}

interface AcmeEvent {
  at: string;
  phase: string;
  message: string;
}

export interface DomainTlsStatus extends TlsStatus {
  automation: (AcmeEvent & { pending: string[]; history: AcmeEvent[] }) | null;
  domain: string;
  mail_host: string;
  mail_host_covered: boolean;
  matching_sans: string[];
}

/* --------------------------------- Прочее --------------------------------- */

export interface ApiErrorBody {
  detail: string;
}
