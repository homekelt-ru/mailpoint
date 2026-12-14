#!/bin/bash
# MailPoint — entrypoint Postfix: рендер конфигов из env, ops-мост, сертификаты.
set -euo pipefail

: "${MAIL_HOSTNAME:?MAIL_HOSTNAME обязателен}"
: "${MAIL_DOMAIN:?MAIL_DOMAIN обязателен}"
: "${DB_PASS_POSTFIX:?DB_PASS_POSTFIX обязателен}"
: "${OPS_BRIDGE_TOKEN:?OPS_BRIDGE_TOKEN обязателен}"

# ── 1. SQL-мапы: секреты рендерятся из env, в образ не попадают ──
for tpl in /etc/postfix/sql-templates/*.cf; do
  name=$(basename "$tpl")
  umask 027
  envsubst '${DB_PASS_POSTFIX}' < "$tpl" > "/etc/postfix/sql/${name}"
done
chgrp postfix /etc/postfix/sql/*.cf 2>/dev/null || true

# ── 2. Параметры из окружения ─────────────────────────────────────
postconf -e "myhostname=${MAIL_HOSTNAME}" \
          "mydomain=${MAIL_DOMAIN}" \
          "myorigin=${MAIL_DOMAIN}" \
          "maillog_file=/var/log/mail/mail.log"

newaliases
postfix set-permissions >/dev/null 2>&1 || true
postfix check >/dev/null 2>&1 || true

# лог-файл читает админка (том logs/) — даём права на чтение
touch /var/log/mail/mail.log /var/log/mail/opsd.log
chmod 644 /var/log/mail/mail.log /var/log/mail/opsd.log

# ── 3. Ops-мост (управление очередью для админки) ─────────────────
nohup python3 /usr/local/bin/opsd.py >/var/log/mail/opsd.log 2>&1 &

# ── 4. certwatch: перечитываем сертификат при замене acme ─────────
. /usr/local/bin/certwatch.sh
certwatch postfix

echo "[postfix] myhostname=${MAIL_HOSTNAME} domain=${MAIL_DOMAIN}"
exec "$@"
