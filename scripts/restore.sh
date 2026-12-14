#!/usr/bin/env bash
# Validate in isolation first. Only an explicit snapshot ID can replace live data.
source "$(dirname "$0")/storage-lib.sh"
mode=${1:-}
id=${2:-}
[[ $mode == --check || $mode == --apply ]] && [[ $id =~ ^[0-9a-f]{8,64}$ || ( $mode == --check && $id == latest ) ]] ||
  { echo 'restore.sh --check latest | --apply SNAPSHOT_ID' >&2; exit 2; }
[[ -s $KEY && -s $REPO/config ]]
if [[ $id == latest ]]; then
  id=$(restic snapshots --json --tag mailpoint --latest 1 | python3 -c 'import json,sys; print(json.load(sys.stdin)[-1]["id"])')
fi
restic snapshots --json --tag mailpoint | python3 -c '
import json,sys
matches = [s for s in json.load(sys.stdin) if s["id"].startswith(sys.argv[1])]
if len(matches) != 1:
    sys.exit("Не найден однозначный завершённый снимок")
' "$id"
restic stats --json "$id" | python3 -c '
import json,os,sys
stats = json.load(sys.stdin)
disk = os.statvfs(sys.argv[1])
if (disk.f_bavail * disk.f_frsize < stats["total_size"] * 1.2 + 1024**3 or
        disk.f_files and disk.f_favail < stats["total_file_count"] * 1.2):
    sys.exit("Недостаточно места или inode для безопасной проверки")
' "$DATA"
stage=$(mktemp -d "$DATA/.restore.XXXXXXXX")
trial=
cleanup() {
  if [[ -n $trial ]]; then docker rm -fv "$trial" >/dev/null || true; fi
  rm -rf -- "$stage"
}
trap cleanup EXIT
restic_args=(-v "$stage:/stage")
restic restore "$id" --tag mailpoint --target /stage --verify
snap=$stage/snapshot
for dir in mail dkim acme certificates exceptions config; do
  [[ -d $snap/$dir && ! -L $snap/$dir ]]
done
[[ -s $snap/db.sql && -s $snap/config/.env && -s $snap/config/docker-compose.yml && -d $snap/mail/.monitor ]]
openssl x509 -in "$snap/certificates/mail.crt" -noout -pubkey > "$stage/public"
openssl pkey -in "$snap/certificates/mail.key" -pubout | cmp - "$stage/public"
messages() {
  find "$1" -path "$1/.purged" -prune -o -type f \( -path '*/cur/*' -o -path '*/new/*' \) -printf . | wc -c
}
expected=$(messages "$snap/mail")
query='SELECT (SELECT COUNT(*) FROM mailpoint.domain), (SELECT COUNT(*) FROM mailpoint.mailbox), (SELECT COUNT(*) FROM mailpoint.admin), (SELECT COUNT(*) FROM roundcube.users);'
trial=$(docker run -d --network none -e MARIADB_ALLOW_EMPTY_ROOT_PASSWORD=1 mariadb:11.4)
for i in {1..60}; do
  if docker exec "$trial" healthcheck.sh --connect --innodb_initialized >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec "$trial" healthcheck.sh --connect --innodb_initialized
docker exec -i "$trial" mariadb -uroot < "$snap/db.sql"
docker exec "$trial" mariadb-check -uroot --databases mailpoint roundcube --silent
counts=$(docker exec "$trial" mariadb -uroot -N -e "$query")
docker rm -fv "$trial" >/dev/null
trial=
echo "Проверено: $expected писем; домены, ящики, администраторы, пользователи Roundcube: $counts"
if [[ $mode == --check ]]; then exit 0; fi

# Preserve the previous state on the same filesystem for fast rollback.
previous=$(mktemp -d "$DATA/.before-restore.XXXXXXXX")
echo "Предыдущее состояние: $previous"
services=(nginx roundcube admin postfix dovecot rspamd acme)
dirs=(mail dkim certificates acme)
changed=0
rollback() {
  trap - ERR
  set +e
  echo "Ошибка восстановления; возвращаю предыдущее состояние" >&2
  if (( changed )); then
    for dir in "${dirs[@]}"; do
      if [[ -d $previous/$dir ]]; then
        if [[ -d $DATA/$dir ]]; then mv "$DATA/$dir" "$previous/failed-$dir" || exit 1; fi
        mv "$previous/$dir" "$DATA/$dir" || exit 1
      fi
    done
    rsync -a --delete "$previous/exceptions/" "$EXCEPTIONS/" || exit 1
    sql < "$previous/db.sql" || exit 1
  fi
  dc up -d --no-build --wait --wait-timeout 180 "${services[@]}"
  exit 1
}
trap rollback ERR
dc stop -t 90 "${services[@]}"
dump_db > "$previous/db.sql"
cp -a "$EXCEPTIONS" "$previous/exceptions"
changed=1
sql < "$snap/db.sql"
dc run --rm -T --no-deps db-migrate
sql <<< 'DELETE FROM roundcube.session;'
actual=$(sql <<< "$query")
[[ $actual == "$counts" ]]
for dir in "${dirs[@]}"; do
  mv -T "$DATA/$dir" "$previous/$dir"
  mv -T "$snap/$dir" "$DATA/$dir"
done
[[ $(messages "$DATA/mail") == "$expected" ]]
rsync -a --delete "$snap/exceptions/" "$EXCEPTIONS/"
dc exec -T redis sh -ec 'REDISCLI_AUTH=$REDIS_PASSWORD redis-cli -e -n 1 FLUSHDB'
# Quota rows are derived data. Drop the snapshot's counters so the
# post-recalc check proves Dovecot actually wrote fresh values.
sql <<< 'DELETE FROM mailpoint.quota;'
# Once SMTP can receive new messages, never silently revert to an older Maildir.
trap - ERR
dc up -d --no-build --wait --wait-timeout 180 "${services[@]}"
dc exec -T dovecot doveadm -o mail_plugins=quota quota recalc -A
# Match iterate_query: recalc covers active mailboxes in active domains only.
missing=$(sql <<< 'SELECT COUNT(*) FROM mailpoint.mailbox m JOIN mailpoint.domain d ON d.id = m.domain_id LEFT JOIN mailpoint.quota q ON q.username = m.email WHERE m.is_active = 1 AND d.is_active = 1 AND q.username IS NULL')
[[ $missing == 0 ]] || { echo "Пересчёт квот не создал строки для $missing активных ящиков" >&2; exit 1; }
dc exec -T dovecot doveadm mailbox status -A messages '*' >/dev/null
bash tests/smoke.sh
echo "Восстановление завершено. Конфигурация текущего сервера сохранена."
