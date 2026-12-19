#!/usr/bin/env bash
source "$(dirname "$0")/storage-lib.sh"
if [[ ${1:-} == init ]]; then
  mkdir -p "$REPO" /etc/mailpoint
  if [[ ! -e $KEY && ! -e $REPO/config ]]; then
    openssl rand -hex 48 > "$KEY"
  fi
  [[ -s $KEY ]] || { echo "Восстановите $KEY" >&2; exit 1; }
  if [[ ! -e $REPO/config ]]; then restic init; fi
  restic snapshots
  exit
fi
[[ -s $KEY && -s $REPO/config ]] || { echo 'Сначала выполните bash scripts/backup.sh init'; exit 1; }
case ${1:-backup} in
  list) restic snapshots; exit ;;
  check) restic check --read-data; exit ;;
  backup) ;;
  *) exit 2 ;;
esac
work=$(mktemp -d "$DATA/.backup.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/config"
dump_db > "$work/db.sql"
test -s "$work/db.sql"
tar --exclude=node_modules --exclude=.venv --exclude=__pycache__ --exclude=dist \
  --exclude=.pytest_cache --exclude=.git -cf - .env docker-compose.yml Makefile README.md \
  acme admin db docs dovecot fail2ban logrotate nginx postfix postsrsd roundcube rspamd scripts tests |
  tar xf - -C "$work/config"
restic_args=(-v "$work:/snapshot:ro" -v "$EXCEPTIONS:/snapshot/exceptions:ro")
for dir in mail dkim certificates acme; do
  mkdir "$work/$dir"
  restic_args+=(-v "$DATA/$dir:/snapshot/$dir:ro")
done
mkdir "$work/exceptions"
# Restic may publish a partial snapshot before returning status 3. Only
# promote a successful run, so scheduled restore checks use complete copies.
restic backup --tag pending /snapshot --json > "$work.result" || {
  rm -f "$work.result"
  restic_args=()
  restic forget --tag pending --prune >/dev/null 2>&1 || true
  exit 1
}
snapshot=$(python3 -c 'import json,sys; print(json.loads(sys.stdin.readlines()[-1])["snapshot_id"])' < "$work.result")
rm -f "$work.result"
restic_args=()
if ! restic tag --set mailpoint "$snapshot"; then
  restic forget "$snapshot" --prune >/dev/null 2>&1 || true
  exit 1
fi
restic check

# Copy encrypted snapshots to a separately initialized SFTP repository, if configured.
if [[ -s /etc/mailpoint/sftp-repository ]]; then
  remote=$(cat /etc/mailpoint/sftp-repository)
  [[ $remote == sftp:* && -d /etc/mailpoint/ssh ]]
  docker run --rm -v "$KEY:/key:ro" -v "$REPO:/repo" -v /etc/mailpoint/ssh:/root/.ssh:ro \
    "$IMAGE" --no-cache --password-file /key -r "$remote" copy --from-repo /repo --from-password-file /key
fi
restic forget --tag mailpoint --keep-daily 7 --keep-weekly 4 --keep-monthly 3 --prune
python3 scripts/purge-expired.py "$DATA/mail/.purged"
