"""Logging in, the first set-up, and Settings > Account: name, email, password, how long a login lasts, the login history."""
import hmac
import time
from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel

import employees
from security import hash_password, verify_password
from core import (
    ACCOUNT, DEVELOPER, LEGACY_ADMIN_PASSWORD, RESEND_API_KEY, RESET_PASSWORD, TWO_STEP, db, iso, log, now_utc,
    row_dict, two_step_on, update_account, update_developer,
)
from logins import (
    TRUST_DAYS, api, auth_problem, current_user, employee_permissions, make_token, needs_setup, public,
    require_session, require_unlock, session, unlock_token, who_of,
)
from login_guard import (
    _login_failures, check_login_limit, check_new_password, clean_email, clean_name, client_ip, end_logins,
    forget_phone, record_login, who_label,
)
from login_mail import alert_owner
from login_codes import after_password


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
