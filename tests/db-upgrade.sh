#!/bin/bash
# Disposable Compose project; neither the production .env nor its volumes are used.
set -euo pipefail
cd "$(dirname "$0")/.."
project="mp-schema-$(openssl rand -hex 6)"
export MAILPOINT_DATA_DIR=$(mktemp -d)
mkdir "$MAILPOINT_DATA_DIR/mysql"
export DB_ROOT_PASSWORD=$(openssl rand -hex 24)
export MAIL_DOMAIN=example.test MAIL_HOSTNAME=mail.example.test TLS_MODE=selfsigned
export MAILPOINT_DB_PASSWORD=panel ROUNDCUBE_DB_PASSWORD=webmail
export DB_PASS_POSTFIX=postfix DB_PASS_DOVECOT=dovecot DB_PASS_ROUNDCUBE=passwordplugin
export REDIS_PASSWORD=test RSPAMD_PASSWORD=test DKIM_SELECTOR=test OPS_BRIDGE_TOKEN=test SRS_SECRET=test
export ADMIN_SESSION_SECRET=test COLLECTOR_SECRET=test ROUNDCUBE_DES_KEY=testdeskey ACME_EMAIL=admin@example.test
dc() { docker compose -f docker-compose.yml --env-file /dev/null -p "$project" "$@"; }
sql() { dc exec -T mariadb sh -c 'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb -uroot -N mailpoint'; }
trap 'dc down -v; rm -rf "$MAILPOINT_DATA_DIR"' EXIT
dc up -d --wait mariadb
[[ $(sql <<< 'SELECT name FROM domain') == example.test ]]
sql <<< 'ALTER TABLE domain DROP COLUMN client_host, DROP COLUMN mx_host'
dc run --rm --no-deps db-migrate
sql <<< "UPDATE domain SET client_host='web.example.test', mx_host='mx.example.test'"
dc run --rm --no-deps db-migrate
[[ $(sql <<< 'SELECT CONCAT(mx_host,"/",client_host) FROM domain') == mx.example.test/web.example.test ]]
echo "Clean DB and repeated migration: PASS"
