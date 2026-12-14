FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    fail2ban nftables python3-systemd && rm -rf /var/lib/apt/lists/* \
    && rm -f /etc/fail2ban/jail.d/*.conf \
    && mkdir -p /run/fail2ban /exceptions && chown 11333:11333 /exceptions
COPY jail.local /etc/fail2ban/jail.local
COPY mp-nft.conf /etc/fail2ban/action.d/
COPY filter.d/ /etc/fail2ban/filter.d/
COPY start.py /start.py
ENTRYPOINT ["python3", "-u", "/start.py"]
