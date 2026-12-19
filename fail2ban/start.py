"""Own one nftables table; read only canonical IP literals from the panel."""
import ipaddress
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

JAILS = {"sshd": "22", "smtp": "25,465,587", "imap": "993", "pop3": "995", "roundcube": "80,443"}
CONFIG = Path("/etc/fail2ban/jail.d/ignore.local")
CONTROL = Path(os.environ.get("FAIL2BAN_CONTROL", "/run/mp-f2b/control.sock"))
CLIENT_LOCK = threading.Lock()


def client(*args):
    with CLIENT_LOCK:
        return subprocess.check_output(["fail2ban-client", *args], text=True, timeout=5)


def policy():
    path = Path("/exceptions/ip.map")
    try:
        lines = path.read_text("ascii").splitlines()
    except FileNotFoundError:
        lines = []
    ips = []
    for line in lines:
        if "%" in line or str(ipaddress.ip_address(line)) != line:
            raise ValueError("Invalid Fail2ban exception")
        ips.append(line)
    return "[DEFAULT]\nignoreip = 127.0.0.0/8 ::1 " + " ".join(ips) + "\n", ips


def firewall():
    # Before Docker DNAT, only packets to local addresses and new connections.
    rules = ["add table inet mp_f2b", "delete table inet mp_f2b", "add table inet mp_f2b",
             "add chain inet mp_f2b guard { type filter hook prerouting priority -110; policy accept; }"]
    for jail, ports in JAILS.items():
        for version, proto in ((4, "ip"), (6, "ip6")):
            name = f"{jail}_inet{version}"
            rules.append(f"add set inet mp_f2b {name} {{ type ipv{version}_addr; flags timeout; }}")
            rules.append(f"add rule inet mp_f2b guard ct state new fib daddr type local "
                         f"tcp dport {{ {ports} }} {proto} saddr @{name} counter drop")
    subprocess.run(["nft", "-f", "-"], input="\n".join(rules) + "\n", text=True, check=True)


def jail_bans(jail):
    """Return ``(ip, expiry)`` pairs for one jail, newest Fail2ban format."""
    output = client("get", jail, "banip", "--with-time")
    bans = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        ip = line.split(None, 1)[0]
        ipaddress.ip_address(ip)
        until = line.split("=", 1)[1].strip() if "=" in line else None
        bans.append((ip, until))
    return bans


def list_bans():
    """Group bans by address; a failed jail must not look like an empty list."""
    grouped = {}
    failed = []
    for jail in JAILS:
        try:
            bans = jail_bans(jail)
        except (subprocess.SubprocessError, ValueError, OSError):
            failed.append(jail)
            continue
        for ip, until in bans:
            item = grouped.setdefault(ip, {"ip": ip, "jails": [], "until": None})
            item["jails"].append(jail)
            if until and (item["until"] is None or until > item["until"]):
                item["until"] = until
    if failed:
        raise RuntimeError("Не удалось получить блокировки: " + ", ".join(failed))
    return [grouped[ip] for ip in sorted(grouped)]


def unban_ip(raw):
    """Lift a ban and verify the result; report jails that still contain the IP."""
    ip = str(ipaddress.ip_address(raw))
    if "%" in raw:
        raise ValueError("Некорректный IP-адрес")
    released = []
    failed = []
    deadline = time.monotonic() + 20
    for jail in JAILS:
        if time.monotonic() > deadline:
            failed.append(jail)
            continue
        try:
            current = {entry_ip for entry_ip, _until in jail_bans(jail)}
            if ip not in current:
                continue
            client("set", jail, "unbanip", ip)
            if ip in {entry_ip for entry_ip, _until in jail_bans(jail)}:
                failed.append(jail)
            else:
                released.append(jail)
        except (subprocess.SubprocessError, ValueError, OSError):
            failed.append(jail)
    if not released and failed:
        raise RuntimeError("Не удалось снять блокировку: " + ", ".join(failed))
    return released, failed


def handle_request(request):
    if not isinstance(request, dict):
        raise ValueError("Некорректный запрос")
    command = request.get("cmd")
    if command == "list":
        return {"ok": True, "bans": list_bans()}
    if command == "unban":
        raw = request.get("ip")
        if not isinstance(raw, str):
            raise ValueError("Укажите IP-адрес")
        released, failed = unban_ip(raw)
        return {"ok": True, "unbanned": released, "failed": failed}
    raise ValueError("Неизвестная команда")


def serve_connection(conn):
    with conn:
        conn.settimeout(20)
        data = b""
        while len(data) < 65536:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
            if b"\n" in data:
                break
        try:
            request = json.loads(data.split(b"\n", 1)[0] or b"{}")
            response = handle_request(request)
        except Exception as exc:  # noqa: BLE001 - return protocol errors to the panel
            response = {"ok": False, "error": str(exc) or exc.__class__.__name__}
        try:
            conn.sendall(json.dumps(response, ensure_ascii=False).encode() + b"\n")
        except OSError:
            pass


def control_server():
    CONTROL.parent.mkdir(parents=True, exist_ok=True)
    try:
        CONTROL.unlink()
    except FileNotFoundError:
        pass
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(str(CONTROL))
        os.chmod(CONTROL, 0o660)
        try:
            os.chown(CONTROL, 11333, 11333)
        except OSError as exc:
            sock.close()
            try:
                CONTROL.unlink()
            except FileNotFoundError:
                pass
            raise RuntimeError("Cannot set control socket ownership") from exc
        sock.listen(8)
        sock.settimeout(1.0)
        while True:
            try:
                conn, _ = sock.accept()
            except socket.timeout:
                continue
            threading.Thread(target=serve_connection, args=(conn,), daemon=True).start()
    finally:
        sock.close()


def main():
    current, _ = policy()
    if len(sys.argv) > 1:
        subprocess.run(["nft", "list", "chain", "inet", "mp_f2b", "guard"], check=True,
                       stdout=subprocess.DEVNULL)
        for jail in JAILS:
            client("status", jail)
        return int(CONFIG.read_text() != current)
    CONFIG.write_text(current)
    client("-t")
    firewall()
    server = subprocess.Popen(["fail2ban-server", "-xf", "--logtarget=STDOUT", "start"])
    threading.Thread(target=control_server, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: server.terminate())
    try:
        while server.poll() is None:
            try:
                return server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
            desired, ips = policy()
            if desired != current:
                CONFIG.write_text(desired)
                client("reload")
                if ips:
                    client("unban", *ips)
                current = desired
                print("Applied Fail2ban exceptions:", len(ips))
        return server.returncode
    finally:
        if server.poll() is None:
            server.terminate()
            server.wait(timeout=8)
        try:
            CONTROL.unlink()
        except FileNotFoundError:
            pass
        subprocess.run(["nft", "delete", "table", "inet", "mp_f2b"])


if __name__ == "__main__":
    sys.exit(main())
