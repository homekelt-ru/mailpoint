#!/bin/bash
set -euo pipefail
: "${MAIL_DOMAIN:?MAIL_DOMAIN обязателен}"
: "${SRS_SECRET:?SRS_SECRET обязателен}"
: "${DB_PASS_POSTFIX:?DB_PASS_POSTFIX обязателен}"
secret=/run/postsrsd.secret
umask 077
printf '%s' "$SRS_SECRET" > "$secret"
chmod 600 "$secret"

child=""
cleanup() {
  if [[ -n "${child:-}" ]] && kill -0 "$child" 2>/dev/null; then
    kill -TERM "$child" 2>/dev/null || true
    wait "$child" 2>/dev/null || true
  fi
  child=""
}
trap 'cleanup; exit 0' TERM INT

query_domains() {
  MYSQL_PWD="$DB_PASS_POSTFIX" mariadb --host=mariadb --user=mp_postfix \
    --batch --skip-column-names mailpoint \
    -e "SELECT name FROM domain WHERE is_active=1" 2>/dev/null | tr '\n' ' ' || true
}

start_postsrsd() {
  local domains="$1" d
  local args=(-s "$secret" -d "$MAIL_DOMAIN" -l 0.0.0.0 -f 10001 -r 10002)
  for d in $domains; do
    [[ "$d" =~ ^[A-Za-z0-9.-]+$ ]] || continue
    if [[ "$d" != "$MAIL_DOMAIN" ]]; then
      args+=("-X$d")
    fi
  done
  postsrsd "${args[@]}" &
  child=$!
  echo "[postsrsd] started, excluded local domains: ${domains:-$MAIL_DOMAIN}"
}

last_domains=""
while true; do
  domains="$(query_domains)"
  if [[ -n "$domains" && ( -z "$child" || "$domains" != "$last_domains" ) ]]; then
    cleanup
    start_postsrsd "$domains"
    last_domains="$domains"
  elif [[ -n "$domains" && ! -d "/proc/$child" ]]; then
    cleanup
    start_postsrsd "$domains"
    last_domains="$domains"
  fi
  sleep 15 &
  wait $! || true
done
