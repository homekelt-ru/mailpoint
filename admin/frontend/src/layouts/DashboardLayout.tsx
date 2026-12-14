import {
  Globe,
  Inbox,
  LayoutDashboard,
  LogOut,
  Mail,
  Forward,
  ScrollText,
  Send,
  Settings,
} from 'lucide-react';
import { createContext, useContext, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { Button } from '../components/Button';
import { Logo } from '../components/Logo';
import { ThemeToggle } from '../components/ThemeToggle';
import { cn, initialsOf, roleLabels } from '../lib/utils';
import { useAuth } from '../store/auth';

/**
 * Контейнер для действий страницы в topbar.
 * Страницы рендерят свои кнопки сюда через портал (см. PageHeader).
 */
const TopbarTargetContext = createContext<HTMLElement | null>(null);

export function useTopbarTarget(): HTMLElement | null {
  return useContext(TopbarTargetContext);
}

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  end?: boolean;
}

const navItems: NavItem[] = [
  { to: '/', label: 'Обзор', icon: LayoutDashboard, end: true },
  { to: '/domains', label: 'Домены', icon: Globe },
  { to: '/mailboxes', label: 'Почтовые ящики', icon: Mail },
  { to: '/collectors', label: 'Сборщики', icon: Inbox },
  { to: '/aliases', label: 'Алиасы', icon: Forward },
  { to: '/queue', label: 'Очередь', icon: Send },
  { to: '/logs', label: 'Логи', icon: ScrollText },
  { to: '/settings', label: 'Настройки', icon: Settings },
];

function usePageTitle(): string {
  const { pathname } = useLocation();
  if (pathname === '/') return 'Обзор';
  if (pathname.startsWith('/domains')) return 'Домены';
  if (pathname.startsWith('/mailboxes')) return 'Почтовые ящики';
  if (pathname.startsWith('/collectors')) return 'Сборщики почты';
  if (pathname.startsWith('/aliases')) return 'Алиасы';
  if (pathname.startsWith('/queue')) return 'Очередь';
  if (pathname.startsWith('/logs')) return 'Логи';
  if (pathname.startsWith('/settings')) return 'Настройки';
  return 'MailPoint';
}

/** Основной каркас админ-панели: sidebar + topbar + контент. */
export function DashboardLayout() {
  const { user, logout } = useAuth();
  const [topbarTarget, setTopbarTarget] = useState<HTMLElement | null>(null);
  const pageTitle = usePageTitle();

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950">
      {/* Sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 flex w-20 flex-col border-r border-slate-200/70 bg-white/80 backdrop-blur-xl dark:border-slate-800/70 dark:bg-slate-950/80 lg:w-64">
        <div className="flex h-16 items-center px-4 lg:px-5">
          <div className="flex w-full justify-center lg:justify-start">
            <div className="hidden lg:flex">
              <Logo />
            </div>
            <div className="lg:hidden">
              <Logo compact />
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 px-2.5 py-4 lg:px-3">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              title={item.label}
              className={({ isActive }) =>
                cn(
                  'group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors duration-150',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/40',
                  isActive
                    ? 'bg-indigo-500/10 text-indigo-600 dark:bg-indigo-500/15 dark:text-indigo-300'
                    : 'text-slate-500 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/60 dark:hover:text-slate-100',
                )
              }
            >
              <item.icon className="h-[18px] w-[18px] shrink-0" />
              <span className="hidden truncate lg:inline">{item.label}</span>
            </NavLink>
          ))}
        </nav>

        {/* Низ sidebar: пользователь, тема, выход */}
        <div className="border-t border-slate-200/70 p-3 dark:border-slate-800/70">
          <div className="flex items-center gap-2.5 rounded-xl px-1.5 py-2">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-indigo-500/12 text-xs font-semibold text-indigo-600 dark:bg-indigo-500/15 dark:text-indigo-300">
              {user ? initialsOf(user.email) : '?'}
            </span>
            <div className="hidden min-w-0 flex-1 lg:block">
              <div className="truncate text-xs font-medium text-slate-800 dark:text-slate-100">
                {user?.email ?? '—'}
              </div>
              <div className="text-[10px] font-medium uppercase tracking-wider text-slate-400 dark:text-slate-500">
                {user ? roleLabels[user.role] : ''}
              </div>
            </div>
          </div>
          <div className="mt-1 flex items-center gap-1.5">
            <ThemeToggle />
            <Button
              variant="ghost"
              size="sm"
              icon={<LogOut className="h-4 w-4" />}
              onClick={() => void logout()}
              title="Выйти из аккаунта"
              className="flex-1 justify-start"
            >
              <span className="hidden lg:inline">Выйти</span>
            </Button>
          </div>
        </div>
      </aside>

      {/* Контент */}
      <div className="flex min-h-screen flex-col pl-20 lg:pl-64">
        <header className="sticky top-0 z-20 border-b border-slate-200/70 bg-white/80 backdrop-blur-xl dark:border-slate-800/70 dark:bg-slate-950/70">
          <div className="flex h-16 items-center gap-3 px-4 sm:px-6 lg:px-8">
            <div className="flex items-center gap-2 text-sm">
              <span className="hidden text-slate-400 dark:text-slate-500 sm:inline">MailPoint</span>
              <span className="hidden text-slate-300 dark:text-slate-600 sm:inline">/</span>
              <span className="font-semibold tracking-tight text-slate-900 dark:text-white">{pageTitle}</span>
            </div>
            <div
              ref={setTopbarTarget}
              className="ml-auto flex items-center gap-2"
              aria-label="Действия страницы"
            />
          </div>
        </header>

        <TopbarTargetContext.Provider value={topbarTarget}>
          <main className="mp-gradient flex-1">
            <div className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
              <Outlet />
            </div>
          </main>
        </TopbarTargetContext.Provider>

        <footer className="border-t border-slate-200/60 px-4 py-4 text-center text-xs text-slate-400 dark:border-slate-800/60 dark:text-slate-600 sm:px-6 lg:px-8">
          MailPoint — панель управления почтовым сервером
        </footer>
      </div>
    </div>
  );
}
