"""Emails about logins: sending one, and telling the owner about a changed password, code or login."""
import asyncio
import html
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import Request

from core import ACCOUNT, RESEND_API_KEY, RESEND_FROM, log
from login_guard import client_ip, record_login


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
