"""Logging in, the phone code, a forgotten password, and Settings > Account, Employee access and Developer."""
import asyncio
import hmac
import html
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx
import segno
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

import employees
from security import (
    hash_password, keyed_hash, new_backup_codes, new_reset_token, new_totp_secret, password_problem, plain_code,
    read_token, sha256_hex, sign_token, totp_match, verify_password,
)
from core import (
    ACCOUNT, AUTH_SECRET, CORS_ORIGINS, CORS_ORIGIN_REGEX, DEVELOPER, FRONTEND_URL, LEGACY_ADMIN_PASSWORD,
    RESEND_API_KEY, RESEND_FROM, RESET_PASSWORD, TWO_STEP, db, iso, log, now_utc, row_dict, save_two_step, secret_box,
    two_step_on, update_account, update_developer,
)
from logins import (
    TRUST_DAYS, UNTRUSTED_SECONDS, _purpose_key, api, auth_problem, current_user, employee_permissions, make_token,
    needs_setup, public, require_session, require_unlock, session, unlock_token, who_of,
)


_LOGIN_WINDOW_S = 15 * 60
_LOGIN_MAX_FAILS = 10
_LOGIN_MAX_ALL = 50
_FORGOT_MAX = 5

TICKET_SECONDS = 5 * 60  # between the right password and the code
_CODE_MAX_FAILS = 5  # wrong codes in 15 minutes from one address
_CODE_MAX_ALL = 20  # and for one person from everywhere
_code_tries: Dict[str, List[float]] = {}
_login_failures: Dict[str, List[float]] = {}
_forgot_requests: Dict[str, List[float]] = {}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def client_ip(request: Request) -> str:
    """The caller's address. x-forwarded-for can start with anything the caller typed, so on Render the address its
    edge (Cloudflare) sets itself is used, else the last one, which the nearest proxy added."""
    edge = request.headers.get("cf-connecting-ip", "").strip() if os.environ.get("RENDER") else ""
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


def two_step_public(who: str) -> Dict[str, Any]:
    row = TWO_STEP.get(who) or {}
    return {"on": two_step_on(who), "since": iso(row.get("confirmed_at")), "backup_codes_left": len(row.get("backup_hashes") or [])}


def account_public() -> Dict[str, Any]:
    who = "developer" if current_user.get() == "developer" else "owner"
    mine = DEVELOPER if who == "developer" else ACCOUNT
    return {
        "role": who,
        "name": mine.get("name", ""),
        "email": mine.get("email", ""),
        "session_days": min(ACCOUNT.get("session_days", 30), TRUST_DAYS) if two_step_on(who) else ACCOUNT.get("session_days", 30),
        "password_changed_at": iso(mine.get("password_changed_at")),
        "created_at": iso(mine.get("created_at")),
        "two_step": two_step_public(who),
    }


class LoginIn(BaseModel):
    email: str = ""
    password: str
    device: str = ""  # this device's key, if it was trusted before


class CodeIn(BaseModel):
    ticket: str = ""
    code: str
    trust: bool = False


class TwoStepStartIn(BaseModel):
    password: str = ""


class DeveloperIn(BaseModel):
    name: str
    email: str
    password: str = ""  # chosen by the owner; empty: a temporary one is made and shown once


class SetPasswordIn(BaseModel):
    password: str
    must_change: bool = False


class SetupIn(BaseModel):
    name: str
    email: str
    password: str


class PasswordIn(BaseModel):
    current_password: str = ""
    new_password: str


class ProfileIn(BaseModel):
    name: str
    email: str
    current_password: str = ""


class SessionLengthIn(BaseModel):
    session_days: int


class ForgotIn(BaseModel):
    email: str


class ResetIn(BaseModel):
    token: str
    password: str


@public.get("/auth/config")
async def auth_config():
    """What the login screen should show (no secrets)."""
    return {
        "setup_required": needs_setup(),
        "password_reset_email": bool(RESEND_API_KEY) and bool(ACCOUNT.get("email")) and not needs_setup(),
        "problem": auth_problem(),
    }


