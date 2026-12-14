/**
 * Обёртка над fetch для API MailPoint.
 *
 * - база запросов: /admin/api;
 * - сессионная кука mp_session (HttpOnly) уходит автоматически (credentials: 'include');
 * - mutating-запросы несут заголовок X-CSRF-Token из куки mp_csrf;
 * - 401 → событие mp:auth-expired (редирект на /login);
 * - 4xx/5xx → throw ApiError с текстом из {detail}.
 */

export const API_BASE = '/admin/api';
export const AUTH_EXPIRED_EVENT = 'mp:auth-expired';

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export type QueryValue = string | number | boolean | null | undefined;
export type QueryParams = Record<string, QueryValue>;

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  query?: QueryParams;
}

/** Значение CSRF-токена из куки mp_csrf. */
export function getCsrfToken(): string {
  const match = document.cookie.match(/(?:^|;\s*)mp_csrf=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : '';
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function buildUrl(path: string, query?: QueryParams): string {
  const base = API_BASE.endsWith('/') ? API_BASE.slice(0, -1) : API_BASE;
  const suffix = path.startsWith('/') ? path : `/${path}`;
  const search = new URLSearchParams();
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === '') continue;
      search.set(key, String(value));
    }
  }
  const qs = search.toString();
  return `${base}${suffix}${qs ? `?${qs}` : ''}`;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, query } = options;
  const headers: Record<string, string> = { Accept: 'application/json' };

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (method !== 'GET') {
    // По контракту login не требует CSRF-токена.
    const isLogin = path === '/auth/login' || path.startsWith('/auth/login?');
    if (!isLogin) {
      const csrf = getCsrfToken();
      if (csrf) headers['X-CSRF-Token'] = csrf;
    }
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path, query), {
      method,
      headers,
      credentials: 'include',
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'Не удалось соединиться с сервером');
  }

  if (response.status === 401) {
    window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT));
    throw new ApiError(401, 'Сессия истекла. Войдите снова.');
  }

  const text = await response.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text) as unknown;
    } catch {
      data = undefined;
    }
  }

  if (!response.ok) {
    const detail =
      isRecord(data) && typeof data.detail === 'string' ? data.detail : `Ошибка HTTP ${response.status}`;
    throw new ApiError(response.status, detail);
  }

  return data as T;
}

export const api = {
  get<T>(path: string, query?: QueryParams): Promise<T> {
    return request<T>(path, { method: 'GET', query });
  },
  post<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, { method: 'POST', body });
  },
  patch<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, { method: 'PATCH', body });
  },
  put<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, { method: 'PUT', body });
  },
  delete<T>(path: string): Promise<T> {
    return request<T>(path, { method: 'DELETE' });
  },
};
