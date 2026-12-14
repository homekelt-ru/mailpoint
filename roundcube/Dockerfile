# MailPoint — Roundcube (веб-почта)
FROM roundcube/roundcubemail:1.6.x-apache

USER root

# doveadm нужен password-плагину (хеширование {BLF-CRYPT} как в Dovecot)
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      dovecot-core gettext-base \
 && rm -rf /var/lib/apt/lists/*

COPY config/mailpoint.inc.php /var/roundcube/config/mailpoint.inc.php
COPY config/php-mailpoint.ini /usr/local/etc/php/conf.d/mailpoint.ini
COPY config/templates/ /usr/local/mailpoint/
COPY entrypoint-tasks/post-setup/ /entrypoint-tasks/post-setup/
# Breeze skin + companion plugin (v1.4.1, qdpops/roundcube-skin-breeze @2c5e2e1):
# копируются в post-setup ПОСЛЕ распаковки приложения в /var/www/html.
COPY skins/breeze /usr/local/mailpoint/breeze/skins/breeze
COPY plugins/tw_folders /usr/local/mailpoint/breeze/plugins/tw_folders
RUN chmod +x /entrypoint-tasks/post-setup/*
