"""FastAPI application of the MailPoint admin panel.

The panel is served behind nginx under the ``/admin`` prefix which is passed
through unchanged: the API lives at ``/admin/api/*`` and the SPA at ``/admin/*``.
"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from app import __version__
from app.api import admins as admins_api
from app.api import (
    aliases,
    allowlist,
    audit,
    auth,
    collectors,
    dkim,
    domains,
    logs,
    mailboxes,
    queue,
    stats,
    tls,
)
from app.collector import run_forever, wake
from app.config import get_settings
from app.db import get_session_factory
from app.security.csrf import CSRF_HEADER, verify_csrf
from app.services.acme_names import sync_acme_names
from app.security.sessions import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    get_session,
)

logger = logging.getLogger("mailpoint.admin")

API_PREFIX = "/admin/api"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
STATIC_DIR = Path(__file__).resolve().parent / "static"

# Own-account operations every role (including viewer) may perform.
SELF_SERVICE_PATHS = {
    f"{API_PREFIX}/auth/logout",
    f"{API_PREFIX}/auth/password",
    f"{API_PREFIX}/auth/twofa",
    f"{API_PREFIX}/auth/twofa/setup",
    f"{API_PREFIX}/auth/twofa/enable",
}

logging.basicConfig(
    level=get_settings().log_level.upper(),
    format="%(asctime)s %(levelname)-7s [%(name)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def _error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status_code)


def _api_security_check(request: Request) -> Response | None:
    """Auth + CSRF + role enforcement for ``/admin/api/*``.

    Returns a JSON error response when the request must be rejected, otherwise
    ``None``.  Rules:
      * ``/admin/api/healthz`` and ``/admin/api/auth/login`` are public;
      * every other endpoint requires a valid session;
      * non-GET requests require the double-submit CSRF token (except login);
      * ``viewer`` may only use GET, except for own-account operations
        (``/auth/logout``, ``/auth/password``, ``/auth/twofa`` and friends);
      * ``/admin/api/admins`` is superadmin-only.

    Sessions that still wait for their second factor are limited to a small
    allowlist by the ``require_session``/``require_admin`` dependencies.
    """
    path = request.url.path
    if not path.startswith(API_PREFIX):
        return None
    if request.method == "OPTIONS" or path == f"{API_PREFIX}/healthz":
        return None

    sid = request.cookies.get(SESSION_COOKIE)
    session = get_session(sid)

    if path == f"{API_PREFIX}/auth/login":
        return None

    if session is None:
        return _error(401, "Not authenticated")

    if request.method not in SAFE_METHODS:
        cookie_token = request.cookies.get(CSRF_COOKIE)
        header_token = request.headers.get(CSRF_HEADER)
        if not verify_csrf(sid, cookie_token, header_token):
            return _error(403, "CSRF token mismatch")
        if session.role == "viewer" and path not in SELF_SERVICE_PATHS:
            return _error(403, "Insufficient permissions")

    if path.startswith(f"{API_PREFIX}/admins") and session.role != "superadmin":
        return _error(403, "Insufficient permissions")

    return None


def _apply_security_headers(response: Response, request: Request) -> Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    path = request.url.path
    if path.startswith(API_PREFIX):
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/admin/assets/"):
        if response.status_code in (200, 206, 304):
            # Vite добавляет хеш содержимого в имя файла: ассет можно кэшировать навсегда.
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            # Не кэшируем 404/500 на год: после восстановления файла браузер
            # должен иметь возможность запросить его снова.
            response.headers["Cache-Control"] = "no-store"
    else:
        # index.html не кэшируем, чтобы после обновления подхватился новый хеш ассетов.
        response.headers["Cache-Control"] = "no-cache"
    return response


def _publish_acme_names() -> None:
    """Heal the TLS certificate name list (multi-domain) on boot."""
    try:
        db = get_session_factory()()
        try:
            sync_acme_names(db)
        finally:
            db.close()
    except Exception:  # noqa: BLE001 — best-effort, не мешаем старту
        logger.warning("Cannot publish acme names on startup", exc_info=True)


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Publish ACME names and start the optional collector worker."""
    settings = get_settings()
    if not settings.session_secret or not settings.collector_secret:
        raise RuntimeError("SESSION_SECRET и COLLECTOR_SECRET должны быть заданы")
    _publish_acme_names()
    stop = threading.Event()
    worker: threading.Thread | None = None
    if settings.collector_enabled:
        worker = threading.Thread(
            target=run_forever,
            args=(stop,),
            name="mp-mail-collector",
            daemon=True,
        )
        worker.start()
    try:
        yield
    finally:
        stop.set()
        wake()
        if worker is not None:
            worker.join(timeout=30)


def create_app() -> FastAPI:
    """Build the FastAPI application."""
    application = FastAPI(
        title="MailPoint Admin API",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    # ── Error format: {"detail": "<message>"} everywhere ───────────────
    @application.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> Response:
        return JSONResponse({"detail": str(exc.detail)}, status_code=exc.status_code)

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> Response:
        messages: list[str] = []
        for error in exc.errors():
            location = ".".join(
                str(part) for part in error.get("loc", ()) if part not in ("body",)
            )
            message = error.get("msg", "invalid value")
            messages.append(f"{location}: {message}" if location else str(message))
        return JSONResponse(
            {"detail": "; ".join(messages) or "Validation error"},
            status_code=422,
        )

    @application.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> Response:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    # ── Security middleware (headers, CSRF, roles) ─────────────────────
    @application.middleware("http")
    async def security_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        error = _api_security_check(request)
        response = error if error is not None else await call_next(request)
        return _apply_security_headers(response, request)

    # ── JSON API under /admin/api ──────────────────────────────────────
    api_router = APIRouter(prefix=API_PREFIX)

    @api_router.get("/healthz", tags=["meta"])
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    api_router.include_router(auth.router)
    api_router.include_router(domains.router)
    api_router.include_router(dkim.router)
    api_router.include_router(mailboxes.router)
    api_router.include_router(collectors.router)
    api_router.include_router(aliases.router)
    api_router.include_router(allowlist.router)
    api_router.include_router(queue.router)
    api_router.include_router(logs.router)
    api_router.include_router(stats.router)
    api_router.include_router(admins_api.router)
    api_router.include_router(audit.router)
    api_router.include_router(tls.router)
    application.include_router(api_router)

    # ── SPA statics ────────────────────────────────────────────────────
    application.mount(
        "/admin/assets",
        StaticFiles(directory=str(STATIC_DIR / "assets"), check_dir=False),
        name="assets",
    )

    @application.get("/admin/theme-init.js", include_in_schema=False)
    def theme_init() -> Response:
        path = STATIC_DIR / "theme-init.js"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(path, media_type="text/javascript")

    @application.get("/admin/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> Response:
        """Serve the SPA shell for any non-API path under /admin/."""
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        index = STATIC_DIR / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="Frontend is not built")
        return FileResponse(index)

    @application.get("/admin", include_in_schema=False)
    def admin_root() -> Response:
        return RedirectResponse("/admin/", status_code=307)

    @application.get("/", include_in_schema=False)
    def root() -> Response:
        return RedirectResponse("/admin/", status_code=307)

    @application.get("/healthz", include_in_schema=False)
    def root_healthz() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
