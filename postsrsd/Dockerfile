# MailPoint — postsrsd: SRS для пересылки алиасов на внешние адреса
FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends postsrsd openssl ca-certificates bash mariadb-client \
 && rm -rf /var/lib/apt/lists/*
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
