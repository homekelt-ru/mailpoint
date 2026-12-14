"""Poll the admin's atomic name list. Write only public status, never ACME output."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time


NAMES = Path(os.getenv("ACME_NAMES_FILE", "/acme-names/domains.txt"))
STATUS = Path("/certs/acme-status.json")


def revision():
    try:
        return str(NAMES.stat().st_mtime_ns)
    except FileNotFoundError:
        return "0"


def watch(script):
    seen = None
    deadline = 0
    while True:
        current = revision()
        if current != seen or time.monotonic() >= deadline:
            # Capture before starting: edits during an order trigger another check.
            seen = current
            result = subprocess.run([script, "check", current])
            delay = 43200 if result.returncode == 0 else 600
            deadline = time.monotonic() + delay
        time.sleep(5)


def report(version, phase, message, *pending):
    try:
        history = json.loads(STATUS.read_text())["history"]
    except (OSError, ValueError, KeyError):
        history = []
    now = datetime.now(timezone.utc).isoformat()
    if phase not in ("checking", "issuing"):
        event = dict(at=now, phase=phase, message=message)
        if history and history[0]["message"] == message and history[0]["phase"] == phase:
            history.pop(0)
        history.insert(0, event)
    state = dict(version=version, phase=phase, message=message, at=now,
                 pending=pending, history=history[:20])
    tmp = STATUS.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False))
    tmp.chmod(0o644)
    tmp.replace(STATUS)


if __name__ == "__main__":
    if sys.argv[1] == "watch":
        watch(sys.argv[2])
    elif sys.argv[1] == "revision":
        print(revision())
    else:
        report(*sys.argv[1:])