@public.post("/auth/login")
async def login(payload: LoginIn, request: Request):
    problem = auth_problem()
    if problem:
        raise HTTPException(503, problem)
    ip = client_ip(request)
    await check_login_limit(ip, "Too many wrong attempts. Try again in 15 minutes.")

    password = payload.password or ""
    email = (payload.email or "").strip().lower()
    account_email = (ACCOUNT.get("email") or "").lower()
    email_ok = not account_email or email == account_email
    scope, method, who = None, "password", "owner"
    employee = None
    if email == employees.USERNAME:
        who = employees.USERNAME
        employee = await db().fetchrow("SELECT * FROM employee_access WHERE username=$1", employees.USERNAME)
        if not needs_setup() and employee and employee["enabled"] and verify_password(password, employee["password_hash"]):
            scope, method = ("password" if employee["must_change"] else "full"), "employee_password"
    elif email and email == DEVELOPER.get("email"):
        who = "developer"
        if not needs_setup() and DEVELOPER["enabled"] and verify_password(password, DEVELOPER["password_hash"]):
            scope = "password" if DEVELOPER["must_change"] else "full"
    elif RESET_PASSWORD and email_ok and hmac.compare_digest(password.encode(), RESET_PASSWORD.encode()):
        scope, method = ("setup" if needs_setup() else "password"), "reset_override"
    elif needs_setup():
        if LEGACY_ADMIN_PASSWORD and hmac.compare_digest(password.encode(), LEGACY_ADMIN_PASSWORD.encode()):
            scope, method = "setup", "first_login"
    elif email_ok and verify_password(password, ACCOUNT["password_hash"]):
        scope = "full"

    if not scope:
        _login_failures.setdefault(ip, []).append(time.time())
        log.warning("Failed login from %s", ip)
        await record_login(request, method, False, who if who != "owner" or email_ok else "")
        raise HTTPException(401, "Wrong password." if needs_setup() else "Wrong email or password.")
    _login_failures.pop(ip, None)
    if scope != "full":
        await record_login(request, method, True, who)
        if method == "reset_override" and scope == "password":
            await alert_owner(request, "The emergency reset password was used to log in to the Owner account")
        return make_token(scope, employee=employee, developer=who == "developer")
    return await after_password(request, who, employee, method, payload.device)


async def after_password(request: Request, who: str, employee, method: str = "password", device: str = "") -> Dict[str, Any]:
    """The password was right: let them in, or ask for the code, or have them connect a phone first."""
    is_dev = who == "developer"
    if two_step_on(who):
        until = await db().fetchval("SELECT expires_at FROM trusted_devices WHERE token_hash=$1 AND who=$2 AND expires_at > now()",
                                    sha256_hex(device), who) if device else None
        if until:
            await record_login(request, method, True, who)
            return make_token(employee=employee, developer=is_dev, until=until.timestamp())
        await record_login(request, "password_step", True, who)
        version = employee["version"] if employee is not None else DEVELOPER["version"] if is_dev else None
        return {"step": "code", "ticket": sign_token(_purpose_key("ticket"),
                                                     {"who": who, "version": version, "exp": int(time.time() + TICKET_SECONDS)})}
    await record_login(request, method, True, who)
    if who == "owner" and not (TWO_STEP.get(who) or {}).get("required"):
        return make_token()  # until the owner has connected a phone, their login works as before
    return make_token("enroll", employee=employee, developer=is_dev)


async def person(who: str):
    """The employee's row (None for the owner and the developer) and the version their logins carry."""
    if who == "owner":
        return None, None
    if who == "developer":
        return None, DEVELOPER["version"] if DEVELOPER.get("enabled") else -1
    row = await db().fetchrow("SELECT * FROM employee_access WHERE username=$1 AND enabled", who)
    return row, row["version"] if row else -1


def count_code_try(who: str, ip: str) -> None:
    """Counted before the code is looked at, so many guesses at the same moment can't slip through."""
    if len(_recent(_code_tries, f"{who}|{ip}", _LOGIN_WINDOW_S)) >= _CODE_MAX_FAILS or len(_recent(_code_tries, who, _LOGIN_WINDOW_S)) >= _CODE_MAX_ALL:
        raise HTTPException(429, "Too many wrong codes. Try again in 15 minutes.")
    for key in (f"{who}|{ip}", who):
        _code_tries.setdefault(key, []).append(time.time())


def forget_code_tries(who: str, ip: str) -> None:
    mine = len(_code_tries.pop(f"{who}|{ip}", []))
    _code_tries[who] = _code_tries.get(who, [])[:-mine or None]


def two_step_secret(who: str, field: str = "secret_enc") -> str:
    try:
        return secret_box.decrypt((TWO_STEP.get(who) or {}).get(field) or "")
    except ValueError:
        raise HTTPException(400, "Start again: connect your phone from the beginning." if field == "pending_enc"
                            else "The phone code can't be checked (was AUTH_SECRET changed on the server?).")


