# MailPoint — ACME / TLS
FROM alpine:3.20

ARG ACME_SH_VERSION=3.1.8
ARG ACME_SH_SHA256=b605e8d65db2002d4c54d1f065d67c3317b7758cf1fe2ebb61bbefc5635d2c7b

RUN apk add --no-cache bash curl openssl socat tzdata \
 && curl -fsSL "https://raw.githubusercontent.com/acmesh-official/acme.sh/${ACME_SH_VERSION}/acme.sh" -o /tmp/acme.sh \
 && echo "${ACME_SH_SHA256}  /tmp/acme.sh" | sha256sum -c - \
 && mkdir -p /root/.acme.sh \
 && mv /tmp/acme.sh /root/.acme.sh/acme.sh \
 && chmod +x /root/.acme.sh/acme.sh \
 && ln -sf /root/.acme.sh/acme.sh /usr/local/bin/acme.sh

COPY acme-entrypoint.sh /usr/local/bin/acme-entrypoint.sh
COPY publish.py /usr/local/lib/mailpoint/publish.py
COPY monitor.py /usr/local/lib/mailpoint/monitor.py
RUN apk add --no-cache python3 util-linux && chmod +x /usr/local/bin/acme-entrypoint.sh

VOLUME ["/certs", "/var/www/acme"]

ENTRYPOINT ["/usr/local/bin/acme-entrypoint.sh"]
