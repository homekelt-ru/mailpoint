import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './client';
import type {
  AdminInput,
  AdminPatch,
  AdminUser,
  Alias,
  AliasInput,
  AliasListParams,
  AliasListResponse,
  AliasPatch,
  AuditParams,
  AuditResponse,
  AuthMe,
  CollectorInput,
  CollectorPatch,
  DkimKey,
  DkimKeyInput,
  DnsResponse,
  Domain,
  DomainInput,
  DomainPatch,
  DomainTlsStatus,
  LogsParams,
  LogsResponse,
  LoginResponse,
  Mailbox,
  MailboxConnection,
  MailboxInput,
  MailboxListParams,
  MailboxListResponse,
  MailboxPatch,
  MailCollector,
  QueueResponse,
  StatsOverview,
  TlsStatus,
  TwofaResponse,
  TwofaSetupResponse,
} from './types';

/* ------------------------------ Универсальные хуки ------------------------------ */

export interface FetchState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  refetch: () => void;
}

/**
 * Загрузка данных с состоянием и возможностью повторить запрос.
 * Пока идёт повторная загрузка, предыдущие данные сохраняются (без мигания).
 */
export function useFetch<T>(fetcher: () => Promise<T>, deps: ReadonlyArray<unknown>): FetchState<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetcherRef
      .current()
      .then((result) => {
        if (cancelled) return;
        setData(result);
        setError(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : 'Неизвестная ошибка загрузки');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);

  const refetch = useCallback(() => setTick((value) => value + 1), []);
  return { data, loading, error, refetch };
}

export interface MutationState<TArgs extends unknown[], TResult> {
  mutate: (...args: TArgs) => Promise<TResult | null>;
  loading: boolean;
  error: string | null;
  reset: () => void;
}

/**
 * Запуск мутации с индикатором загрузки. Возвращает null, если запрос завершился ошибкой.
 */
export function useMutation<TArgs extends unknown[], TResult>(
  fn: (...args: TArgs) => Promise<TResult>,
): MutationState<TArgs, TResult> {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const mutate = useCallback(async (...args: TArgs): Promise<TResult | null> => {
    if (mountedRef.current) {
      setLoading(true);
      setError(null);
    }
    try {
      return await fnRef.current(...args);
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : 'Неизвестная ошибка');
      }
      return null;
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, []);

  const reset = useCallback(() => {
    setError(null);
    setLoading(false);
  }, []);

  return { mutate, loading, error, reset };
}

/* --------------------------------- Эндпоинты --------------------------------- */

export const authApi = {
  me: () => api.get<AuthMe>('/auth/me'),
  login: (email: string, password: string) =>
    api.post<LoginResponse>('/auth/login', { email, password }),
  twofa: (code: string) => api.post<TwofaResponse>('/auth/twofa', { code }),
  logout: () => api.post<void>('/auth/logout'),
  twofaSetup: () => api.post<TwofaSetupResponse>('/auth/twofa/setup'),
  twofaEnable: (code: string) => api.post<TwofaResponse>('/auth/twofa/enable', { code }),
  changePassword: (old_password: string, new_password: string) =>
    api.post<void>('/auth/password', { old_password, new_password }),
};

export type SenderList = 'allowlist' | 'blocklist' | 'fail2ban';
export type SenderEntry = { kind: 'domain' | 'ip'; value: string };
export const senderListApi = (list: SenderList) => ({
  list: () => api.get<SenderEntry[]>(`/${list}`),
  add: (entry: SenderEntry) => api.post(`/${list}`, entry),
  remove: (entry: SenderEntry) =>
    api.delete(`/${list}/${entry.kind}/${encodeURIComponent(entry.value)}`),
});

export interface Fail2banBan {
  ip: string;
  jails: string[];
  until: string | null;
}

export const fail2banApi = {
  bans: () => api.get<Fail2banBan[]>('/fail2ban/bans'),
  unban: (ip: string) => api.post<void>('/fail2ban/unban', { ip }),
};

