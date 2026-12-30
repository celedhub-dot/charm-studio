"""A forgotten password: the email with a link, and choosing a new one."""
import html
import re
import time
from typing import Dict, List, Optional

from fastapi import HTTPException, Request
from pydantic import BaseModel

import employees
from security import hash_password, new_reset_token, sha256_hex
from core import (
    ACCOUNT, CORS_ORIGINS, CORS_ORIGIN_REGEX, DEVELOPER, FRONTEND_URL, RESEND_API_KEY, db, log, now_utc,
    update_account, update_developer,
)
from logins import needs_setup, public
from login_guard import (
    _LOGIN_WINDOW_S, _login_failures, _recent, check_login_limit, check_new_password, client_ip, end_logins,
    record_login, who_label,
)
from login_mail import alert_owner, send_email


_FORGOT_MAX = 5

_forgot_requests: Dict[str, List[float]] = {}


class ForgotIn(BaseModel):
    email: str


class ResetIn(BaseModel):
    token: str
    password: str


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
