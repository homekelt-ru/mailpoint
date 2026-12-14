# MailPoint — Rspamd (спам-фильтр, SPF/DKIM/DMARC, DKIM-подпись)
FROM rspamd/rspamd:3.11

# Базовый образ работает от uid 11333; entrypoint стартует от root,
# рендерит конфиги и сбрасывает привилегии через setpriv.
USER root
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends gettext-base python3 ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY entrypoint.sh /usr/local/bin/mp-entrypoint.sh
COPY rspamd-check.py drop.py /usr/local/bin/
COPY local.d/ /etc/rspamd/local.d.templates/
COPY override.d/ /etc/rspamd/override.d/
RUN chmod +x /usr/local/bin/mp-entrypoint.sh \
 && mkdir -p /var/lib/rspamd/dkim /var/log/mail /etc/rspamd/local.d

ENTRYPOINT ["/usr/local/bin/mp-entrypoint.sh"]
# CMD базового образа сбрасывается при задании ENTRYPOINT — фиксируем явно
CMD ["/usr/bin/rspamd", "-f"]
