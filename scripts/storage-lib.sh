# Shared by backup.sh and restore.sh. Run on the Docker host as root.
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/.."
DATA=${MAILPOINT_DATA_DIR:-/opt/mailpoint-data}
KEY=/etc/mailpoint/restic.key
REPO=$DATA/backups/restic
IMAGE=restic/restic:0.18.1@sha256:39d9072fb5651c80d75c7a811612eb60b4c06b32ffe87c2e9f3c7222e1797e76
[[ $EUID == 0 && $DATA == /* && -s .env && -d $DATA/mail && -d $DATA/mysql/mysql ]]
exec 9>"$DATA/.maintenance.lock"
flock -n 9 || { echo "Уже выполняется операция с хранилищем" >&2; exit 1; }

dc() { docker compose "$@"; }
mount_source() {
  docker inspect "$(dc ps -aq "$1")" --format "{{range .Mounts}}{{if eq .Destination \"$2\"}}{{.Source}}{{end}}{{end}}"
}
[[ $(mount_source mariadb /var/lib/mysql) == "$DATA/mysql" ]]
[[ $(mount_source dovecot /var/mail/vhosts) == "$DATA/mail" ]]
[[ $(mount_source rspamd /var/lib/rspamd/dkim) == "$DATA/dkim" ]]
[[ $(mount_source acme /certs) == "$DATA/certificates" ]]
[[ $(mount_source acme /acme.sh) == "$DATA/acme" ]]
EXCEPTIONS=$(mount_source admin /exceptions)
[[ -d $EXCEPTIONS && $EXCEPTIONS == /* ]]

restic_args=()
restic() {
  docker run --rm --network none --hostname mailpoint \
    -v "$KEY:/key:ro" -v "$REPO:/repo" "${restic_args[@]}" \
    "$IMAGE" --no-cache -r /repo --password-file /key "$@"
}

dump_db() {
  dc exec -T mariadb sh -ec \
    'export MYSQL_PWD="$MARIADB_ROOT_PASSWORD"
     exec mariadb-dump -uroot --add-drop-database --single-transaction --quick --hex-blob \
       --routines --events --databases mailpoint roundcube'
}

sql() {
  dc exec -T mariadb sh -ec 'export MYSQL_PWD="$MARIADB_ROOT_PASSWORD"; exec mariadb -uroot -N'
}
