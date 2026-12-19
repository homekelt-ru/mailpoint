#!/usr/bin/env bash
# Инициализация БД mailpoint: домены, ящики, алиасы, квоты, DKIM, админы.
# Выполняется MariaDB-контейнером из /docker-entrypoint-initdb.d при первом старте.
set -euo pipefail
for var in MARIADB_ROOT_PASSWORD MAILPOINT_DB_PASSWORD ROUNDCUBE_DB_PASSWORD \
           DB_PASS_POSTFIX DB_PASS_DOVECOT DB_PASS_ROUNDCUBE MAIL_DOMAIN; do
  [[ -n "${!var:-}" ]] || { echo "[db-init] missing $var" >&2; exit 1; }
done

echo "[db-init] создаю базу mailpoint..."

mariadb -uroot -p"${MARIADB_ROOT_PASSWORD}" <<SQL
CREATE DATABASE IF NOT EXISTS mailpoint
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'mailpoint'@'%' IDENTIFIED BY '${MAILPOINT_DB_PASSWORD}';
GRANT SELECT, INSERT, UPDATE, DELETE ON mailpoint.* TO 'mailpoint'@'%';

-- Раздельные учётки сервисов (принцип наименьших привилегий):
-- postfix — только чтение почтовых данных
CREATE USER IF NOT EXISTS 'mp_postfix'@'%' IDENTIFIED BY '${DB_PASS_POSTFIX}';

-- dovecot — чтение авторизации + запись квот
CREATE USER IF NOT EXISTS 'mp_dovecot'@'%' IDENTIFIED BY '${DB_PASS_DOVECOT}';

-- roundcube — только смена пароля ящика (password-плагин)
CREATE USER IF NOT EXISTS 'mp_roundcube'@'%' IDENTIFIED BY '${DB_PASS_ROUNDCUBE}';

USE mailpoint;

-- ── Домены ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS domain (
  id            INT UNSIGNED    NOT NULL AUTO_INCREMENT,
  name          VARCHAR(255)    NOT NULL,
  mx_host       VARCHAR(253)    NULL,
  client_host   VARCHAR(253)    NULL,
  description   VARCHAR(255)    NOT NULL DEFAULT '',
  is_active     TINYINT(1)      NOT NULL DEFAULT 1,
  quota_bytes   BIGINT UNSIGNED NOT NULL DEFAULT 2147483648,
  max_mailboxes INT UNSIGNED    NOT NULL DEFAULT 0,
  max_aliases   INT UNSIGNED    NOT NULL DEFAULT 0,
  created_at    TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_domain_name (name)
) ENGINE=InnoDB;

