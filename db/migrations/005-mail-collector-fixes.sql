-- Follow-up migration for installations where 004 already created tables.
ALTER TABLE mail_collector
  ADD COLUMN IF NOT EXISTS locked_until TIMESTAMP NULL DEFAULT NULL AFTER next_run_at;
ALTER TABLE mail_collector_seen
  MODIFY uidl VARCHAR(255) COLLATE utf8mb4_bin NOT NULL;
