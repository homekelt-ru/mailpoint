-- Dovecot clears quota rows before a recalculation (DELETE ...), so the dict
-- user needs DELETE as well as SELECT/INSERT/UPDATE. Idempotent GRANT.
GRANT SELECT, INSERT, UPDATE, DELETE ON mailpoint.quota TO 'mp_dovecot'@'%';
