#!/bin/sh
# MailPoint: конфиги плагинов пишутся ПОСЛЕ распаковки приложения
# (штатный tarball содержит свои config.inc.php у плагинов).
# Приложение Roundcube в этом образе лежит в /var/www/html,
# а /var/roundcube/config/*.php подключаются как пользовательские конфиги.
set -e

umask 027
envsubst '${DB_PASS_ROUNDCUBE}' \
  < /usr/local/mailpoint/password.inc.php.tpl \
  > /var/www/html/plugins/password/config.inc.php
# ВАЖНО: managesieve-шаблон — чистый PHP без плейсхолдеров. Голый envsubst
# без списка переменных съедает $config и ломает конфиг (PHP Fatal после
# логина -> белый экран), поэтому просто копируем.
cp /usr/local/mailpoint/managesieve.inc.php.tpl \
   /var/www/html/plugins/managesieve/config.inc.php

# плагины читает www-data — вычитываемые права обязательны
chmod 644 /var/www/html/plugins/password/config.inc.php \
          /var/www/html/plugins/managesieve/config.inc.php

# Breeze-скин + плагин tw_folders (копируются после распаковки приложения)
mkdir -p /var/www/html/skins /var/www/html/plugins
cp -r /usr/local/mailpoint/breeze/skins/breeze /var/www/html/skins/
cp -r /usr/local/mailpoint/breeze/plugins/tw_folders /var/www/html/plugins/
chown -R www-data:www-data /var/www/html/skins/breeze /var/www/html/plugins/tw_folders

# Журнал входов Roundcube для Fail2ban (общий том logs/)
mkdir -p /var/log/mail/roundcube
touch /var/log/mail/roundcube/userlogins.log
chown www-data:www-data /var/log/mail/roundcube /var/log/mail/roundcube/userlogins.log

echo "MailPoint: plugin configs written, Breeze skin installed"
