# MailPoint — Dovecot (IMAP/POP3/LMTP/SASL/sieve/квоты)
FROM debian:bookworm-slim

# Пользователи создаются ДО apt (пакеты занимают UID/GID из диапазона 100+);
# -o разрешает неуникальные ID — важно, чтобы postfix в своём контейнере
# имел те же числовые uid=100/gid=102 для общих unix-сокетов.
RUN groupadd -o -g 102 postfix \
 && useradd -o -u 100 -g 102 -d /var/spool/postfix -M -s /usr/sbin/nologin postfix \
 && groupadd -o -g 5000 vmail \
 && groupadd -o -g 11333 mpanel \
 && useradd -o -u 5000 -g 5000 -d /var/mail/vhosts -M -s /usr/sbin/nologin vmail

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      dovecot-core dovecot-imapd dovecot-pop3d dovecot-lmtpd \
      dovecot-mysql dovecot-sieve dovecot-managesieved \
      ca-certificates gettext-base tzdata curl \
 && rm -rf /var/lib/apt/lists/*

COPY config/dovecot.conf /etc/dovecot/dovecot.conf
COPY config/sieve/ /etc/dovecot/sieve/
COPY learn.sh /usr/local/lib/mailpoint/learn
COPY config/sql-templates/ /etc/dovecot/sql-templates/
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY quota-warning.sh /usr/local/bin/quota-warning.sh

RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/quota-warning.sh \
 && chmod 755 /usr/local/lib/mailpoint/learn \
 && mkdir -p /etc/dovecot/sql-templates /var/mail/vhosts /var/log/mail /lmtp \
 && chown -R vmail:vmail /var/mail/vhosts \
 && chown vmail:mpanel /lmtp && chmod 0770 /lmtp

EXPOSE 143 993 995 4190

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["dovecot", "-F"]
