import { ArrowLeft, KeyRound, Lock, Mail, ShieldCheck } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { Button } from '../components/Button';
import { Input } from '../components/Input';
import { Logo } from '../components/Logo';
import { useAuth } from '../store/auth';
import { useToast } from '../store/toast';

/** Экран входа: email/пароль, затем 6-значный TOTP-код при включённой 2FA. */
export function Login() {
  const { user, loading: authLoading, login, verifyTwofa } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();

  const [step, setStep] = useState<'credentials' | 'twofa'>('credentials');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!authLoading && user) {
    return <Navigate to="/" replace />;
  }

  async function handleCredentialsSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError(null);

    if (!email.trim() || !password) {
      setError('Введите email и пароль');
      return;
    }

    setBusy(true);
    try {
      const result = await login(email.trim(), password);
      if (result.twofa_required) {
        setStep('twofa');
        toast.info('Введите код двухфакторной аутентификации');
      } else {
        toast.success('Добро пожаловать в MailPoint!');
        navigate('/', { replace: true });
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Не удалось войти';
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  }

  async function handleTwofaSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError(null);

    const cleanCode = code.trim();
    if (!/^\d{6}$/.test(cleanCode)) {
      setError('Код должен состоять из 6 цифр');
      return;
    }

    setBusy(true);
    try {
      await verifyTwofa(cleanCode);
      toast.success('Двухфакторная аутентификация подтверждена');
      navigate('/', { replace: true });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Неверный код';
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mp-gradient flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-8 flex flex-col items-center gap-3 text-center">
          <Logo compact className="scale-110" />
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-white">
              MailPoint
            </h1>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
              Панель управления почтовым сервером
            </p>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-panel dark:border-slate-800/80 dark:bg-slate-900/80 sm:p-8">
          {step === 'credentials' ? (
            <form onSubmit={(event) => void handleCredentialsSubmit(event)} className="space-y-4" noValidate>
              <div>
                <h2 className="text-base font-semibold text-slate-900 dark:text-white">Вход в аккаунт</h2>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Используйте данные администратора почтового сервера
                </p>
              </div>

              <Input
                label="Email"
                type="email"
                autoComplete="username"
                placeholder="admin@mailpoint.local"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                icon={<Mail className="h-4 w-4" />}
                autoFocus
                required
              />
              <Input
                label="Пароль"
                type="password"
                autoComplete="current-password"
                placeholder="••••••••"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                icon={<Lock className="h-4 w-4" />}
                required
              />

              {error ? (
                <div className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs font-medium text-rose-600 dark:text-rose-300">
                  {error}
                </div>
              ) : null}

              <Button type="submit" size="lg" loading={busy} className="w-full" icon={<KeyRound className="h-4 w-4" />}>
                {busy ? 'Входим…' : 'Войти'}
              </Button>
            </form>
          ) : (
            <form onSubmit={(event) => void handleTwofaSubmit(event)} className="space-y-4" noValidate>
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-500/12 text-indigo-500 dark:bg-indigo-500/15">
                  <ShieldCheck className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                    Двухфакторная аутентификация
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                    Введите 6-значный код из приложения-аутентификатора
                  </p>
                </div>
              </div>

              <Input
                label="Код подтверждения"
                inputMode="numeric"
                autoComplete="one-time-code"
                placeholder="123456"
                maxLength={6}
                value={code}
                onChange={(event) => setCode(event.target.value.replace(/\D/g, ''))}
                className="text-center font-mono text-lg tracking-[0.5em]"
                autoFocus
                required
              />

              {error ? (
                <div className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs font-medium text-rose-600 dark:text-rose-300">
                  {error}
                </div>
              ) : null}

              <Button type="submit" size="lg" loading={busy} className="w-full">
                Подтвердить
              </Button>

              <button
                type="button"
                onClick={() => {
                  setStep('credentials');
                  setCode('');
                  setError(null);
                }}
                className="inline-flex w-full items-center justify-center gap-1.5 text-xs font-medium text-slate-500 transition-colors hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Вернуться ко входу
              </button>
            </form>
          )}
        </div>

        <p className="mt-6 text-center text-xs text-slate-400 dark:text-slate-600">
          Соединение защищено · Сессия управляется сервером
        </p>
      </div>
    </div>
  );
}
