#!/usr/bin/env bash
# Smoke-тесты MailPoint. Запускать на сервере в каталоге проекта.
set -uo pipefail
cd "$(dirname "$0")/.."
source .env 2>/dev/null || { echo "нет .env — выполните make init"; exit 1; }

PASS=0; FAIL=0
ok()   { echo "  ✔ $1"; PASS=$((PASS+1)); }
bad()  { echo "  ✘ $1"; FAIL=$((FAIL+1)); }
check(){ if eval "$2" >/dev/null 2>&1; then ok "$1"; else bad "$1"; fi }

# Отдаёт ли IMAPS тот сертификат, что установлен в /certs (неважно какого он CN).
cert_served_matches() {
  local served installed
  served=$(openssl s_client -connect 127.0.0.1:993 </dev/null 2>/dev/null | openssl x509 -noout -fingerprint -sha256 2>/dev/null)
  installed=$(docker compose exec -T acme openssl x509 -in /certs/mail.crt -noout -fingerprint -sha256 2>/dev/null | tr -d '\r')
  [[ -n "$served" && "$served" == "$installed" ]]
}

# Покрыт ли отдаваемый сертификат именем MAIL_HOSTNAME (по SAN, без доверия к CA).
san_contains_host() {
  local entries
  entries=$(openssl s_client -connect 127.0.0.1:993 -servername "$MAIL_HOSTNAME" </dev/null 2>/dev/null \
    | openssl x509 -noout -ext subjectAltName 2>/dev/null | tr ',' '\n' | sed 's/^[[:space:]]*//')
  grep -qxF "DNS:${MAIL_HOSTNAME}" <<<"$entries"
}

echo "═══ 1. Контейнеры ═══════════════════════════════════════"
for c in mariadb redis rspamd postfix dovecot roundcube admin nginx acme fail2ban; do
  check "$c запущен" "docker compose ps --status running --services | grep -qx $c"
done

check "Fail2ban: SSH, SMTP, IMAP, POP3, Roundcube" "docker compose exec -T fail2ban python3 /start.py check"
echo "═══ 2. Сеть и порты ═════════════════════════════════════"
check "SMTP 25 слушает"      "timeout 5 bash -c 'echo > /dev/tcp/127.0.0.1/25'"
check "SMTPS 465 слушает"    "timeout 5 bash -c 'echo > /dev/tcp/127.0.0.1/465'"
check "Submission 587"       "timeout 5 bash -c 'echo > /dev/tcp/127.0.0.1/587'"
check "IMAPS 993 слушает"    "timeout 5 bash -c 'echo > /dev/tcp/127.0.0.1/993'"
check "HTTPS 443 слушает"    "timeout 5 bash -c 'echo > /dev/tcp/127.0.0.1/443'"

echo "═══ 3. TLS ═════════════════════════════════════════════"
check "SMTP отдаёт баннер"   "bash -c 'exec 3<>/dev/tcp/127.0.0.1/25; head -1 <&3 | grep -q ESMTP'"
check "IMAPS TLS-хендшейк"   "openssl s_client -connect 127.0.0.1:993 -servername $MAIL_HOSTNAME </dev/null 2>/dev/null | grep -q \"BEGIN CERTIFICATE\""
check "IMAPS отдаёт установленный сертификат" "cert_served_matches"
check "сертификат покрывает MAIL_HOSTNAME (SAN)" "san_contains_host"
check "TLSv1.1 отклоняется"  "! openssl s_client -tls1_1 -connect 127.0.0.1:993 </dev/null 2>/dev/null | grep -q 'BEGIN CERTIFICATE'"
check "HTTPS отвечает"        "curl -ksf https://127.0.0.1/healthz -H 'Host: $MAIL_HOSTNAME'"

echo "═══ 4. Почтовая логика ══════════════════════════════════"
check "postfix видит домен в MySQL" \
  "docker compose exec -T postfix postmap -q $MAIL_DOMAIN mysql:/etc/postfix/sql/virtual-mailbox-domains.cf | grep -qx $MAIL_DOMAIN"
check "ops-мост отвечает" \
  "docker compose exec -T postfix curl -sf -H \"X-Auth-Token: $OPS_BRIDGE_TOKEN\" http://localhost:9090/queue"
check "rspamd controller отвечает" \
  "docker compose exec -T postfix curl -sf -H \"Password: $RSPAMD_PASSWORD\" http://rspamd:11334/stat"
check "dovecot авторизация к БД" \
  "docker compose exec -T dovecot doveadm service status"

echo "═══ 5. Веб ══════════════════════════════════════════════"
check "админка отвечает"     "curl -ksf https://127.0.0.1/admin/ -H 'Host: $MAIL_HOSTNAME'"
check "roundcube отвечает"   "curl -ksf https://127.0.0.1/ -H 'Host: $MAIL_HOSTNAME'"

echo "═══════════════════════════════════════════════════════════"
echo "Итог: прошло $PASS, провалено $FAIL"
[[ $FAIL -eq 0 ]]