async def accept_code(request: Request, who: str, code: str) -> None:
    """Right 6-digit code or backup code, each only once; otherwise an error."""
    ip = client_ip(request)
    count_code_try(who, ip)
    code = plain_code(code)
    if len(code) == 6 and code.isdigit():
        counter = totp_match(two_step_secret(who), code)
        if counter is not None:
            if not await db().fetchval("UPDATE two_step SET last_counter=$2 WHERE who=$1 AND last_counter<$2 RETURNING 1", who, counter):
                forget_code_tries(who, ip)
                raise HTTPException(400, "That code was already used. Wait for the next one (up to 30 seconds).")
            forget_code_tries(who, ip)
            return
    elif len(code) == 10:
        row = await db().fetchrow("UPDATE two_step SET backup_hashes=array_remove(backup_hashes,$2) WHERE who=$1 AND $2=ANY(backup_hashes) "
                                  "RETURNING *", who, keyed_hash(AUTH_SECRET, "backup:" + who, code))
        if row:
            TWO_STEP[who] = dict(row)
            forget_code_tries(who, ip)
            await record_login(request, "backup_code", True, who)
            await alert_owner(request, f"A backup code was used for the {who_label(who)} login ({len(row['backup_hashes'])} left)")
            return
    await record_login(request, "code", False, who)
    raise HTTPException(400, "Wrong code. Type the 6 digits shown in your authenticator app now, or one of your backup codes.")


async def trust_device(who: str) -> str:
    device = new_reset_token()
    await db().execute("DELETE FROM trusted_devices WHERE expires_at < now()")
    await db().execute("INSERT INTO trusted_devices (token_hash, who, expires_at) VALUES ($1,$2,now() + make_interval(days => $3))",
                       sha256_hex(device), who, TRUST_DAYS)
    return device


async def let_in(who: str, employee, trust: bool) -> Dict[str, Any]:
    """After a right code: the login, 15 minutes of open settings and, if they ticked it, this device's key."""
    version = employee["version"] if employee is not None else DEVELOPER["version"] if who == "developer" else None
    out = make_token(employee=employee, developer=who == "developer", until=None if trust else time.time() + UNTRUSTED_SECONDS)
    out.update(unlock_token(who, version))
    if trust:
        out["device"] = await trust_device(who)
    return out


@public.post("/auth/code")
async def login_code(payload: CodeIn, request: Request):
    """The second step of a login: the ticket from the right password, and the code."""
    problem = auth_problem()
    if problem:
        raise HTTPException(503, problem)
    seen = read_token(_purpose_key("ticket"), payload.ticket.strip())
    who = seen.get("who") if seen else None
    employee, version = await person(who) if who else (None, -1)
    if not who or seen.get("version") != version or not two_step_on(who):
        raise HTTPException(401, "That took too long. Enter your password again.")
    await accept_code(request, who, payload.code)
    await record_login(request, "code", True, who)
    return await let_in(who, employee, payload.trust)


