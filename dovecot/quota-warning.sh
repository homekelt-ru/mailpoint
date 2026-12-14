#!/bin/bash
# Уведомление о приближении к квоте (вызывает Dovecot service quota-warning).
# Аргументы: процент квоты, username
pct="${1:-0}"
user="${2:-unknown}"
echo "$(date '+%Y-%m-%d %H:%M:%S') quota-warning: mailbox ${user} reached ${pct}% of quota" \
  >> /var/log/mail/dovecot.log
exit 0
