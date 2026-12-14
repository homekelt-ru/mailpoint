-- "Only new messages" option and first-run initialization marker.
ALTER TABLE mail_collector
  ADD COLUMN IF NOT EXISTS only_new TINYINT(1) NOT NULL DEFAULT 0 AFTER delete_after_fetch;
ALTER TABLE mail_collector
  ADD COLUMN IF NOT EXISTS initialized TINYINT(1) NOT NULL DEFAULT 0 AFTER only_new;

-- Existing collectors that have already run keep their current cursor behavior.
UPDATE mail_collector
  SET initialized = 1
  WHERE only_new = 0
    AND initialized = 0
    AND (uid_validity > 0 OR last_uid > 0 OR last_run_at IS NOT NULL OR last_status <> 'never');
