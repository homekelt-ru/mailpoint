#!/bin/bash
# Run as root on the server. No published ports, external mail or host firewall access.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
work=$(mktemp -d /opt/mp-drill.XXXXXXXX)
export MAILPOINT_DATA_DIR=$work/data
export COMPOSE_PROJECT_NAME=mp-drill-$(openssl rand -hex 6)
cleanup() {
  if [[ -s $work/compose.json ]]; then
    docker compose -f "$work/compose.json" down -v --timeout 15 >/dev/null
  fi
  rm -rf "$work"
}
trap cleanup EXIT
mkdir -p "$work"/{scripts,tests,data/backups}
cp .env "$work/"
cp scripts/{restore,storage-lib}.sh "$work/scripts/"
cp -a /opt/mailpoint-data/backups/restic "$work/data/backups/"
mkdir -p "$work/data/"{mail/.monitor,mysql,dkim,acme,certificates}
chown 11333:11333 "$work/data/dkim"
cp -a /opt/mailpoint-data/certificates/. "$work/data/certificates/"
touch "$work/data/mail/not-in-backup"
docker compose config --format json | python3 -c '
import json,sys,os
c=json.load(sys.stdin)
assert c["name"]==os.environ["COMPOSE_PROJECT_NAME"]
for v in c["volumes"].values():
    assert v["name"].startswith(c["name"]+"_")
for n in c["networks"].values():
    n["internal"]=True
del c["services"]["fail2ban"]
for name,s in c["services"].items():
    if s.pop("build",None):
        s["image"]="mailpoint-"+name
    s.pop("ports",None)
    if name=="acme":
        s["entrypoint"]=["sleep","infinity"]
    if name=="rspamd":
        s["healthcheck"]["test"]=["CMD","rspamadm","configtest"]
    for m in s.get("volumes",[]):
        if m["type"]=="bind" and not m.get("read_only"):
            assert m["source"].startswith(os.environ["MAILPOINT_DATA_DIR"]+"/")
json.dump(c,sys.stdout)' > "$work/compose.json"
cd "$work"
export COMPOSE_FILE=$work/compose.json
cat > tests/smoke.sh <<'EOF'
set -euo pipefail
test ! -e "$MAILPOINT_DATA_DIR/mail/not-in-backup"
docker compose exec -T admin python - <<'PY'
import socket, ssl
for service, port in [('nginx',443), ('dovecot',993), ('postfix',465)]:
    with socket.create_connection((service,port),timeout=4) as raw:
        with ssl._create_unverified_context().wrap_socket(raw) as conn:
            assert conn.getpeercert(binary_form=True)
print("Isolated services PASS")
PY
EOF
docker compose up -d --wait --wait-timeout 180 --no-build
bash scripts/restore.sh --apply "${1:?snapshot ID}"
echo "Restore drill PASS"
