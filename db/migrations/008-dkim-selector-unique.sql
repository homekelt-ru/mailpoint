-- Prevent concurrent rotation/generation from creating duplicate selectors.
SET @has_index = (
  SELECT COUNT(*) FROM information_schema.statistics
  WHERE table_schema = DATABASE()
    AND table_name = 'dkim_key'
    AND index_name = 'uq_dkim_domain_selector'
);
SET @sql = IF(
  @has_index = 0,
  'ALTER TABLE dkim_key ADD UNIQUE KEY uq_dkim_domain_selector (domain_id, selector)',
  'DO 0'
);
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;
