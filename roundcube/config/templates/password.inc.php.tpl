<?php
// MailPoint — смена пароля ящика напрямую в БД mailpoint.
// Хеш тем же алгоритмом, что и Dovecot: {BLF-CRYPT}$2y$...

$config['password_driver'] = 'sql';
$config['password_db_dsn'] = 'mysql://mp_roundcube:${DB_PASS_ROUNDCUBE}@mariadb:3306/mailpoint';
$config['password_query'] = 'UPDATE mailbox SET password = %P WHERE email = %u AND is_active = 1';

// hash-bcrypt: PHP password_hash() -> $2y$..., префикс — как ждёт Dovecot
$config['password_algorithm'] = 'hash-bcrypt';
$config['password_algorithm_prefix'] = '{BLF-CRYPT}';

$config['password_confirm_current'] = true;
$config['password_minimum_length'] = 10;
