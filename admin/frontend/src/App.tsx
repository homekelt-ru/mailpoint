import { lazy, Suspense, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { FullPageLoader, LoadingSpinner } from './components/LoadingSpinner';
import { DashboardLayout } from './layouts/DashboardLayout';
import { hasRole } from './lib/utils';
import { AuthProvider, useAuth } from './store/auth';
import { ThemeProvider } from './store/theme';
import { ToastProvider } from './store/toast';
import type { Role } from './api/types';

// Страницы грузятся отдельными чанками: стартовый экран не тянет recharts и
// код всех разделов админки.
const Aliases = lazy(() => import('./pages/Aliases').then((m) => ({ default: m.Aliases })));
const Collectors = lazy(() => import('./pages/Collectors').then((m) => ({ default: m.Collectors })));
const Dashboard = lazy(() => import('./pages/Dashboard').then((m) => ({ default: m.Dashboard })));
const DomainDetail = lazy(() => import('./pages/DomainDetail').then((m) => ({ default: m.DomainDetail })));
const Domains = lazy(() => import('./pages/Domains').then((m) => ({ default: m.Domains })));
const Login = lazy(() => import('./pages/Login').then((m) => ({ default: m.Login })));
const Logs = lazy(() => import('./pages/Logs').then((m) => ({ default: m.Logs })));
const Mailboxes = lazy(() => import('./pages/Mailboxes').then((m) => ({ default: m.Mailboxes })));
const Queue = lazy(() => import('./pages/Queue').then((m) => ({ default: m.Queue })));
const Settings = lazy(() => import('./pages/Settings').then((m) => ({ default: m.Settings })));

function PageFallback() {
  return (
    <div className="flex min-h-[50vh] items-center justify-center">
      <LoadingSpinner size="lg" label="Загрузка страницы…" />
    </div>
  );
}

function page(element: ReactNode) {
  return <Suspense fallback={<PageFallback />}>{element}</Suspense>;
}

/** Защита маршрута: требует сессию и (опционально) минимальную роль. */
function ProtectedRoute({ children, minRole }: { children: ReactNode; minRole?: Role }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) return <FullPageLoader label="Проверяем сессию…" />;
  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }
  if (minRole && !hasRole(user.role, minRole)) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}

function AppRoutes() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <Suspense fallback={<FullPageLoader />}>
            <Login />
          </Suspense>
        }
      />
      <Route
        element={
          <ProtectedRoute>
            <DashboardLayout />
          </ProtectedRoute>
        }
      >
        <Route path="/" element={page(<Dashboard />)} />
        <Route path="/domains" element={page(<Domains />)} />
        <Route path="/domains/:id" element={page(<DomainDetail />)} />
        <Route path="/mailboxes" element={page(<Mailboxes />)} />
        <Route path="/collectors" element={page(<Collectors />)} />
        <Route path="/aliases" element={page(<Aliases />)} />
        <Route path="/queue" element={page(<Queue />)} />
        <Route path="/logs" element={page(<Logs />)} />
        <Route path="/settings" element={page(<Settings />)} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter basename="/admin">
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}
