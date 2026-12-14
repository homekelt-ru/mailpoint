"""Reading the tails of the mail service log files."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from app.config import get_settings
from app.schemas import LogLine, LogsResponse

logger = logging.getLogger(__name__)

TAIL_BYTES = 256 * 1024
DEFAULT_LIMIT = 200

LOG_FILES: dict[str, str] = {
    "postfix": "mail.log",
    "dovecot": "dovecot.log",
    "rspamd": "rspamd.log",
}

# Syslog-style "Dec 11 12:34:56 host program[pid]:" and ISO timestamps.
SYSLOG_TS_RE = re.compile(r"^([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s+\S+\s+(.*)$")
ISO_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}\S*)\s+(.*)$")


def _split_line(line: str) -> LogLine:
    match = ISO_TS_RE.match(line) or SYSLOG_TS_RE.match(line)
    if match:
        return LogLine(ts=match.group(1), text=match.group(2))
    return LogLine(ts="", text=line)


def read_log(source: str, query: str = "", limit: int = DEFAULT_LIMIT) -> LogsResponse:
    """Read the tail of a log file, filter by substring and cap the line count.

    Only the last ``TAIL_BYTES`` of the file are read, so huge logs stay cheap.
    ``truncated`` is set when content was left out either by the byte window or
    by the requested line limit.
    """
    filename = LOG_FILES.get(source)
    if filename is None:
        raise ValueError(f"unknown log source: {source}")
    path = Path(get_settings().logs_dir) / filename
    truncated = False

    if not path.is_file():
        logger.info("Log file %s does not exist yet", path)
        return LogsResponse(lines=[], truncated=False)

    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if size > TAIL_BYTES:
                handle.seek(size - TAIL_BYTES)
                truncated = True
                handle.readline()  # drop the (probably partial) first line
            raw = handle.read()
    except OSError:
        logger.exception("Cannot read log file %s", path)
        return LogsResponse(lines=[], truncated=True)

    lines = raw.decode("utf-8", errors="replace").splitlines()
    needle = query.strip().lower()
    if needle:
        lines = [line for line in lines if needle in line.lower()]
    if len(lines) > limit:
        truncated = True
        lines = lines[-limit:]

    return LogsResponse(lines=[_split_line(line) for line in lines], truncated=truncated)
