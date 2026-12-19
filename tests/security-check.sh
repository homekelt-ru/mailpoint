#!/usr/bin/env bash
# Проверки безопасности MailPoint. Запускать на сервере в каталоге проекта.
set -uo pipefail
cd "$(dirname "$0")/.."
source .env 2>/dev/null || { echo "нет .env — выполните make init"; exit 1; }

PASS=0; FAIL=0
ok()   { echo "  ✔ $1"; PASS=$((PASS+1)); }
bad()  { echo "  ✘ $1"; FAIL=$((FAIL+1)); }
check(){ if eval "$2" >/dev/null 2>&1; then ok "$1"; else bad "$1"; fi }

echo "═══ SSH ═════════════════════════════════════════════════"
check "парольный вход SSH отключён" \
  "grep -q '^PasswordAuthentication no' /etc/ssh/sshd_config.d/00-mailpoint.conf"
check "root только по ключу" \
  "grep -q '^PermitRootLogin prohibit-password' /etc/ssh/sshd_config.d/00-mailpoint.conf"

echo "═══ Firewall ═══════════════════════════════════════════"
check "firewalld активен" "systemctl is-active firewalld"
check "служебные порты не слушаются на хосте" \
  "! ss -ltn | grep -qE ':(3306|6379|11332|11334|9090|8000)[[:space:]]'"

echo "═══ TLS ═════════════════════════════════════════════════"
check "SSLv3 отклоняется"  "! openssl s_client -ssl3 -connect 127.0.0.1:993 </dev/null 2>&1 | grep -q 'BEGIN CERTIFICATE'"
check "TLSv1 отклоняется"  "! openssl s_client -tls1 -connect 127.0.0.1:993 </dev/null 2>&1 | grep -q 'BEGIN CERTIFICATE'"
check "TLSv1.1 отклоняется" "! openssl s_client -tls1_1 -connect 127.0.0.1:993 </dev/null 2>&1 | grep -q 'BEGIN CERTIFICATE'"
check "SMTP STARTTLS доступен" \
  "openssl s_client -starttls smtp -connect 127.0.0.1:25 -servername $MAIL_HOSTNAME </dev/null 2>&1 | grep -q 'BEGIN CERTIFICATE'"

echo "═══ Postfix ═════════════════════════════════════════════"
check "VRFY отключен" \
  "docker compose exec -T postfix postconf disable_vrfy_command | grep -q '= yes'"
check "mynetworks не открыт" \
  "! docker compose exec -T postfix postconf mynetworks | grep -q '0.0.0.0'"
check "submission требует TLS" \
  "docker compose exec -T postfix postconf -P submission/inet/smtpd_tls_security_level | grep -q '= encrypt'"
# relay/auth-проверки идут из контейнера (localhost входит в mynetworks —
# для него релей разрешён намеренно)
check "relay недоступен без авторизации (RCPT внешнему получателю отклонён)" \
  "docker compose exec -T admin sh -c 'SMTP_HOST=postfix python3 - relay' < tests/relay_check.py"
check "SMTP AUTH на порту 25 отключён" \
  "docker compose exec -T admin sh -c 'SMTP_HOST=postfix python3 - noauth' < tests/relay_check.py"

echo "═══ Контейнеры ══════════════════════════════════════════"
check "БД недоступна снаружи"  "! timeout 3 bash -c 'echo > /dev/tcp/127.0.0.1/3306'"
check "redis недоступен снаружи" "! timeout 3 bash -c 'echo > /dev/tcp/127.0.0.1/6379'"
check "rspamd controller закрыт снаружи" "! timeout 3 bash -c 'echo > /dev/tcp/127.0.0.1/11334'"

echo "═══ Секреты ═════════════════════════════════════════════"
check ".env имеет права 600" "[ \"\$(stat -c %a .env)\" = '600' ]"
check "пароли не в git" "! git ls-files 2>/dev/null | grep -qE '(^|/)\.env$|secrets/|\.key$'"

echo "═══════════════════════════════════════════════════════════"
echo "Итог: прошло $PASS, провалено $FAIL"
[[ $FAIL -eq 0 ]]
