#!/bin/bash
# MailPoint — entrypoint Dovecot: рендер SQL-конфигов из env, certwatch.
set -euo pipefail

: "${DB_PASS_DOVECOT:?DB_PASS_DOVECOT обязателен}"
: "${RSPAMD_PASSWORD:?RSPAMD_PASSWORD обязателен}"
install -m 0640 -o root -g vmail /dev/null /run/mp-rspamd.header
printf 'Password: %s\n' "$RSPAMD_PASSWORD" > /run/mp-rspamd.header
unset RSPAMD_PASSWORD
for script in /etc/dovecot/sieve/*.sieve; do
  sievec "$script"
done

# ── SQL-конфиги рендерятся из env (секретов в образе нет) ──
for tpl in /etc/dovecot/sql-templates/*.ext; do
  name=$(basename "$tpl")
  umask 027
  envsubst '${DB_PASS_DOVECOT}' < "$tpl" > "/etc/dovecot/${name}"
  chown root:dovecot "/etc/dovecot/${name}" 2>/dev/null || true
done

mkdir -p /var/mail/vhosts
# Владелец корня уже vmail; рекурсивный chown на большом архиве замедляет старт.
chown vmail:vmail /var/mail/vhosts

mkdir -p /lmtp
chown vmail:mpanel /lmtp 2>/dev/null || true
chmod 0770 /lmtp

# сокеты для Postfix (общий том; каталог может быть пуст при первом старте)
mkdir -p /var/spool/postfix/private
chown postfix:postfix /var/spool/postfix/private 2>/dev/null || true

# лог-файл читает админка (том logs/)
touch /var/log/mail/dovecot.log
chmod 644 /var/log/mail/dovecot.log

# ── certwatch: перезагрузка при замене сертификата ──────────
. /usr/local/bin/certwatch.sh
certwatch dovecot

echo "[dovecot] vhosts=/var/mail/vhosts"
exec "$@"
