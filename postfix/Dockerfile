# MailPoint — Postfix (SMTP/SMTPS/Submission)
FROM debian:bookworm-slim

# Стабильные UID/GID как в Dovecot (postfix uid=100, gid=102) для общих сокетов.
RUN groupadd -o -g 102 postfix \
 && useradd -o -u 100 -g 102 -d /var/spool/postfix -M -s /usr/sbin/nologin postfix \
 && echo "postfix postfix/main_mailer_type select Internet Site" | debconf-set-selections \
 && echo "postfix postfix/mailname string mailpoint.local" | debconf-set-selections \
 && apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      postfix postfix-mysql libsasl2-modules ca-certificates \
      python3 gettext-base tzdata curl \
 && rm -rf /var/lib/apt/lists/*

COPY config/main.cf /etc/postfix/main.cf
COPY config/master.cf /etc/postfix/master.cf
COPY config/sql-templates/ /etc/postfix/sql-templates/
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY opsd.py /usr/local/bin/opsd.py

RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/opsd.py \
 && mkdir -p /etc/postfix/sql /var/log/mail \
 && chmod 750 /etc/postfix/sql

EXPOSE 25 465 587 9090

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["postfix", "start-fg"]
