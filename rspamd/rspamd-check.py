"""Negotiate milter v6 and close with SMFIC_QUIT rather than an unexpected EOF."""
import socket
import struct
import urllib.request
import json
from pathlib import Path

with socket.create_connection(("127.0.0.1", 11332), timeout=3) as sock:
    sock.sendall(struct.pack("!IcIII", 13, b"O", 6, 0x1FF, 0))
    stream = sock.makefile("rb")
    size, = struct.unpack("!I", stream.read(4))
    if not 13 <= size <= 65536 or stream.read(size)[:1] != b"O":
        raise SystemExit("Milter negotiation failed")
    sock.sendall(struct.pack("!Ic", 1, b"Q"))
with urllib.request.urlopen("http://127.0.0.1:11334/ping", timeout=3) as response:
    if response.read().strip() != b"pong":
        raise SystemExit("Controller unavailable")

path = Path("/var/lib/rspamd/spamhaus-drop.map")
try:
    with path.open() as handle:
        import os
        updated = os.fstat(handle.fileno()).st_mtime
        count = sum(1 for line in handle if line.strip() and not line.startswith("#"))
except FileNotFoundError:
    updated = count = 0
status = Path("/var/log/mail/drop-status.json")
tmp = status.with_suffix(".tmp")
tmp.write_text(json.dumps(dict(updated=updated, count=count)))
tmp.chmod(0o644)
tmp.replace(status)
# DROP is an external feed: its freshness is shown in the admin dashboard,
# but must not block rspamd/postfix/nginx startup or restore operations.
