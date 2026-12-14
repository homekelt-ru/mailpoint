#!/usr/bin/env python3
"""Проверка: SMTP-релей закрыт, AUTH на 25 отключён.

Использование: relay_check.py relay|noauth
Окружение: SMTP_HOST / SMTP_PORT (по умолчанию 127.0.0.1:25).
Код выхода 0 — свойство доказано, 1 — нарушено ИЛИ проверка неубедительна.
"""
from __future__ import annotations

import os
import smtplib
import sys

HOST = os.environ.get("SMTP_HOST", "127.0.0.1")
PORT = int(os.environ.get("SMTP_PORT", "25"))

# Контролируемые адреса с заведомо резолвящимися доменами и БЕЗ слова
# «relay» в локальной части: иначе любой отказ, отразивший адрес, будет
# похож на запрет релея. Отказ засчитывается только по конкретной
# диагностике Postfix (см. check_relay).
PROBE_SENDER = "mp-probe@gmail.com"
PROBE_RCPT = "mp-probe-target@gmail.com"
RELAY_DIAGNOSTICS = (b"relay access denied", b"relay rejected")


class CheckFailed(Exception):
    """Проверку не удалось выполнить — результат не доказан."""


def _ehlo(s: smtplib.SMTP) -> bytes:
    code, resp = s.ehlo("t.local")
    if code != 250:
        raise CheckFailed(f"EHLO не принято: {code} {resp!r}")
    return resp


def _auth_offered(resp: bytes) -> bool:
    """Есть ли в ответе EHLO объявление AUTH (строго по началу строки)."""
    return any(line.upper().startswith(b"AUTH") for line in resp.splitlines())


def _quit(s: smtplib.SMTP) -> None:
    try:
        s.quit()
    except (smtplib.SMTPException, OSError):
        pass


def check_relay() -> int:
    """Неавторизованный клиент не может отправить наружу.

    Убедительным считается ТОЛЬКО отказ именно правилами релея: успешные
    EHLO и MAIL FROM плюс 5xx на RCPT с «relay» в ответе. Любой другой исход
    (отказ раньше, исключение, временный 4xx) — провал проверки.
    """
    try:
        s = smtplib.SMTP(HOST, PORT, timeout=10)
        try:
            _ehlo(s)
            code, resp = s.mail(PROBE_SENDER)
            if code != 250:
                raise CheckFailed(f"MAIL FROM отклонён ({code} {resp!r}) — проверка неубедительна")
            code, resp = s.rcpt(PROBE_RCPT)
            if code < 500:
                print(f"RCPT принят или отложен ({code} {resp!r}) — релей не доказан закрытым", file=sys.stderr)
                return 1
            resp_l = resp.lower()
            if not any(diag in resp_l for diag in RELAY_DIAGNOSTICS):
                print(f"отказ не из-за правил релея ({code} {resp!r}) — проверка неубедительна", file=sys.stderr)
                return 1
            return 0
        finally:
            _quit(s)
    except (smtplib.SMTPException, OSError, CheckFailed) as exc:
        print(f"проверка не выполнена: {exc}", file=sys.stderr)
        return 1


def check_no_auth() -> int:
    """EHLO не предлагает AUTH на 25 ни до, ни после STARTTLS."""
    try:
        s = smtplib.SMTP(HOST, PORT, timeout=10)
        try:
            if _auth_offered(_ehlo(s)):
                print("AUTH предложен до STARTTLS", file=sys.stderr)
                return 1
            try:
                s.starttls()
            except (smtplib.SMTPException, OSError) as exc:
                print(f"STARTTLS не выполнен — после-TLS состояние не проверено: {exc}", file=sys.stderr)
                return 1
            if _auth_offered(_ehlo(s)):
                print("AUTH предложен после STARTTLS", file=sys.stderr)
                return 1
            return 0
        finally:
            _quit(s)
    except (smtplib.SMTPException, OSError, CheckFailed) as exc:
        print(f"проверка не выполнена: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "relay"
    sys.exit(check_relay() if mode == "relay" else check_no_auth())
