"""Ask the Fail2ban helper for current bans or lift a ban."""
from __future__ import annotations

import json
import socket
from typing import Any

from app.config import get_settings


class Fail2banError(RuntimeError):
    """The helper is unavailable or rejected the command."""


def _request(payload: dict[str, Any]) -> dict[str, Any]:
    path = get_settings().fail2ban_control
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(30)
            sock.connect(str(path))
            sock.sendall(json.dumps(payload).encode() + b"\n")
            data = b""
            while b"\n" not in data:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data += chunk
    except OSError as exc:
        raise Fail2banError("Fail2ban недоступен") from exc

    raw = data.split(b"\n", 1)[0]
    try:
        response = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise Fail2banError("Некорректный ответ Fail2ban") from exc
    if not isinstance(response, dict):
        raise Fail2banError("Некорректный ответ Fail2ban")
    if not response.get("ok"):
        detail = response.get("error")
        raise Fail2banError(detail if isinstance(detail, str) and detail else "Fail2ban отклонил команду")
    return response


def list_bans() -> list[dict[str, Any]]:
    """Return active bans grouped by address."""
    response = _request({"cmd": "list"})
    bans = response.get("bans")
    if not isinstance(bans, list):
        raise Fail2banError("Некорректный ответ Fail2ban")
    return bans


def unban(ip: str) -> tuple[list[str], list[str]]:
    """Remove ``ip`` and return ``(released, failed)`` jail names."""
    response = _request({"cmd": "unban", "ip": ip})
    released = response.get("unbanned")
    failed = response.get("failed")
    return (
        [str(jail) for jail in released] if isinstance(released, list) else [],
        [str(jail) for jail in failed] if isinstance(failed, list) else [],
    )
