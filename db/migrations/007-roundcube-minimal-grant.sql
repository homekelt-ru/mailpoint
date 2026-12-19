-- Roundcube password plugin only needs to read email/is_active and update password.
-- Replace the broad table-level grant on existing installations with column-level grants.
SET @has_table_grant = (
  SELECT COUNT(*) FROM mysql.tables_priv
  WHERE User = 'mp_roundcube' AND Host = '%' AND Db = 'mailpoint' AND Table_name = 'mailbox'
    AND (FIND_IN_SET('Select', Table_priv) OR FIND_IN_SET('Update', Table_priv))
);
SET @revoke_sql = IF(
  @has_table_grant > 0,
  'REVOKE SELECT, UPDATE ON mailpoint.mailbox FROM ''mp_roundcube''@''%''',
  'DO 0'
);
PREPARE stmt FROM @revoke_sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;
GRANT SELECT (email, is_active), UPDATE (password) ON mailpoint.mailbox TO 'mp_roundcube'@'%';
