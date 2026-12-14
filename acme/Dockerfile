# MailPoint — ACME / TLS
FROM alpine:3.20

RUN apk add --no-cache bash curl openssl socat tzdata \
 && curl -fsSL https://get.acme.sh | sh -s email=default@mailpoint.local \
 && ln -sf /root/.acme.sh/acme.sh /usr/local/bin/acme.sh

COPY acme-entrypoint.sh /usr/local/bin/acme-entrypoint.sh
COPY publish.py /usr/local/lib/mailpoint/publish.py
COPY monitor.py /usr/local/lib/mailpoint/monitor.py
RUN apk add --no-cache python3 util-linux && chmod +x /usr/local/bin/acme-entrypoint.sh

VOLUME ["/certs", "/var/www/acme"]

ENTRYPOINT ["/usr/local/bin/acme-entrypoint.sh"]
