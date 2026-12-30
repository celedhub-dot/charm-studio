"""The phone code: the second step of a login, connecting a phone, opening the sensitive settings, new backup codes."""
import time
from typing import Any, Dict
from urllib.parse import quote

import segno
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from security import keyed_hash, new_backup_codes, new_totp_secret, plain_code, read_token, totp_match, verify_password
from core import ACCOUNT, AUTH_SECRET, DEVELOPER, db, now_utc, save_two_step, secret_box, two_step_on
from logins import _purpose_key, auth_problem, public, require_session, require_unlock, session, unlock_token, who_of
from login_guard import _login_failures, check_login_limit, client_ip, end_logins, record_login, who_label
from login_mail import alert_owner
from login_codes import accept_code, count_code_try, forget_code_tries, let_in, person, two_step_secret


class CodeIn(BaseModel):
    ticket: str = ""
    code: str
    trust: bool = False


class TwoStepStartIn(BaseModel):
    password: str = ""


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


async def password_of(who: str) -> str:
    if who == "owner":
        return ACCOUNT["password_hash"]
    if who == "developer":
        return DEVELOPER["password_hash"]
    return await db().fetchval("SELECT password_hash FROM employee_access WHERE username=$1", who) or ""
