#!/usr/bin/env bash
# БД для Roundcube (схему создаёт сам образ roundcube при первом старте).
set -euo pipefail

echo "[db-init] создаю базу roundcube..."

mariadb -uroot -p"${MARIADB_ROOT_PASSWORD}" <<SQL
CREATE DATABASE IF NOT EXISTS roundcube
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'roundcube'@'%' IDENTIFIED BY '${ROUNDCUBE_DB_PASSWORD}';
GRANT ALL PRIVILEGES ON roundcube.* TO 'roundcube'@'%';
FLUSH PRIVILEGES;
SQL

echo "[db-init] roundcube готово."
