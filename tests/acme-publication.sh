#!/bin/bash
# Run inside a disposable ACME image, with no volumes or network.
set -euo pipefail
export MAIL_HOSTNAME=mail.example.test
[[ ! -e /certs/mail.crt && ! -e /acme.sh/$MAIL_HOSTNAME ]]
source <(sed '/^# Serialize scheduled/,$d' /usr/local/bin/acme-entrypoint.sh)

[[ $(canon_ip ::ffff:c000:201) == 192.0.2.1 ]]
[[ $(canon_ip ::ffff:192.0.2.1) == 192.0.2.1 ]]
if canon_ip fe80::1%lo || canon_ip 300.1.1.1; then exit 1; fi
MAIL_IP=192.0.2.1
public_ips() { printf '%s\n' 192.0.2.1 2001:db8::1; }
if name_usable "$MAIL_HOSTNAME"; then exit 1; fi
[[ $dns_problem == *2001:db8::1* ]]
ACME_SERVER_IPS=2001:db8::1
name_usable "$MAIL_HOSTNAME"
public_ips() { echo 192.0.2.1; return 1; }
if name_usable "$MAIL_HOSTNAME"; then exit 1; fi

store=/acme.sh/$MAIL_HOSTNAME
mkdir -p "$store"
export SSL_CERT_FILE=/tmp/ca.crt
openssl req -x509 -nodes -newkey rsa:2048 -days 10 -subj /CN=test-ca \
  -keyout /tmp/ca.key -out "$SSL_CERT_FILE" 2>/dev/null
openssl req -nodes -newkey rsa:2048 -subj "/CN=$MAIL_HOSTNAME" \
  -keyout "$store/$MAIL_HOSTNAME.key" -out /tmp/request 2>/dev/null
openssl x509 -req -in /tmp/request -CA "$SSL_CERT_FILE" -CAkey /tmp/ca.key -days 8 \
  -extfile <(echo "subjectAltName=DNS:$MAIL_HOSTNAME") -out "$store/fullchain.cer" 2>/dev/null

# Simulate an existing installation with regular files.
cp "$store/$MAIL_HOSTNAME.key" /certs/mail.key
cp "$store/fullchain.cer" /certs/mail.crt
before=$(sha256sum /certs/mail.{crt,key})
if install_from_store "$MAIL_HOSTNAME" another.test; then exit 1; fi
[[ "$before" == "$(sha256sum /certs/mail.{crt,key})" && ! -f /certs/.acme_issued ]]

acme_client() { if [[ $1 == --issue ]]; then return 2; fi; }
issue_set "$MAIL_HOSTNAME"
[[ -f /certs/.acme_issued && -L /certs/mail.crt && -L /certs/mail.key ]]
current=$(readlink /certs/.current)
issue_set "$MAIL_HOSTNAME"
[[ $current == "$(readlink /certs/.current)" ]]

cp /tmp/ca.key "$store/$MAIL_HOSTNAME.key"
if install_from_store "$MAIL_HOSTNAME"; then exit 1; fi
[[ $current == "$(readlink /certs/.current)" && "$before" == "$(sha256sum /certs/mail.{crt,key})" ]]
selfsigned
[[ ! -f /certs/.acme_issued ]]
key_matches /certs
echo 'ACME publication: PASS'

# Fake DNS and order submission; exercise the real decision and status files.
version=42
ACME_EXTRA_DOMAINS=mail.second.test
ready=false
name_usable() { [[ $1 == "$MAIL_HOSTNAME" ]] || $ready; }
is_acme_cert() { return 0; }
issue_set() { echo "$*" >> /tmp/orders; return 1; }
phase() { python3 -c 'import json; print(json.load(open("/certs/acme-status.json"))["phase"])'; }
if reconcile; then exit 1; fi
[[ $(phase) == waiting && ! -e /tmp/orders ]]
ready=true
if reconcile; then exit 1; fi
[[ $(phase) == error && $(cat /tmp/orders) == "$MAIL_HOSTNAME mail.second.test" ]]
if reconcile; then exit 1; fi
[[ $(phase) == deferred && $(wc -l < /tmp/orders) -eq 1 ]]
ACME_EXTRA_DOMAINS=
reconcile
[[ $(phase) == current && $(wc -l < /tmp/orders) -eq 1 ]]
echo 'SAN reconciliation: PASS'
