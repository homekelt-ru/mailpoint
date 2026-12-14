"""Refresh Spamhaus DROP via HTTPS. Keep the last complete map on failure."""
import ipaddress
from pathlib import Path
import time
import urllib.request

target = Path("/var/lib/rspamd/spamhaus-drop.map")


def refresh():
    lines = []
    for version, filename in ((4, "drop.txt"), (6, "dropv6.txt")):
        with urllib.request.urlopen("https://www.spamhaus.org/drop/" + filename, timeout=15) as response:
            data = response.read().decode("ascii")
        count = 0
        for line in data.splitlines():
            net, _, comment = line.partition(";")
            if not net.strip():
                lines.append("# " + comment)
                continue
            network = ipaddress.ip_network(net.strip())
            if network.version != version or network.prefixlen < (8 if version == 4 else 16):
                raise ValueError("Unexpected DROP network")
            lines.append(str(network))
            count += 1
        if not count:
            raise ValueError("Empty DROP list")
    tmp = target.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n")
    tmp.replace(target)
    print("[rspamd] Spamhaus DROP updated", flush=True)


while True:
    try:
        if not target.exists() or time.time() - target.stat().st_mtime >= 21600:
            refresh()
    except (OSError, ValueError) as error:
        print(f"[rspamd] DROP refresh failed: {error}", flush=True)
    time.sleep(3600)
