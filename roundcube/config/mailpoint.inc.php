<?php
// MailPoint — дополнительные настройки Roundcube.
// Файл автоматически подключается entrypoint-образа (config/*.php).

// Внутренние TLS-соединения (dovecot/postfix по именам контейнеров,
// сертификат выпущен для MAIL_HOSTNAME — проверка отключена только внутри)
$config['imap_conn_options'] = ['ssl' => ['verify_peer' => false, 'verify_peer_name' => false]];
$config['smtp_conn_options'] = ['ssl' => ['verify_peer' => false, 'verify_peer_name' => false]];

// Отправка от имени залогиненного пользователя через submission Postfix
$config['smtp_user'] = '%u';
$config['smtp_pass'] = '%p';
$config['smtp_auth_type'] = 'LOGIN';
$config['smtp_helo_host'] = 'webmail';

// Интерфейс
$config['product_name'] = 'MailPoint Webmail';
$config['support_url'] = 'https://' . (getenv('MAIL_HOSTNAME') ?: 'localhost') . '/admin';
$config['language'] = 'ru_RU';
$config['date_format'] = 'Y-m-d';
$config['time_format'] = 'H:i';
$config['timezone'] = getenv('TZ') ?: 'UTC';

// Кэш писем и списков в БД Roundcube: повторное открытие не ходит в Dovecot.
$config['imap_cache'] = 'db';
$config['imap_cache_ttl'] = '1h';
$config['messages_cache'] = 'db';
$config['messages_cache_ttl'] = '10m';

// Breeze-скин (третья сторона, qdpops/roundcube-skin-breeze v1.4.1) + плагин tw_folders.
// mailpoint.inc.php подключается ПОСЛЕ config.docker.inc.php, поэтому skin и
// plugins здесь переопределяют/дополняют дефолты образа.
$config['skin'] = 'breeze';
$config['plugins'][] = 'tw_folders';
// Кнопка «Как спам» в скине Breeze использует плагин markasjunk.
// Перемещение в Junk/INBOX также запускает imapsieve-обучение Rspamd.
$config['markasjunk_spam_mbox'] = 'Junk';
$config['markasjunk_ham_mbox'] = 'INBOX';
// Скин сам группирует и форматирует даты писем.
$config['prettydate'] = false;
// Чтение письма в панели справа (по умолчанию; пользователь может сменить на
// 'bottom' или 'none' в настройках скина — выбор сохраняется).
$config['tw_preview'] = 'right';

// Безопасность
$config['ip_check'] = true;
// Roundcube стоит за nginx: доверяем X-Forwarded-For только от его IP,
// чтобы проверка IP и журнал входов видели реального клиента.
$nginxIp = gethostbyname('nginx');
if (filter_var($nginxIp, FILTER_VALIDATE_IP)) {
    $config['proxy_whitelist'] = [$nginxIp];
}
$config['useragent'] = 'MailPoint Webmail';
