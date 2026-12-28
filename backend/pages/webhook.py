"""The addresses WhatsApp calls."""
import hmac
import json
import re

from fastapi import BackgroundTasks, HTTPException, Request
from fastapi.responses import PlainTextResponse

from core import META_APP_SECRET, WA_ALL
from logins import public
from whatsapp import all_verify_tokens
from bot.incoming import run_webhook, save_webhook


@public.get("/wa/webhook")
async def wa_verify(request: Request):
    qp = request.query_params
    if qp.get("hub.mode") == "subscribe" and qp.get("hub.verify_token") in all_verify_tokens():
        return PlainTextResponse(qp.get("hub.challenge", ""))
    return PlainTextResponse("Forbidden", status_code=403)


@public.post("/wa/webhook")
async def wa_webhook(request: Request, background: BackgroundTasks):
    if not META_APP_SECRET:
        raise HTTPException(503, "Meta webhook signing is not configured")
    signatures = request.headers.getlist("x-hub-signature-256")
    if len(signatures) != 1 or not re.fullmatch(r"sha256=[0-9a-f]{64}", signatures[0]):
        raise HTTPException(403, "Invalid webhook signature")
    raw = await request.body()
    expected = hmac.digest(META_APP_SECRET.encode(), raw, "sha256").hex()
    if not hmac.compare_digest(signatures[0][7:], expected):
        raise HTTPException(403, "Invalid webhook signature")
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, "Invalid webhook payload")
    if not isinstance(body, dict):
        raise HTTPException(400, "Invalid webhook payload")
    background.add_task(run_webhook, await save_webhook("", body), "", body)
    return {"status": "received"}


@public.post("/wa/webhook/n/{number_id}/{key}")
async def wa_number_webhook(number_id: str, key: str, request: Request, background: BackgroundTasks):
    """Webhook for numbers connected through a provider such as 360dialog. The secret key in the
    address proves the request comes from the provider we gave it to (360dialog doesn't sign webhooks)."""
    cfg = next((c for c in WA_ALL if c["id"] == number_id), None)
    if not cfg or not cfg.get("webhook_key") or not hmac.compare_digest(key, cfg["webhook_key"]):
        return PlainTextResponse("Not found", status_code=404)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if isinstance(body, dict) and cfg["active"] and cfg["token"]:
        background.add_task(run_webhook, await save_webhook(number_id, body), number_id, body)
    return {"status": "received"}
