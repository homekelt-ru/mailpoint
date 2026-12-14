#!/bin/sh
# Source before starting the daemon so no certificate change is missed.
certwatch() {
  service=$1
  cert=/etc/ssl/mailpoint/mail.crt
  initial=$(sha256sum "$cert" 2>/dev/null || true)
  (
    last=$initial
    while sleep 30; do
      current=$(sha256sum "$cert" 2>/dev/null) || continue
      [ "$current" != "$last" ] || continue
      case "$service" in
        nginx) nginx -t && nginx -s reload ;;
        dovecot) doveadm reload ;;
        postfix) postfix reload ;;
      esac || { echo "[$service] TLS reload failed; retrying" >&2; continue; }
      # A successful signal is not proof the new certificate was loaded.
      sleep 2
      served=$({ case "$service" in
        nginx) curl -ksS --max-time 5 -o /dev/null -w '%{certs}' https://127.0.0.1/healthz ;;
        dovecot) timeout 5 openssl s_client -connect 127.0.0.1:993 </dev/null 2>/dev/null ;;
        postfix) timeout 5 openssl s_client -connect 127.0.0.1:465 </dev/null 2>/dev/null ;;
      esac; } | awk '/^-----BEGIN CERTIFICATE-----/{p=1} p{print} /^-----END CERTIFICATE-----/{p=0;exit}' || true)
      expected=$(sed -n '1,/^-----END CERTIFICATE-----/p' "$cert") || continue
      if [ -n "$expected" ] && [ "$served" = "$expected" ]; then
        last=$current
      else
        echo "[$service] TLS certificate mismatch; retrying" >&2
      fi
    done
  ) &
}
