import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react';
import { ToastContainer, type ToastItemData, type ToastType } from '../components/Toast';

interface ToastContextValue {
  toasts: ToastItemData[];
  pushToast: (type: ToastType, message: string) => void;
  dismissToast: (id: number) => void;
  success: (message: string) => void;
  error: (message: string) => void;
  info: (message: string) => void;
  warning: (message: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

const TOAST_TTL_MS = 5000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItemData[]>([]);
  const nextIdRef = useRef(1);
  const timersRef = useRef(new Map<number, ReturnType<typeof setTimeout>>());

  const dismissToast = useCallback((id: number) => {
    const timer = timersRef.current.get(id);
    if (timer) {
      clearTimeout(timer);
      timersRef.current.delete(id);
    }
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const pushToast = useCallback(
    (type: ToastType, message: string) => {
      const id = nextIdRef.current++;
      setToasts((current) => [...current.slice(-4), { id, type, message }]);
      const timer = setTimeout(() => dismissToast(id), TOAST_TTL_MS);
      timersRef.current.set(id, timer);
    },
    [dismissToast],
  );

  const success = useCallback((message: string) => pushToast('success', message), [pushToast]);
  const error = useCallback((message: string) => pushToast('error', message), [pushToast]);
  const info = useCallback((message: string) => pushToast('info', message), [pushToast]);
  const warning = useCallback((message: string) => pushToast('warning', message), [pushToast]);

  const value = useMemo<ToastContextValue>(
    () => ({ toasts, pushToast, dismissToast, success, error, info, warning }),
    [toasts, pushToast, dismissToast, success, error, info, warning],
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error('useToast должен использоваться внутри ToastProvider');
  }
  return context;
}
