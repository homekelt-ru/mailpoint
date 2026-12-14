import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import { AppErrorBoundary } from './components/ErrorBoundary';
import './index.css';

const CHUNK_RELOAD_KEY = 'mp:chunk-reload-at';
const CHUNK_RELOAD_WINDOW_MS = 10_000;

/**
 * После деплоя у открытой вкладки может отсутствовать старый lazy-чанк.
 * Перезагружаем страницу один раз, чтобы подхватить новый index.html;
 * повторную ошибку покажет ErrorBoundary, а не бесконечный reload.
 */
function reloadOnceForChunkError(): void {
  try {
    const last = Number(sessionStorage.getItem(CHUNK_RELOAD_KEY) ?? 0);
    if (last > 0 && Date.now() - last < CHUNK_RELOAD_WINDOW_MS) return;
    sessionStorage.setItem(CHUNK_RELOAD_KEY, String(Date.now()));
    window.location.reload();
  } catch {
    const url = new URL(window.location.href);
    if (url.searchParams.has('mp_chunk_reload')) return;
    url.searchParams.set('mp_chunk_reload', '1');
    window.location.replace(url.toString());
  }
}

window.addEventListener('vite:preloadError', () => {
  reloadOnceForChunkError();
});

const container = document.getElementById('root');
if (!container) {
  throw new Error('Контейнер #root не найден');
}

createRoot(container).render(
  <StrictMode>
    <AppErrorBoundary>
      <App />
    </AppErrorBoundary>
  </StrictMode>,
);
