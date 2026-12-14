-- External mailbox collection (IMAP/POP3), including Yandex Mail app passwords.
CREATE TABLE IF NOT EXISTS mail_collector (
  id                INT UNSIGNED    NOT NULL AUTO_INCREMENT,
  mailbox_id        INT UNSIGNED    NOT NULL,
  label             VARCHAR(255)    NOT NULL DEFAULT '',
  protocol          VARCHAR(8)      NOT NULL DEFAULT 'imap',
  host              VARCHAR(253)    NOT NULL,
  port              SMALLINT UNSIGNED NOT NULL DEFAULT 993,
  username          VARCHAR(255)    NOT NULL,
  password_enc      TEXT            NOT NULL,
  folder            VARCHAR(255)    NOT NULL DEFAULT 'INBOX',
  delete_after_fetch TINYINT(1)     NOT NULL DEFAULT 0,
  only_new          TINYINT(1)      NOT NULL DEFAULT 0,
  initialized       TINYINT(1)      NOT NULL DEFAULT 0,
  is_active         TINYINT(1)      NOT NULL DEFAULT 1,
  interval_minutes  SMALLINT UNSIGNED NOT NULL DEFAULT 15,
  last_uid          BIGINT UNSIGNED NOT NULL DEFAULT 0,
  uid_validity      BIGINT UNSIGNED NOT NULL DEFAULT 0,
  next_run_at       TIMESTAMP       NULL DEFAULT NULL,
  locked_until      TIMESTAMP       NULL DEFAULT NULL,
  last_run_at       TIMESTAMP       NULL DEFAULT NULL,
  last_status       VARCHAR(16)     NOT NULL DEFAULT 'never',
  last_error        VARCHAR(500)    NOT NULL DEFAULT '',
  last_messages     INT UNSIGNED    NOT NULL DEFAULT 0,
  created_at        TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_collector_account (mailbox_id, protocol, host(180), username(120), folder(120)),
  KEY idx_collector_due (is_active, next_run_at),
  CONSTRAINT fk_collector_mailbox FOREIGN KEY (mailbox_id)
    REFERENCES mailbox (id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- POP3 has no persistent UID cursor, so remember UIDLs to avoid duplicates.
CREATE TABLE IF NOT EXISTS mail_collector_seen (
  collector_id INT UNSIGNED NOT NULL,
  uidl         VARCHAR(255) COLLATE utf8mb4_bin NOT NULL,
  created_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (collector_id, uidl),
  CONSTRAINT fk_collector_seen FOREIGN KEY (collector_id)
    REFERENCES mail_collector (id) ON DELETE CASCADE
) ENGINE=InnoDB;
