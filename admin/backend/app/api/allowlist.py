"""Global sender policies and independent Fail2ban IP exceptions."""
import fcntl
import ipaddress
import os
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import AuditContext, audit_context, require_session, require_superadmin
from app.config import get_settings
from app.db import get_db
from app.schemas import OkResponse, is_valid_domain
from app.security.sessions import SessionData
from app.services import audit
from app.services.fail2ban import Fail2banError, list_bans, unban

router = APIRouter(tags=["sender-lists"])
Policy = Literal["allowlist", "blocklist", "fail2ban"]
Kind = Literal["domain", "ip"]


class Entry(BaseModel):
    kind: Kind
    value: str


class Ban(BaseModel):
    ip: str
    jails: list[str]
    until: str | None = None


class UnbanRequest(BaseModel):
    ip: str


def normalize(kind: Kind, raw: str) -> str:
    value = raw.strip().lower()
    if kind == "ip":
        try:
            if "%" not in value:
                address = ipaddress.ip_address(value)
                return str(getattr(address, "ipv4_mapped", None) or address)
        except ValueError:
            pass
        raise HTTPException(422, "Укажите один IPv4 или IPv6 без маски.")
    value = value.removesuffix(".")
    if not value.isascii() or not is_valid_domain(value) or value.split(".")[-1].isdigit():
        raise HTTPException(422, "Укажите домен отправителя без @, протокола и пути.")
    return value


def directory(policy: Policy) -> Path:
    if policy == "fail2ban":
        return get_settings().fail2ban_dir
    return Path(get_settings().dkim_key_dir) / policy


def entries(path: Path) -> set[str]:
    try:
        return set(path.read_text(encoding="ascii").splitlines())
    except FileNotFoundError:
        return set()


def change(policy: Policy, entry: Entry, add: bool, db: Session, session: SessionData, ctx: AuditContext) -> OkResponse:
    if policy == "fail2ban" and entry.kind != "ip":
        raise HTTPException(422, "Fail2ban принимает только IP-адреса.")
    value = normalize(entry.kind, entry.value)
    root = directory(policy)
    other = directory("blocklist" if policy == "allowlist" else "allowlist")
    path = root / f"{entry.kind}.map"
    try:
        root.mkdir(exist_ok=True, parents=True)
        lock_path = root / ".lock" if policy == "fail2ban" else root.parent / ".sender-lists.lock"
        with lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            items = entries(path)
            if add and value in items:
                raise HTTPException(409, "Запись уже есть в этом списке.")
            if policy != "fail2ban" and add and value in entries(other / path.name):
                label = "чёрного" if policy == "allowlist" else "белого"
                raise HTTPException(409, f"Сначала удалите запись из {label} списка.")
            if not add and value not in items:
                raise HTTPException(404, "Запись уже удалена.")
            if add:
                items.add(value)
            else:
                items.remove(value)
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                candidate = Path(tmp) / path.name
                candidate.write_text("".join(f"{item}\n" for item in sorted(items)), encoding="ascii")
                candidate.chmod(0o640)
                audit.record(db, action=audit.ACTION_CREATE if add else audit.ACTION_DELETE,
                             entity=policy, admin_id=session.admin_id, ip=ctx.ip,
                             user_agent=ctx.user_agent, details={"kind": entry.kind, "value": value})
                db.flush()
                os.replace(candidate, path)
                db.commit()
    except OSError as exc:
        raise HTTPException(503, "Не удалось сохранить список.") from exc
    return OkResponse()


def register(policy: Policy) -> None:
    prefix = f"/{policy}"

    @router.get(prefix)
    def list_entries(session: SessionData = Depends(require_session())) -> list[Entry]:
        kinds = ("ip",) if policy == "fail2ban" else ("domain", "ip")
        return [Entry(kind=kind, value=value) for kind in kinds
                for value in sorted(entries(directory(policy) / f"{kind}.map"))]

    @router.post(prefix)
    def add_entry(entry: Entry, db: Session = Depends(get_db),
                  session: SessionData = Depends(require_superadmin()),
                  ctx: AuditContext = Depends(audit_context)) -> OkResponse:
        return change(policy, entry, True, db, session, ctx)

    @router.delete(prefix + "/{kind}/{value}")
    def remove_entry(kind: Kind, value: str, db: Session = Depends(get_db),
                     session: SessionData = Depends(require_superadmin()),
                     ctx: AuditContext = Depends(audit_context)) -> OkResponse:
        return change(policy, Entry(kind=kind, value=value), False, db, session, ctx)


register("allowlist")
register("blocklist")
register("fail2ban")


@router.get("/fail2ban/bans", response_model=list[Ban])
def fail2ban_bans(session: SessionData = Depends(require_session())) -> list[Ban]:
    """Active bans, visible to every authenticated role."""
    try:
        return [Ban(**item) for item in list_bans()]
    except Fail2banError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/fail2ban/unban", response_model=OkResponse)
def fail2ban_unban(
    payload: UnbanRequest,
    db: Session = Depends(get_db),
    session: SessionData = Depends(require_superadmin()),
    ctx: AuditContext = Depends(audit_context),
) -> OkResponse:
    """Lift a ban from every jail without adding a permanent exception."""
    ip = normalize("ip", payload.ip)
    try:
        released, failed = unban(ip)
    except Fail2banError as exc:
        raise HTTPException(503, str(exc)) from exc
    audit.record(
        db,
        action=audit.ACTION_DELETE,
        entity="fail2ban_ban",
        admin_id=session.admin_id,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
        details={"ip": ip, "released": released, "failed": failed},
    )
    db.commit()
    if failed:
        raise HTTPException(502, "Не удалось снять блокировку: " + ", ".join(failed))
    return OkResponse()
