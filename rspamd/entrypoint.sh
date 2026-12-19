#!/bin/sh
# MailPoint — entrypoint Rspamd: рендер local.d из env, затем штатный старт.
set -eu

: "${RSPAMD_PASSWORD:?RSPAMD_PASSWORD обязателен}"
: "${REDIS_PASSWORD:?REDIS_PASSWORD обязателен}"

for tpl in /etc/rspamd/local.d.templates/*.inc /etc/rspamd/local.d.templates/*.conf; do
  [ -f "$tpl" ] || continue
  name=$(basename "$tpl")
  umask 027
  # подставляем ТОЛЬКО наши переменные (в шаблонах есть $domain/$selector)
  envsubst '${RSPAMD_PASSWORD} ${REDIS_PASSWORD} ${MAIL_DOMAIN} ${DKIM_SELECTOR}' \
    < "$tpl" > "/etc/rspamd/local.d/${name}"
done

# Public ZEN/DBL reject shared DNS resolvers (127.255.255.254).
case "${SPAMHAUS_DQS_KEY:-}" in
  '')
    : > /etc/rspamd/local.d/rbl.conf
    if getent ahostsv4 2.0.0.127.zen.spamhaus.org | grep -q '^127\.255\.255\.'; then
      echo "[rspamd] Spamhaus DNS blocked by resolver; using HTTPS DROP lists"
      cat > /etc/rspamd/local.d/rbl.conf <<'EOF'
rbls {
  spamhaus { enabled = false; }
  DBL { enabled = false; }
  SPAMHAUS_ZEN_URIBL { enabled = false; }
}
EOF
    fi
  ;;
  *[!a-zA-Z0-9]*) echo "Invalid Spamhaus DQS key" >&2; exit 1 ;;
  *) cat > /etc/rspamd/local.d/rbl.conf <<EOF
rbls {
  spamhaus { rbl = "${SPAMHAUS_DQS_KEY}.zen.dq.spamhaus.net"; }
  DBL { rbl = "${SPAMHAUS_DQS_KEY}.dbl.dq.spamhaus.net"; }
  SPAMHAUS_ZEN_URIBL { rbl = "${SPAMHAUS_DQS_KEY}.zen.dq.spamhaus.net"; }
}
EOF
  ;;
esac

# Keep IP reputation in the scoring engine, alongside the sender exceptions.
cat >> /etc/rspamd/local.d/rbl.conf <<'EOF'
rbls {
  mp_spamcop {
    symbol = "MP_SPAMCOP";
    rbl = "bl.spamcop.net";
    checks = ["from"];
    returncodes { MP_SPAMCOP_LISTED = "127.0.0.2"; }
  }
}
EOF

# ClamAV необязателен (профиль av). Подключаем его к rspamd только когда
# контейнер clamav реально присутствует в сети, иначе не создаём лишних ошибок.
if getent hosts clamav >/dev/null 2>&1; then
  cat > /etc/rspamd/local.d/antivirus.conf <<'EOF'
antivirus {
  clamav {
    type = "clamav";
    servers = "clamav:3310";
    symbol = "CLAM_VIRUS";
    scan_mime_parts = true;
    scan_text_mime = false;
    scan_image_mime = false;
    timeout = 5s;
  }
}
EOF
else
  rm -f /etc/rspamd/local.d/antivirus.conf
fi

# конфиги читает демон от _rspamd (11333)
chown root:11333 /etc/rspamd/local.d/*.inc /etc/rspamd/local.d/*.conf
chmod 640 /etc/rspamd/local.d/*.inc /etc/rspamd/local.d/*.conf

# каталоги состояния и логов
mkdir -p /var/log/mail
for list in allowlist blocklist; do
  mkdir -p "/var/lib/rspamd/dkim/$list"
  for map in domain ip; do
    touch "/var/lib/rspamd/dkim/$list/$map.map"
  done
done
if [ ! -e /var/lib/rspamd/spamhaus-drop.map ]; then
  touch -t 200001010000 /var/lib/rspamd/spamhaus-drop.map
fi
touch /var/log/mail/rspamd.log
chown 11333:11333 /var/log/mail/rspamd.log
chmod 640 /var/log/mail/rspamd.log
chown _rspamd:_rspamd /var/log/mail 2>/dev/null || true
chown -R _rspamd:_rspamd /var/lib/rspamd 2>/dev/null || true

echo "[rspamd] milter=:11332 controller=:11334 (uid 11333)"
setpriv --reuid=11333 --regid=11333 --clear-groups python3 /usr/local/bin/drop.py &
# rspamd сам пишет в /var/log/mail/rspamd.log (см. override.d/logging.conf).
# exec сохраняет rspamd как PID 1, чтобы он получал SIGTERM при остановке.
exec setpriv --reuid=11333 --regid=11333 --clear-groups "$@"
