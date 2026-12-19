#!/bin/sh
set -eu
: "${MAIL_DOMAIN:?MAIL_DOMAIN обязателен}"
: "${SRS_SECRET:?SRS_SECRET обязателен}"
secret=/run/postsrsd.secret
umask 077
printf '%s' "$SRS_SECRET" > "$secret"
chmod 600 "$secret"
echo "[postsrsd] domain=${MAIL_DOMAIN}"
exec postsrsd -s "$secret" -d "$MAIL_DOMAIN" -l 0.0.0.0 -f 10001 -r 10002