export const domainsApi = {
  list: () => api.get<Domain[]>('/domains'),
  create: (body: DomainInput) => api.post<Domain>('/domains', body),
  update: (id: number, body: DomainPatch) => api.patch<Domain>(`/domains/${id}`, body),
  remove: (id: number) => api.delete<void>(`/domains/${id}`),
  dns: (id: number) => api.get<DnsResponse>(`/domains/${id}/dns`),
  tls: (id: number) => api.get<DomainTlsStatus>(`/domains/${id}/tls`),
  dkim: (id: number) => api.get<DkimKey[]>(`/domains/${id}/dkim`),
  dkimCreate: (id: number, body: DkimKeyInput) => api.post<DkimKey>(`/domains/${id}/dkim`, body),
  dkimRotate: (keyId: number) => api.post<DkimKey>(`/dkim/${keyId}/rotate`),
  dkimActivate: (keyId: number) => api.post<DkimKey>(`/dkim/${keyId}/activate`),
};

export const mailboxesApi = {
  list: (params: MailboxListParams = {}) =>
    api.get<MailboxListResponse>('/mailboxes', {
      domain_id: params.domain_id,
      q: params.q,
      limit: params.limit,
      offset: params.offset,
    }),
  create: (body: MailboxInput) => api.post<Mailbox>('/mailboxes', body),
  update: (id: number, body: MailboxPatch) => api.patch<Mailbox>(`/mailboxes/${id}`, body),
  connection: (id: number) => api.get<MailboxConnection>(`/mailboxes/${id}/connection`),
  setPassword: (id: number, password: string) => api.post<void>(`/mailboxes/${id}/password`, { password }),
  remove: (id: number) => api.delete<void>(`/mailboxes/${id}`),
};

export const collectorsApi = {
  list: () => api.get<MailCollector[]>('/collectors'),
  create: (body: CollectorInput) => api.post<MailCollector>('/collectors', body),
  update: (id: number, body: CollectorPatch) => api.patch<MailCollector>(`/collectors/${id}`, body),
  remove: (id: number) => api.delete<void>(`/collectors/${id}`),
  run: (id: number) => api.post<void>(`/collectors/${id}/run`),
};

export const aliasesApi = {
  list: (params: AliasListParams = {}) =>
    api.get<AliasListResponse>('/aliases', { domain_id: params.domain_id, q: params.q }),
  create: (body: AliasInput) => api.post<Alias>('/aliases', body),
  update: (id: number, body: AliasPatch) => api.patch<Alias>(`/aliases/${id}`, body),
  remove: (id: number) => api.delete<void>(`/aliases/${id}`),
};

export const queueApi = {
  list: () => api.get<QueueResponse>('/queue'),
  flush: () => api.post<void>('/queue/flush'),
  remove: (itemId: string) => api.delete<void>(`/queue/${itemId}`),
};

export const logsApi = {
  get: (params: LogsParams) =>
    api.get<LogsResponse>('/logs', { source: params.source, q: params.q, limit: params.limit }),
};

export const statsApi = {
  overview: () => api.get<StatsOverview>('/stats/overview'),
};

export const adminsApi = {
  list: () => api.get<AdminUser[]>('/admins'),
  create: (body: AdminInput) => api.post<AdminUser>('/admins', body),
  update: (id: number, body: AdminPatch) => api.patch<AdminUser>(`/admins/${id}`, body),
  remove: (id: number) => api.delete<void>(`/admins/${id}`),
};

export const auditApi = {
  list: (params: AuditParams = {}) =>
    api.get<AuditResponse>('/audit', { limit: params.limit, offset: params.offset }),
};

export const tlsApi = {
  reconcile: () => api.post<{ ok: boolean }>('/tls/reconcile'),
  status: () => api.get<TlsStatus>('/tls/status'),
};
