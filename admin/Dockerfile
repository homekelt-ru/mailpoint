# syntax=docker/dockerfile:1
# MailPoint admin panel — build context is the admin/ directory.

# ── Stage 1: SPA build (vite, base '/admin/') ──────────────────────────
FROM node:20-alpine AS frontend

WORKDIR /app
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── Stage 2: runtime ──────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

# curl is used by the HEALTHCHECK below.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY --from=frontend /app/dist ./app/static

# DKIM keys are written to the shared rspamd_dkim volume and the ACME name
# list to the shared acme_names volume; pre-creating the mount points with the
# panel user's ownership makes first-time volumes usable.
RUN mkdir -p /var/lib/rspamd/dkim /var/log/mail /acme-names /exceptions \
    && groupadd --gid 11333 apanel \
    && useradd --create-home --uid 11333 --gid 11333 --shell /usr/sbin/nologin apanel \
    && chown -R apanel:apanel /srv/app /var/lib/rspamd/dkim /acme-names /exceptions

USER apanel

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fs http://localhost:8000/healthz || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
