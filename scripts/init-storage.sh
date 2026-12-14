#!/bin/bash
set -euo pipefail
root=${MAILPOINT_DATA_DIR:-/opt/mailpoint-data}
if [[ ! -d "$root/mysql/mysql" ]] && docker volume inspect mailpoint_mariadb_data >/dev/null 2>&1; then
  echo "Обнаружена прежняя MariaDB. Сначала перенесите данные томов по инструкции README." >&2
  exit 1
fi
umask 077
mkdir -p "$root"/{mysql,certificates,acme,backups}
mkdir -p "$root/mail/.monitor" "$root/dkim"
chown 5000:5000 "$root/mail"
chown 11333:11333 "$root/dkim"
chmod 755 "$root/mail/.monitor" "$root/certificates"