@session.post("/two-step/start")
async def two_step_start(payload: TwoStepStartIn, request: Request, claims: Dict[str, Any] = Depends(require_session)):
    """The QR code to connect a phone. The phone in use now keeps working until the new one's first code is right."""
    who = who_of(claims)
    if claims["scope"] not in ("full", "enroll"):
        raise HTTPException(403, "Choose your new password first.")
    if claims["scope"] == "full":
        require_unlock(request, claims)
        ip = client_ip(request)
        await check_login_limit(ip, "Too many wrong attempts. Try again in 15 minutes.")
        if not verify_password(payload.password or "", await password_of(who)):
            _login_failures.setdefault(ip, []).append(time.time())
            await record_login(request, "two_step_start", False, who)
            raise HTTPException(400, "Your password is wrong.")
    elif two_step_on(who):
        raise HTTPException(409, "A phone is already connected. Log in again.")
    secret = new_totp_secret()
    await save_two_step(who, pending_enc=secret_box.encrypt(secret))
    label = "Custom Label:" + who_label(who)
    uri = f"otpauth://totp/{quote(label)}?secret={secret}&issuer={quote('Custom Label')}"
    qr = segno.make(uri, error="m").svg_data_uri(scale=5, border=3)
    return JSONResponse({"qr": qr, "key": " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))}, headers={"Cache-Control": "no-store"})


@session.post("/two-step/confirm")
async def two_step_confirm(payload: CodeIn, request: Request, claims: Dict[str, Any] = Depends(require_session)):
    """The first code from the new phone. From now on this person always needs a code; every other device is logged out."""
    who = who_of(claims)
    if claims["scope"] not in ("full", "enroll"):
        raise HTTPException(403, "Choose your new password first.")
    replaced = two_step_on(who)
    if claims["scope"] == "full":
        require_unlock(request, claims)
    elif replaced:
        raise HTTPException(409, "A phone is already connected. Log in again.")
    ip = client_ip(request)
    secret = two_step_secret(who, "pending_enc")
    count_code_try(who, ip)
    counter = totp_match(secret, plain_code(payload.code))
    if counter is None:
        raise HTTPException(400, "Wrong code. Type the 6 digits your phone shows now. If it stays wrong, set your phone's time to automatic.")
    forget_code_tries(who, ip)
    codes = new_backup_codes()
    await save_two_step(who, secret_enc=secret_box.encrypt(secret), pending_enc="", required=True, confirmed_at=now_utc(),
                        last_counter=counter, backup_hashes=[keyed_hash(AUTH_SECRET, "backup:" + who, plain_code(c)) for c in codes])
    await end_logins(who)
    await record_login(request, "two_step_on", True, who)
    await alert_owner(request, f"A new phone was connected to the {who_label(who)} login" if replaced
                      else f"2-step login was turned on for the {who_label(who)} login")
    employee, _ = await person(who)
    return JSONResponse({**await let_in(who, employee, payload.trust), "backup_codes": codes}, headers={"Cache-Control": "no-store"})


@session.post("/two-step/unlock")
async def two_step_unlock(payload: CodeIn, request: Request, claims: Dict[str, Any] = Depends(require_session)):
    """Open the sensitive settings for 15 minutes."""
    who = who_of(claims)
    if claims["scope"] != "full" or not two_step_on(who):
        raise HTTPException(409, "Connect your phone first.")
    await accept_code(request, who, payload.code)
    await record_login(request, "unlock", True, who)
    return unlock_token(who, claims.get("version"))


@session.post("/two-step/backup-codes")
async def two_step_backup_codes(request: Request, claims: Dict[str, Any] = Depends(require_session)):
    """Ten new backup codes; the old ones stop working."""
    who = who_of(claims)
    if claims["scope"] != "full" or not two_step_on(who):
        raise HTTPException(409, "Connect your phone first.")
    require_unlock(request, claims)
    codes = new_backup_codes()
    await save_two_step(who, backup_hashes=[keyed_hash(AUTH_SECRET, "backup:" + who, plain_code(c)) for c in codes])
    await record_login(request, "new_backup_codes", True, who)
    await alert_owner(request, f"New backup codes were made for the {who_label(who)} login")
    return JSONResponse({"backup_codes": codes}, headers={"Cache-Control": "no-store"})


def who_label(who: str) -> str:
    return {"owner": "Owner", "developer": "Developer"}.get(who, "Staff")


async def password_of(who: str) -> str:
    if who == "owner":
        return ACCOUNT["password_hash"]
    if who == "developer":
        return DEVELOPER["password_hash"]
    return await db().fetchval("SELECT password_hash FROM employee_access WHERE username=$1", who) or ""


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


_alerts: set = set()


async def alert_owner(request: Request, what: str, also: str = "") -> None:
    """An email to the owner about a changed password, code or login. Sent on the side: a slow mail service never holds up
    the change; a failed email shows under Settings > Security. also: a second address (the owner's old email)."""
    to = [e for e in dict.fromkeys([ACCOUNT.get("email", ""), also]) if e]
    when = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y, %I:%M %p")
    lines = [f"{what}.", f"When: {when} (India time)", f"From: {client_ip(request)}, {(request.headers.get('user-agent') or 'unknown device')[:160]}",
             "If this was you or someone you asked, there is nothing to do. If not, open Custom Label, go to Settings > Security, "
             "log out all other devices and change your password."]

    async def send():
        for address in to:
            ok = bool(RESEND_API_KEY) and await send_email(address, f"Custom Label security: {what}"[:150], "\n\n".join(lines),
                                                           "".join(f"<p>{html.escape(x)}</p>" for x in lines))
            if not ok:
                await record_login(request, "alert_email", False, "owner")
    task = asyncio.create_task(send())
    _alerts.add(task)
    task.add_done_callback(_alerts.discard)


@session.get("/auth/me")
async def auth_me(claims: Dict[str, Any] = Depends(require_session)):
    if claims["sub"] == "employee":
        return {"role": "employee", "name": "Employee 101", "email": claims["username"], "two_step": two_step_public(claims["username"]),
                "scope": claims["scope"], "permissions": sorted(p for p in employee_permissions.get() if not p.startswith("show:")),
                "hidden": sorted(claims["hidden"])}
    return {
        **account_public(),
        "scope": claims.get("scope"),
        "hidden": sorted(claims.get("hidden") or []),
        "expires_at": datetime.fromtimestamp(claims["exp"], timezone.utc).isoformat(),
        "reset_override_active": bool(RESET_PASSWORD),
    }


@session.post("/account/setup")
async def account_setup(payload: SetupIn, request: Request, claims: Dict[str, Any] = Depends(require_session)):
    if claims.get("scope") != "setup" or not needs_setup():
        raise HTTPException(409, "Your account is already set up.")
    name, email = clean_name(payload.name), clean_email(payload.email)
    check_new_password(payload.password, email)
    await update_account(
        name=name,
        email=email,
        password_hash=hash_password(payload.password),
        password_changed_at=now_utc(),
        token_version=int(ACCOUNT.get("token_version", 1)) + 1,
    )
    await record_login(request, "account_setup", True)
    return make_token("full")


@session.post("/account/password")
async def change_password(payload: PasswordIn, request: Request, claims: Dict[str, Any] = Depends(require_session)):
    scope, who = claims.get("scope"), who_of(claims)
    if scope not in ("full", "password", "setup"):
        raise HTTPException(403, "Connect your phone first.")
    if scope == "full":
        require_unlock(request, claims)
    if who == "developer":
        if scope == "full" and not verify_password(payload.current_password or "", DEVELOPER["password_hash"]):
            raise HTTPException(400, "Your current password is wrong.")
        check_new_password(payload.new_password, DEVELOPER["email"])
        if verify_password(payload.new_password, DEVELOPER["password_hash"]):
            raise HTTPException(400, "Choose a different password.")
        await db().execute("DELETE FROM trusted_devices WHERE who=$1", who)
        await update_developer(password_hash=hash_password(payload.new_password), must_change=False, password_changed_at=now_utc())
        await record_login(request, "password_changed", True, who)
        await alert_owner(request, "The Developer's password was changed")
        if scope == "password":
            return await after_password(request, who, None)
        return {**make_token(developer=True, until=claims["exp"]), **unlock_token(who, DEVELOPER["version"])}
    if claims["sub"] == "employee":
        row = await db().fetchrow("SELECT * FROM employee_access WHERE username=$1", claims["username"])
        if scope == "full" and not verify_password(payload.current_password or "", row["password_hash"]):
            raise HTTPException(400, "Your current password is wrong.")
        check_new_password(payload.new_password, row["username"])
        if verify_password(payload.new_password, row["password_hash"]):
            raise HTTPException(400, "Choose a different password.")
        row = await db().fetchrow("UPDATE employee_access SET password_hash=$1, must_change=false, version=version+1 "
                                  "WHERE username=$2 AND enabled AND version=$3 RETURNING *",
                                  hash_password(payload.new_password), claims["username"], claims["version"])
        if not row:
            raise HTTPException(401, "Please log in again.")
        await db().execute("DELETE FROM trusted_devices WHERE who=$1", who)
        await record_login(request, "password_changed", True, who)
        await alert_owner(request, "The Staff password was changed")
        if scope == "password":
            return await after_password(request, who, row, "employee_password")
        return {**make_token(employee=row, until=claims["exp"]), **unlock_token(who, row["version"])}
    if scope == "setup" or needs_setup():
        raise HTTPException(409, "Finish setting up your account first.")
    if scope == "full" and not verify_password(payload.current_password or "", ACCOUNT["password_hash"]):
        raise HTTPException(400, "Your current password is wrong.")
    check_new_password(payload.new_password, ACCOUNT.get("email", ""))
    if verify_password(payload.new_password, ACCOUNT["password_hash"]):
        raise HTTPException(400, "That's your current password. Choose a new one.")
    await update_account(
        password_hash=hash_password(payload.new_password),
        password_changed_at=now_utc(),
        token_version=int(ACCOUNT.get("token_version", 1)) + 1,
    )
    await db().execute("DELETE FROM trusted_devices WHERE who='owner'")
    await record_login(request, "password_changed", True)
    await alert_owner(request, "The Owner's password was changed")
    if scope == "password":  # the emergency way in: a lost phone is replaced too
        if two_step_on("owner"):
            await forget_phone("owner")
        return await after_password(request, "owner", None)
    # keeps this device logged in; every other device is logged out
    return {**make_token("full", until=claims["exp"] if two_step_on("owner") else None), **unlock_token("owner")}


@api.get("/account")
async def get_account():
    return account_public()


@api.get("/employee")
async def employee_access():
    row = await db().fetchrow("SELECT username, enabled, permissions, hidden, password_hash <> '' AS initialized "
                              "FROM employee_access WHERE username=$1", employees.USERNAME)
    return {**dict(row), "options": employees.PERMISSIONS, "two_step": two_step_on(employees.USERNAME),
            "hidden": sorted(employees.hidden_pages(row["hidden"], staff=True)), **page_switches(staff=True)}


def page_switches(staff: bool) -> Dict[str, Any]:
    return {"pages": employees.PAGES,
            "settings_pages": {k: v for k, v in employees.SETTINGS_PAGES.items() if not (staff and k in employees.NOT_FOR_STAFF)}}


def switched(saved, staff: bool, key: str, on: bool) -> List[str]:
    """The pages that are off after switching one on or off. key: "show:<page>" """
    page = key[5:]
    if page not in employees.SECTIONS or (staff and page in employees.NOT_FOR_STAFF):
        raise HTTPException(400, "Unknown page")
    hidden = employees.hidden_pages(saved, staff)
    return sorted(hidden - {page} if on else hidden | {page})


class EmployeeChange(BaseModel):
    key: str
    enabled: bool


@api.patch("/employee")
async def change_employee_access(payload: EmployeeChange, request: Request):
    if payload.key == "enabled":
        await db().execute("UPDATE employee_access SET enabled=$1, version=version+1 "
                           "WHERE username=$2 AND enabled<>$1", payload.enabled, employees.USERNAME)
        await record_login(request, "staff_on" if payload.enabled else "staff_off", True, current_user.get())
        await alert_owner(request, f"The Staff login was switched {'on' if payload.enabled else 'off'} by the {who_label(current_user.get())}")
    elif payload.key.startswith("show:"):
        async with db().acquire() as conn, conn.transaction():
            saved = await conn.fetchval("SELECT hidden FROM employee_access WHERE username=$1 FOR UPDATE", employees.USERNAME)
            await conn.execute("UPDATE employee_access SET hidden=$1 WHERE username=$2",
                               switched(saved, True, payload.key, payload.enabled), employees.USERNAME)
    elif payload.key in employees.PERMISSIONS:
        await db().execute("UPDATE employee_access SET permissions=CASE WHEN $1 THEN "
                           "array_append(array_remove(permissions,$2),$2) ELSE array_remove(permissions,$2) END "
                           "WHERE username=$3", payload.enabled, payload.key, employees.USERNAME)
    else:
        raise HTTPException(400, "Unknown permission")
    return await employee_access()


@api.post("/employee/temporary-password")
async def issue_employee_password(request: Request):
    temporary = secrets.token_urlsafe(20)
    await db().execute("UPDATE employee_access SET password_hash=$1, must_change=true, version=version+1 "
                       "WHERE username=$2", hash_password(temporary), employees.USERNAME)
    await db().execute("DELETE FROM trusted_devices WHERE who=$1", employees.USERNAME)
    await record_login(request, "staff_password", True, current_user.get())
    await alert_owner(request, f"A new temporary Staff password was made by the {who_label(current_user.get())}")
    return Response(content=json.dumps({"password": temporary}), media_type="application/json",
                    headers={"Cache-Control": "no-store"})


@api.post("/employee/password")
async def set_employee_password(payload: SetPasswordIn, request: Request):
    """The owner chooses the staff password. Everyone on the old one is logged out."""
    check_new_password(payload.password, employees.USERNAME)
    await db().execute("UPDATE employee_access SET password_hash=$1, must_change=$2, version=version+1 WHERE username=$3",
                       hash_password(payload.password), payload.must_change, employees.USERNAME)
    await db().execute("DELETE FROM trusted_devices WHERE who=$1", employees.USERNAME)
    await record_login(request, "staff_password", True, current_user.get())
    await alert_owner(request, f"The Staff password was set by the {who_label(current_user.get())}")
    return await employee_access()


@api.post("/employee/reset-code")
async def reset_employee_code(request: Request):
    """Staff lost their phone: they connect a new one at the next login."""
    await forget_phone(employees.USERNAME)
    await record_login(request, "staff_code_reset", True, current_user.get())
    await alert_owner(request, f"The Staff phone code was reset by the {who_label(current_user.get())}")
    return await employee_access()


@api.get("/developer")
async def developer_access():
    if not DEVELOPER:
        return {"exists": False}
    return {"exists": True, "name": DEVELOPER["name"], "email": DEVELOPER["email"], "enabled": DEVELOPER["enabled"],
            "must_change": DEVELOPER["must_change"], "two_step": two_step_on("developer"),
            "hidden": sorted(employees.hidden_pages(DEVELOPER["hidden"], staff=False)), **page_switches(staff=False)}


def _new_password_answer(temporary: str) -> JSONResponse:
    return JSONResponse({"password": temporary}, headers={"Cache-Control": "no-store"})


@api.post("/developer")
async def add_developer(payload: DeveloperIn, request: Request):
    """Add the developer's login. The temporary password is shown once; they choose their own at the first login."""
    if not two_step_on("owner"):
        raise HTTPException(409, "Connect your own phone first (Settings, Account). Then add the developer.")
    if DEVELOPER:
        raise HTTPException(409, "There is already a developer login.")
    name, email = clean_name(payload.name), clean_email(payload.email, for_developer=True)
    if payload.password:
        check_new_password(payload.password, email)
    temporary = "" if payload.password else secrets.token_urlsafe(20)
    row = await db().fetchrow("INSERT INTO developer_access (name, email, password_hash, must_change) VALUES ($1,$2,$3,$4) "
                              "ON CONFLICT DO NOTHING RETURNING *",
                              name, email, hash_password(payload.password or temporary), bool(temporary))
    if not row:
        raise HTTPException(409, "There is already a developer login.")
    DEVELOPER.update(dict(row))
    await record_login(request, "developer_added", True)
    await alert_owner(request, "A Developer login was added")
    return _new_password_answer(temporary)


@api.patch("/developer")
async def change_developer(payload: EmployeeChange, request: Request):
    if not DEVELOPER:
        raise HTTPException(404, "There is no developer login yet.")
    if payload.key.startswith("show:"):  # they stay logged in; the page is simply on or off from now
        row = await db().fetchrow("UPDATE developer_access SET hidden=$1 WHERE id=1 RETURNING *",
                                  switched(DEVELOPER["hidden"], False, payload.key, payload.enabled))
        DEVELOPER.update(dict(row))
        return await developer_access()
    if payload.key != "enabled":
        raise HTTPException(400, "Unknown setting")
    await db().execute("DELETE FROM trusted_devices WHERE who='developer'")
    await update_developer(enabled=payload.enabled)
    await record_login(request, "developer_on" if payload.enabled else "developer_off", True)
    await alert_owner(request, f"The Developer login was switched {'on' if payload.enabled else 'off'}")
    return await developer_access()


@api.post("/developer/temporary-password")
async def issue_developer_password(request: Request):
    if not DEVELOPER:
        raise HTTPException(404, "There is no developer login yet.")
    temporary = secrets.token_urlsafe(20)
    await db().execute("DELETE FROM trusted_devices WHERE who='developer'")
    await update_developer(password_hash=hash_password(temporary), must_change=True)
    await record_login(request, "developer_password", True)
    await alert_owner(request, "A new temporary Developer password was made")
    return _new_password_answer(temporary)


@api.post("/developer/password")
async def set_developer_password(payload: SetPasswordIn, request: Request):
    """The owner chooses the developer's password. The developer is logged out everywhere."""
    if not DEVELOPER:
        raise HTTPException(404, "There is no developer login yet.")
    check_new_password(payload.password, DEVELOPER["email"])
    await db().execute("DELETE FROM trusted_devices WHERE who='developer'")
    await update_developer(password_hash=hash_password(payload.password), must_change=payload.must_change, password_changed_at=now_utc())
    await record_login(request, "developer_password", True)
    await alert_owner(request, "The Developer's password was set by the Owner")
    return await developer_access()


@api.post("/developer/reset-code")
async def reset_developer_code(request: Request):
    if not DEVELOPER:
        raise HTTPException(404, "There is no developer login yet.")
    await forget_phone("developer")
    await record_login(request, "developer_code_reset", True)
    await alert_owner(request, "The Developer's phone code was reset")
    return await developer_access()


@api.put("/account/profile")
async def update_profile(payload: ProfileIn, request: Request):
    name, email = clean_name(payload.name), clean_email(payload.email)
    who = current_user.get()
    mine = DEVELOPER if who == "developer" else ACCOUNT
    old = (mine.get("email") or "").lower()
    if email != old and not verify_password(payload.current_password or "", mine["password_hash"]):
        raise HTTPException(400, "Enter your current password to change your email.")
    if who == "developer":
        row = await db().fetchrow("UPDATE developer_access SET name=$1, email=$2 WHERE id=1 RETURNING *", name, email)
        DEVELOPER.update(dict(row))
    else:
        await update_account(name=name, email=email)
    if email != old:
        await db().execute("DELETE FROM password_resets WHERE who=$1", who)  # links sent to the old address stop working
        await record_login(request, "email_changed", True, who)
        await alert_owner(request, f"The {who_label(who)}'s login email was changed", also=old if who == "owner" else "")
    return account_public()


@api.put("/account/session")
async def update_session_length(payload: SessionLengthIn):
    if payload.session_days not in (1, 7, 30, 90):
        raise HTTPException(400, "Choose 1, 7, 30 or 90 days.")
    await update_account(session_days=payload.session_days)
    return account_public()


@api.post("/account/logout-others")
async def logout_other_devices(request: Request, claims: Dict[str, Any] = Depends(require_session)):
    who = claims["sub"]
    await end_logins(who)
    await record_login(request, "logout_all", True, who)
    out = make_token(developer=who == "developer", until=claims["exp"] if two_step_on(who) else None)
    return {**out, **unlock_token(who, DEVELOPER["version"] if who == "developer" else None)}


@api.get("/account/logins")
async def recent_logins():
    rows = await db().fetch(
        "SELECT at, ip, user_agent, method, success, who FROM login_events ORDER BY at DESC LIMIT 25"
    )
    return [row_dict(r) for r in rows]


def allowed_origin(origin: str) -> bool:
    origin = (origin or "").rstrip("/")
    return bool(origin) and (origin in CORS_ORIGINS or bool(CORS_ORIGIN_REGEX and re.fullmatch(CORS_ORIGIN_REGEX, origin)))


def frontend_base(request: Request) -> Optional[str]:
    if FRONTEND_URL:
        return FRONTEND_URL
    origin = request.headers.get("origin", "")
    return origin.rstrip("/") if allowed_origin(origin) else None


async def send_reset_email(to: str, name: str, link: str) -> bool:
    greeting = f"Hi {html.escape(name)}," if name else "Hi,"
    text = (
        f"{greeting.replace('&amp;', '&')}\n\nSomeone (hopefully you) asked to reset your Custom Label password.\n"
        f"Open this link within 30 minutes to choose a new one:\n\n{link}\n\n"
        "If you didn't ask for this, ignore this email. Your password won't change."
    )
    body_html = (
        f"<p>{greeting}</p><p>Someone (hopefully you) asked to reset your Custom Label password.</p>"
        f'<p><a href="{html.escape(link)}" style="background:#2D4A22;color:#fff;padding:10px 16px;'
        'border-radius:8px;text-decoration:none;display:inline-block">Choose a new password</a></p>'
        "<p>The link works for 30 minutes. If you didn't ask for this, ignore this email. "
        "Your password won't change.</p>"
    )
    return await send_email(to, "Reset your Custom Label password", text, body_html)


async def send_email(to: str, subject: str, text: str, body_html: str) -> bool:
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {RESEND_API_KEY}"},
                json={"from": RESEND_FROM, "to": [to], "subject": subject, "html": body_html, "text": text},
            )
    except httpx.HTTPError:
        log.exception("Could not reach Resend")
        return False
    if resp.status_code >= 300:
        log.error("Resend refused the email (%s): %s", resp.status_code, resp.text[:300])
        return False
    return True


@public.post("/auth/forgot")
async def forgot_password(payload: ForgotIn, request: Request):
    generic = {"ok": True, "message": "If that email matches your account, a reset link is on its way. It works for 30 minutes."}
    ip = client_ip(request)
    if len(_recent(_forgot_requests, ip, _LOGIN_WINDOW_S)) >= _FORGOT_MAX:
        raise HTTPException(429, "Too many reset requests. Try again in 15 minutes.")
    _forgot_requests.setdefault(ip, []).append(time.time())

    email = (payload.email or "").strip().lower()
    if email == employees.USERNAME:
        return generic
    who = "developer" if email and email == DEVELOPER.get("email") and DEVELOPER["enabled"] else "owner"
    mine = DEVELOPER if who == "developer" else ACCOUNT
    if needs_setup() or not RESEND_API_KEY or not email or email != (mine.get("email") or "").lower():
        return generic
    base = frontend_base(request)
    if not base:
        log.error("Password reset requested but FRONTEND_URL is not set and the request origin isn't allowed.")
        return generic
    token = new_reset_token()
    await db().execute("DELETE FROM password_resets WHERE expires_at < now() OR used_at IS NOT NULL")
    await db().execute(
        "INSERT INTO password_resets (token_hash, expires_at, who) VALUES ($1, now() + interval '30 minutes', $2)",
        sha256_hex(token), who,
    )
    sent = await send_reset_email(mine["email"], mine.get("name", ""), f"{base}/reset-password?token={token}")
    await record_login(request, "reset_requested", sent, who)
    return generic


@public.post("/auth/reset")
async def reset_password(payload: ResetIn, request: Request):
    ip = client_ip(request)
    await check_login_limit(ip, "Too many attempts. Try again in 15 minutes.")
    token_hash = sha256_hex((payload.token or "").strip())
    found = await db().fetchval(
        "SELECT who FROM password_resets WHERE token_hash = $1 AND used_at IS NULL AND expires_at > now()", token_hash
    )
    if not found or needs_setup() or (found == "developer" and not DEVELOPER.get("enabled")):
        _login_failures.setdefault(ip, []).append(time.time())
        raise HTTPException(400, "This reset link is invalid or has expired. Request a new one.")
    check_new_password(payload.password, (DEVELOPER if found == "developer" else ACCOUNT).get("email", ""))
    if not await db().fetchval("UPDATE password_resets SET used_at = now() WHERE token_hash = $1 AND used_at IS NULL RETURNING 1", token_hash):
        raise HTTPException(400, "This reset link is invalid or has expired. Request a new one.")
    if found == "developer":
        await update_developer(password_hash=hash_password(payload.password), must_change=False, password_changed_at=now_utc())
    else:
        await update_account(password_hash=hash_password(payload.password), password_changed_at=now_utc())
    await end_logins(found)  # the phone code is still asked at the next login
    await db().execute("DELETE FROM password_resets WHERE used_at IS NULL AND who = $1", found)
    await record_login(request, "email_reset", True, found)
    await alert_owner(request, f"The {who_label(found)}'s password was reset with an email link")
    return {"ok": True}
