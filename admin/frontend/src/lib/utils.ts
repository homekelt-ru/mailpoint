import type { Role } from '../api/types';

/**
 * Склеивает классы Tailwind, пропуская пустые значения.
 */
export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ');
}

const BYTE_UNITS = ['Б', 'КБ', 'МБ', 'ГБ', 'ТБ'] as const;

/** Человекочитаемый размер: 1536 → "1,5 КБ". */
export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || Number.isNaN(bytes)) return '—';
  if (bytes <= 0) return '0 Б';
  const unitIndex = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), BYTE_UNITS.length - 1);
  const value = bytes / Math.pow(1024, unitIndex);
  const rounded = unitIndex === 0 || value >= 100 ? Math.round(value) : Math.round(value * 10) / 10;
  return `${rounded.toLocaleString('ru-RU')} ${BYTE_UNITS[unitIndex]}`;
}

/** 1073741824 → 1 (ГБ). */
export function bytesToGb(bytes: number): string {
  if (!bytes || bytes <= 0) return '0';
  const gb = bytes / Math.pow(1024, 3);
  return Number.isInteger(gb) ? String(gb) : gb.toFixed(2);
}

/** 5 → 5368709200. */
export function gbToBytes(gb: number): number {
  return Math.round(gb * Math.pow(1024, 3));
}

const dateTimeFormatter = new Intl.DateTimeFormat('ru-RU', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
});

const timeFormatter = new Intl.DateTimeFormat('ru-RU', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
});

/** Дата и время в русской локали; «—» для пустых значений. */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return dateTimeFormatter.format(date);
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return timeFormatter.format(date);
}

/** Относительное время: «2 мин назад». */
export function formatRelative(value: string | null | undefined): string {
  if (!value) return 'никогда';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const diffMs = Date.now() - date.getTime();
  const minutes = Math.round(diffMs / 60000);
  if (minutes < 1) return 'только что';
  if (minutes < 60) return `${minutes} мин назад`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} ч назад`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days} дн назад`;
  return formatDateTime(value);
}

/** Случайный пароль заданной длины. */
export function generatePassword(length = 16): string {
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%^&*-_=+';
  const values = new Uint32Array(length);
  crypto.getRandomValues(values);
  let password = '';
  for (const value of values) {
    password += alphabet[value % alphabet.length];
  }
  return password;
}

export const roleLabels: Record<Role, string> = {
  superadmin: 'Суперадмин',
  admin: 'Администратор',
  viewer: 'Наблюдатель',
};

export function roleBadgeTone(role: Role): 'accent' | 'info' | 'muted' {
  if (role === 'superadmin') return 'accent';
  if (role === 'admin') return 'info';
  return 'muted';
}

/** Порядок ролей: viewer < admin < superadmin. */
const roleWeight: Record<Role, number> = { viewer: 0, admin: 1, superadmin: 2 };

export function hasRole(actual: Role, required: Role): boolean {
  return roleWeight[actual] >= roleWeight[required];
}

export function canEdit(role: Role | undefined): boolean {
  return role !== undefined && role !== 'viewer';
}

export function canManageAdmins(role: Role | undefined): boolean {
  return role === 'superadmin';
}

/** Первая буква/инициалы для аватара. */
export function initialsOf(email: string): string {
  const clean = email.trim();
  if (!clean) return '?';
  const parts = clean.split('@')[0].split(/[._-]/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return clean.slice(0, 2).toUpperCase();
}

/** Корректен ли домен вида example.com. */
export function isValidDomain(value: string): boolean {
  return /^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$/i.test(value.trim());
}

/** Корректна ли локальная часть адреса (local-part). */
export function isValidLocalPart(value: string): boolean {
  return /^[a-z0-9]([a-z0-9._+-]{0,63}[a-z0-9])?$/i.test(value.trim());
}
