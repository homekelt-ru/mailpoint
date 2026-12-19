#!/usr/bin/env python3
"""MailPoint ops bridge — управление очередью и почтовым хранилищем для админки.

Слушает только внутреннюю сеть Docker. Аутентификация — заголовок X-Auth-Token.

  GET    /healthz            -> {"status": "ok"}
  GET    /queue              -> {"items": [...], "total": N}
  POST   /queue/flush        -> {"ok": true}
  DELETE /queue/{id}         -> {"ok": true}
  POST   /mailbox/purge      -> {"ok": true, "moved": "..."}   {"email": "u@d.tld"}
  POST   /domain/purge       -> {"ok": true, "moved": "..."}   {"domain": "d.tld"}
"""
import hmac
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ.get("OPS_BRIDGE_TOKEN", "")
PORT = int(os.environ.get("OPS_BRIDGE_PORT", "9090"))
ALLOWED_CLIENT = os.environ.get("OPS_BRIDGE_ALLOW", "")
QID_RE = re.compile(r"^[A-Za-z0-9]{6,40}$")
LOCAL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}$")
DOMAIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")

MAIL_BASE = "/var/mail/vhosts"
MAIL_TRASH = os.path.join(MAIL_BASE, ".purged")


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=30)


def queue_items() -> dict:
    """Список очереди через postqueue -j (JSON-вывод Postfix >= 3.1)."""
    proc = run("postqueue", "-j")
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "postqueue failed")
    items = []
    for line in proc.stdout.splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        recipients = []
        error = ""
        for r in rec.get("recipients", []) or []:
            recipients.append(r.get("address", ""))
            if not error and r.get("delay_reason"):
                error = r["delay_reason"]
        arrival = rec.get("arrival_time")
        items.append({
            "id": rec.get("queue_id", ""),
            "sender": rec.get("sender", ""),
            "recipients": recipients,
            "size": rec.get("message_size", rec.get("size", 0)),
            "arrival": datetime.fromtimestamp(arrival, tz=timezone.utc).isoformat() if arrival else "",
            "status": rec.get("queue_name", ""),
            "error": error,
        })
    return {"items": items, "total": len(items)}


def _safe_path(*parts: str) -> str:
    """Путь строго внутри MAIL_BASE; имена валидируются до построения."""
    path = os.path.join(MAIL_BASE, *parts)
    real = os.path.realpath(path)
    if real != os.path.realpath(MAIL_BASE) and not real.startswith(os.path.realpath(MAIL_BASE) + os.sep):
        raise ValueError("path escapes mail base")
    return real


def purge_mailbox(email: str) -> dict:
    if email.count("@") != 1:
        raise ValueError("bad email")
    local, domain = email.split("@")
    if (
        not LOCAL_RE.fullmatch(local)
        or local.endswith(".") or ".." in local
        or not DOMAIN_RE.fullmatch(domain)
    ):
        raise ValueError("bad email")
    src = _safe_path(domain, local)
    if not os.path.isdir(src):
        raise FileNotFoundError(src)
    os.makedirs(MAIL_TRASH, mode=0o700, exist_ok=True)
    dest = os.path.join(MAIL_TRASH, f"{int(time.time())}-{domain}-{local}")
    os.rename(src, dest)
    return {"ok": True, "moved": dest}


def purge_domain(domain: str) -> dict:
    if not DOMAIN_RE.fullmatch(domain):
        raise ValueError("bad domain")
    src = _safe_path(domain)
    if not os.path.isdir(src):
        raise FileNotFoundError(src)
    os.makedirs(MAIL_TRASH, mode=0o700, exist_ok=True)
    dest = os.path.join(MAIL_TRASH, f"{int(time.time())}-{domain}")
    os.rename(src, dest)
    return {"ok": True, "moved": dest}


class Handler(BaseHTTPRequestHandler):
    server_version = "mailpoint-opsd/1.1"

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[opsd] %s\n" % (fmt % args))

    def _client_allowed(self) -> bool:
        if not ALLOWED_CLIENT:
            return True
        try:
            if ipaddress.ip_address(self.client_address[0]).is_loopback:
                return True
        except ValueError:
            return False
        try:
            addresses = {
                info[4][0]
                for info in socket.getaddrinfo(ALLOWED_CLIENT, None)
            }
        except OSError:
            return False
        return self.client_address[0] in addresses

    def _auth(self) -> bool:
        if not self._client_allowed():
            self._send(403, {"detail": "forbidden"})
            return False
        got = self.headers.get("X-Auth-Token", "")
        if TOKEN and hmac.compare_digest(got, TOKEN):
            return True
        self._send(401, {"detail": "unauthorized"})
        return False

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > 4096:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode())
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    def do_GET(self) -> None:
        if self.path == "/healthz":
            self._send(200, {"status": "ok"})
            return
        if not self._auth():
            return
        if self.path == "/queue":
            try:
                self._send(200, queue_items())
            except Exception as exc:  # noqa: BLE001
                self._send(502, {"detail": f"postqueue error: {exc}"})
        else:
            self._send(404, {"detail": "not found"})

    def do_POST(self) -> None:
        if not self._auth():
            return
        if self.path == "/queue/flush":
            proc = run("postqueue", "-f")
            if proc.returncode == 0:
                self._send(200, {"ok": True})
            else:
                self._send(502, {"detail": proc.stderr.strip() or "flush failed"})
            return

        body = self._json_body()
        try:
            if self.path == "/mailbox/purge":
                self._send(200, purge_mailbox(str(body.get("email", ""))))
            elif self.path == "/domain/purge":
                self._send(200, purge_domain(str(body.get("domain", ""))))
            else:
                self._send(404, {"detail": "not found"})
        except FileNotFoundError:
            self._send(404, {"detail": "nothing to purge"})
        except ValueError as exc:
            self._send(400, {"detail": f"bad request: {exc}"})
        except OSError as exc:
            self._send(502, {"detail": f"purge failed: {exc}"})

    def do_DELETE(self) -> None:
        if not self._auth():
            return
        m = re.fullmatch(r"/queue/([A-Za-z0-9]{6,40})", self.path)
        if not m or not QID_RE.fullmatch(m.group(1)):
            self._send(400, {"detail": "bad queue id"})
            return
        proc = run("postsuper", "-d", m.group(1))
        if proc.returncode == 0:
            self._send(200, {"ok": True})
        else:
            self._send(502, {"detail": proc.stderr.strip() or "delete failed"})


def main() -> None:
    if not TOKEN:
        print("[opsd] FATAL: OPS_BRIDGE_TOKEN не задан", file=sys.stderr)
        sys.exit(1)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"[opsd] listening on :{PORT}", file=sys.stderr)
    server.serve_forever()


if __name__ == "__main__":
    main()
