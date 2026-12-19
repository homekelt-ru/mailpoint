#!/usr/bin/env bash
# Генерация .env с криптостойкими секретами (идемпотентно).
set -euo pipefail

cd "$(dirname "$0")/.."
ENV_FILE=".env"

rand() { openssl rand -base64 64 | tr -dc 'A-Za-z0-9' | cut -c1-"${1:-40}"; }

if [[ -f "$ENV_FILE" ]]; then
  echo "• .env уже существует — не трогаю (удалите файл для полной регенерации)"
  exit 0
fi

umask 077
cat > "$ENV_FILE" <<EOF
# Сгенерировано scripts/gen-env.sh — $(date -u +%FT%TZ)
MAIL_HOSTNAME=${MAIL_HOSTNAME:-mail.example.com}
MAIL_DOMAIN=${MAIL_DOMAIN:-example.com}
ADMIN_EMAIL=${ADMIN_EMAIL:-admin@example.com}
TZ=Europe/Moscow

TLS_MODE=${TLS_MODE:-selfsigned}
ACME_EMAIL=${ACME_EMAIL:-admin@example.com}

DB_ROOT_PASSWORD=$(rand 32)
MAILPOINT_DB_PASSWORD=$(rand 32)
ROUNDCUBE_DB_PASSWORD=$(rand 32)
DB_PASS_POSTFIX=$(rand 32)
DB_PASS_DOVECOT=$(rand 32)
DB_PASS_ROUNDCUBE=$(rand 32)
MAIL_IP=${MAIL_IP:-}

REDIS_PASSWORD=$(rand 32)
ADMIN_SESSION_SECRET=$(rand 48)
ROUNDCUBE_DES_KEY=$(rand 24)
COLLECTOR_SECRET=$(rand 48)
SRS_SECRET=$(rand 32)
OPS_BRIDGE_TOKEN=$(rand 48)
RSPAMD_PASSWORD=$(rand 32)

DKIM_SELECTOR=${DKIM_SELECTOR:-mailpoint2026}
EOF

echo "• .env создан ($(wc -l < "$ENV_FILE") строк), права $(stat -c '%a' "$ENV_FILE")"
echo "• Проверьте MAIL_HOSTNAME / MAIL_DOMAIN / ADMIN_EMAIL перед запуском"
