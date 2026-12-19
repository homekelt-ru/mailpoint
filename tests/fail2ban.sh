#!/bin/bash
# Run inside a disposable container with --network none --cap-add NET_ADMIN.
set -euo pipefail
[[ ! -e /sys/class/net/eth0 && ! -e /var/log/mail/mail.log ]]
mkdir -p /var/log/mail
mkdir -p /var/log/mail/roundcube
touch /var/log/mail/{mail,dovecot}.log /var/log/mail/roundcube/userlogins.log
python3 -u /start.py &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
until_ok() {
  for i in {1..20}; do
    if "$@"; then return 0; fi
    kill -0 "$pid"
    sleep 1
  done
  return 1
}
ready() { python3 /start.py check 2>/dev/null; }
until_ok ready
control_ready() {
  python3 -c 'import socket; s=socket.socket(socket.AF_UNIX); s.connect("/run/mp-f2b/control.sock"); s.close()' 2>/dev/null
}
until_ok control_ready
fail2ban-client set sshd banip 192.0.2.20 >/dev/null
python3 - <<'PY'
import json
import socket

def ask(payload):
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(8)
    sock.connect("/run/mp-f2b/control.sock")
    sock.sendall(json.dumps(payload).encode() + b"\n")
    data = b""
    while b"\n" not in data:
        chunk = sock.recv(65536)
        if not chunk:
            break
        data += chunk
    sock.close()
    return json.loads(data.split(b"\n", 1)[0])

bans = ask({"cmd": "list"})
assert bans["ok"], bans
assert any(item["ip"] == "192.0.2.20" and "sshd" in item["jails"] for item in bans["bans"]), bans
released = ask({"cmd": "unban", "ip": "192.0.2.20"})
assert released["ok"] and "sshd" in released["unbanned"], released
PY
unbanned() { ! fail2ban-client get sshd banip | grep -qF 192.0.2.20; }
until_ok unbanned
for i in {1..5}; do
  echo "$(date '+%b %e %T') mail postfix/submission/smtpd[1]: warning: unknown[192.0.2.10]: SASL LOGIN authentication failed: (reason unavailable)" >> /var/log/mail/mail.log
  for proto in imap pop3; do
    echo "$(date '+%F %T') $proto-login: Info: Disconnected: Connection closed (auth failed, 1 attempts in 2 secs): user=<test>, method=PLAIN, rip=2001:db8::1, lip=::2, TLS, session=<a>" >> /var/log/mail/dovecot.log
  done
  echo "[19-Dec-2026 15:00:0$i +0000] Failed login for test from 192.0.2.30 in session a" >> /var/log/mail/roundcube/userlogins.log
  echo "[19-Dec-2026 15:00:0$i +0000] Failed login for test from 2001:db8::30 in session b" >> /var/log/mail/roundcube/userlogins.log
done
fail2ban-client set sshd banip 192.0.2.10
banned() {
  nft list set inet mp_f2b "$1" | grep -qF "$2"
}
for jail in smtp sshd; do until_ok banned "${jail}_inet4" 192.0.2.10; done
for jail in imap pop3; do until_ok banned "${jail}_inet6" 2001:db8::1; done
until_ok banned roundcube_inet4 192.0.2.30
until_ok banned roundcube_inet6 2001:db8::30
printf '192.0.2.10\n2001:db8::1\n' > /exceptions/ip.map
released() {
  local rules
  rules=$(nft list table inet mp_f2b) || return 1
  [[ $rules != *192.0.2.10* && $rules != *2001:db8::1* ]]
}
until_ok released
for jail in smtp sshd imap pop3 roundcube; do
  fail2ban-client get "$jail" ignoreip | grep -qF 192.0.2.10
done
: > /exceptions/ip.map
removed() { ! fail2ban-client get smtp ignoreip | grep -qF 192.0.2.10; }
until_ok removed
ready
echo "Fail2ban integration PASS"
