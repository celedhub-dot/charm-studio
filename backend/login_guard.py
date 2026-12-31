"""What every login action needs: the limit on wrong tries, the login history, checking a name, email or password, and logging out."""
import os
import re
import time
from typing import Dict, List

from fastapi import HTTPException, Request

import employees
from security import password_problem
from core import ACCOUNT, DEVELOPER, db, log, save_two_step, update_account, update_developer
from logins import current_user


_LOGIN_WINDOW_S = 15 * 60
_LOGIN_MAX_FAILS = 10
_LOGIN_MAX_ALL = 50

_login_failures: Dict[str, List[float]] = {}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def client_ip(request: Request) -> str:
    """The caller's address. x-forwarded-for can start with anything the caller typed, so the address that the host's own
    edge sets is used (Render: Cloudflare's, Railway: x-real-ip), else the last one, which the nearest proxy added."""
    own = "cf-connecting-ip" if os.environ.get("RENDER") else "x-real-ip" if os.environ.get("RAILWAY_ENVIRONMENT_ID") else ""
    edge = request.headers.get(own, "").strip() if own else ""
    fwd = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
    return (edge or fwd or (request.client.host if request.client else "unknown"))[:64]


async def check_login_limit(ip: str, message: str) -> None:
    """10 wrong tries from one address, or 50 from everywhere together, in 15 minutes. The second limit never locks out an
    address that has logged in before, so nobody can shut the owner out by guessing."""
    if len(_recent(_login_failures, ip, _LOGIN_WINDOW_S)) < _LOGIN_MAX_FAILS:
        total = await db().fetchval("SELECT count(*) FROM login_events WHERE NOT success AND at > now() - interval '15 minutes'")
        if total < _LOGIN_MAX_ALL or await db().fetchval("SELECT EXISTS (SELECT 1 FROM login_events WHERE success AND ip = $1)", ip):
            return
    raise HTTPException(429, message)


def _recent(store: Dict[str, List[float]], key: str, window: float) -> List[float]:
    now = time.time()
    hits = [t for t in store.get(key, []) if now - t < window]
    store[key] = hits
    return hits


async def record_login(request: Request, method: str, success: bool, who: str = "owner") -> None:
    try:
        await db().execute(
            "INSERT INTO login_events (ip, user_agent, method, success, who) VALUES ($1, $2, $3, $4, $5)",
            client_ip(request),
            (request.headers.get("user-agent") or "")[:300],
            method,
            success,
            who,
        )
        await db().execute("DELETE FROM login_events WHERE at < now() - interval '90 days'")
    except Exception:  # noqa: BLE001
        log.exception("Could not record login event")


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not 1 <= len(name) <= 60:
        raise HTTPException(400, "Enter your name (up to 60 characters).")
    return name


def clean_email(email: str, for_developer: bool = False) -> str:
    email = (email or "").strip().lower()
    if email == employees.USERNAME:
        raise HTTPException(400, "This address is reserved for the employee login.")
    if email and email == (ACCOUNT if current_user.get() == "developer" or for_developer else DEVELOPER).get("email"):
        raise HTTPException(400, "This address already belongs to another login here. Use a different one.")
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    return email


def check_new_password(password: str, email: str) -> None:
    problem = password_problem(password, email)
    if problem:
        raise HTTPException(400, problem)


def who_label(who: str) -> str:
    return {"owner": "Owner", "developer": "Developer"}.get(who, "Staff")


async def end_logins(who: str) -> None:
    """Log this person out everywhere and trust none of their devices. The owner's also logs out everyone else."""
    await db().execute("DELETE FROM trusted_devices WHERE who=$1", who)
    if who == "owner":
        await update_account(token_version=int(ACCOUNT.get("token_version", 1)) + 1)
    elif who == "developer":
        await update_developer()
    else:
        await db().execute("UPDATE employee_access SET version=version+1 WHERE username=$1", who)


async def forget_phone(who: str) -> None:
    """The phone is lost: this person connects a new one at their next login."""
    await save_two_step(who, secret_enc="", pending_enc="", required=True, confirmed_at=None, last_counter=0, backup_hashes=[])
    await end_logins(who)