-- ── Почтовые ящики ────────────────────────────────────────
CREATE TABLE IF NOT EXISTS mailbox (
  id          INT UNSIGNED    NOT NULL AUTO_INCREMENT,
  domain_id   INT UNSIGNED    NOT NULL,
  local_part  VARCHAR(128)    NOT NULL,
  email       VARCHAR(255)    NOT NULL,
  password    VARCHAR(255)    NOT NULL COMMENT '{BLF-CRYPT}\$2y\$...',
  quota_bytes BIGINT UNSIGNED NOT NULL DEFAULT 2147483648,
  is_active   TINYINT(1)      NOT NULL DEFAULT 1,
  send_only   TINYINT(1)      NOT NULL DEFAULT 0,
  created_at  TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  last_login_at TIMESTAMP     NULL DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_mailbox_email (email),
  KEY idx_mailbox_domain (domain_id),
  CONSTRAINT fk_mailbox_domain FOREIGN KEY (domain_id)
    REFERENCES domain (id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ── Алиасы (source -> destination, @domain = catch-all) ───
CREATE TABLE IF NOT EXISTS alias (
  id          INT UNSIGNED    NOT NULL AUTO_INCREMENT,
  domain_id   INT UNSIGNED    NOT NULL,
  source      VARCHAR(255)    NOT NULL,
  destination VARCHAR(255)    NOT NULL,
  is_active   TINYINT(1)      NOT NULL DEFAULT 1,
  created_at  TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_alias_pair (source, destination),
  KEY idx_alias_source (source),
  KEY idx_alias_domain (domain_id),
  CONSTRAINT fk_alias_domain FOREIGN KEY (domain_id)
    REFERENCES domain (id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ── Квоты (пишет Dovecot через dict quota) ────────────────
CREATE TABLE IF NOT EXISTS quota (
  username VARCHAR(255)    NOT NULL,
  bytes    BIGINT UNSIGNED NOT NULL DEFAULT 0,
  messages INT UNSIGNED    NOT NULL DEFAULT 0,
  PRIMARY KEY (username)
) ENGINE=InnoDB;

-- ── DKIM-ключи ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS dkim_key (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  domain_id   INT UNSIGNED NOT NULL,
  selector    VARCHAR(64)  NOT NULL DEFAULT 'mailpoint2026',
  algorithm   VARCHAR(8)   NOT NULL DEFAULT 'rsa',
  bits        SMALLINT UNSIGNED NOT NULL DEFAULT 2048,
  private_key TEXT         NOT NULL,
  public_key  TEXT         NOT NULL,
  is_active   TINYINT(1)   NOT NULL DEFAULT 1,
  created_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  rotated_at  TIMESTAMP    NULL DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_dkim_domain_selector (domain_id, selector),
  KEY idx_dkim_domain (domain_id),
  CONSTRAINT fk_dkim_domain FOREIGN KEY (domain_id)
    REFERENCES domain (id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ── Администраторы панели ─────────────────────────────────
CREATE TABLE IF NOT EXISTS admin (
  id            INT UNSIGNED NOT NULL AUTO_INCREMENT,
  email         VARCHAR(255) NOT NULL,
  password_hash VARCHAR(255) NOT NULL COMMENT 'argon2id',
  role          ENUM('superadmin','admin','viewer') NOT NULL DEFAULT 'admin',
  is_active     TINYINT(1)   NOT NULL DEFAULT 1,
  totp_secret   VARCHAR(64)  NULL DEFAULT NULL,
  totp_enabled  TINYINT(1)   NOT NULL DEFAULT 0,
  failed_logins INT UNSIGNED NOT NULL DEFAULT 0,
  locked_until  DATETIME     NULL DEFAULT NULL,
  created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_login_at TIMESTAMP    NULL DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_admin_email (email)
) ENGINE=InnoDB;

-- ── Аудит-журнал ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS audit_log (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  admin_id   INT UNSIGNED    NULL DEFAULT NULL,
  action     VARCHAR(64)     NOT NULL,
  entity     VARCHAR(64)     NOT NULL DEFAULT '',
  entity_id  INT UNSIGNED    NULL DEFAULT NULL,
  details    JSON            NULL DEFAULT NULL,
  ip         VARCHAR(45)     NOT NULL DEFAULT '',
  user_agent VARCHAR(255)    NOT NULL DEFAULT '',
  created_at TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_audit_admin (admin_id),
  KEY idx_audit_created (created_at),
  CONSTRAINT fk_audit_admin FOREIGN KEY (admin_id)
    REFERENCES admin (id) ON DELETE SET NULL
) ENGINE=InnoDB;

GRANT SELECT ON mailpoint.domain TO 'mp_postfix'@'%';
GRANT SELECT ON mailpoint.mailbox TO 'mp_postfix'@'%';
GRANT SELECT ON mailpoint.alias TO 'mp_postfix'@'%';
GRANT SELECT ON mailpoint.domain TO 'mp_dovecot'@'%';
GRANT SELECT ON mailpoint.mailbox TO 'mp_dovecot'@'%';
GRANT SELECT ON mailpoint.alias TO 'mp_dovecot'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE ON mailpoint.quota TO 'mp_dovecot'@'%';
GRANT SELECT (email, is_active), UPDATE (password) ON mailpoint.mailbox TO 'mp_roundcube'@'%';

-- ── Начальный домен ───────────────────────────────────────
INSERT INTO domain (name, description)
VALUES ('${MAIL_DOMAIN}', 'Основной домен')
ON DUPLICATE KEY UPDATE name = name;
SQL

echo "[db-init] готово."
