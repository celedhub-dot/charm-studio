"""Settings > WhatsApp numbers. Tokens are encrypted at rest and never returned."""
import re
import secrets
import uuid
from typing import Any, Dict, Literal, Optional

import httpx
from fastapi import HTTPException, Request
from pydantic import BaseModel

from core import AUTH_SECRET, WA_ALL, WA_GRAPH_VERSION, db, load_wa_numbers, secret_box
from logins import api, employee_permissions
from whatsapp import D360_BASE, _api_error, public_base_url
from templates import TEMPLATE_CACHE


LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,39}$")
META_CHECK_FAILED = 424  # tells the frontend it may offer "Save anyway"


class WaNumberIn(BaseModel):
    label: str
    provider: Literal["meta", "360dialog"] = "meta"
    phone_id: str  # Meta: Phone Number ID. 360dialog: the WhatsApp number with country code.
    token: str  # Meta: access token. 360dialog: API key.
    display: str = ""
    verify_token: str = ""
    bot_mode: Optional[Literal["ask", "read", "off"]] = None
    waba_id: str = ""  # Meta only: WhatsApp Business Account ID, for templates
    skip_check: bool = False


class WaNumberPatch(BaseModel):
    label: Optional[str] = None
    phone_id: Optional[str] = None
    token: Optional[str] = None  # empty/None keeps the saved token
    display: Optional[str] = None
    verify_token: Optional[str] = None  # None keeps, "" clears
    active: Optional[bool] = None
    staff_inquiries: Optional[bool] = None
    bot_mode: Optional[Literal["ask", "read", "off"]] = None
    waba_id: Optional[str] = None
    skip_check: bool = False


def number_webhook_url(base: str, cfg: Dict[str, Any]) -> str:
    return f"{base}/api/wa/webhook/n/{cfg['id']}/{cfg['webhook_key']}" if cfg.get("webhook_key") else ""


def wa_public(cfg: Dict[str, Any], base: str = "") -> Dict[str, Any]:
    return {
        "id": cfg["id"],
        "label": cfg["label"],
        "logical_id": cfg["logical_id"],
        "display": cfg["display"],
        "phone_id": cfg["phone_id"],
        "provider": cfg.get("provider", "meta"),
        "bot_mode": cfg.get("bot_mode", "ask"),
        "staff_inquiries": cfg.get("staff_inquiries", False),
        "waba_id": cfg.get("waba_id", ""),
        "webhook_url": number_webhook_url(base, cfg) if base and cfg.get("provider") == "360dialog" else "",
        "token_hint": f"••••{cfg['token_last4']}" if cfg.get("token_last4") else "",
        "token_ok": cfg["token"] is not None,
        "active": cfg["active"],
        "has_verify_token": bool(cfg.get("verify")),
        "created_at": cfg["created_at"],
    }


def clean_label(label: str) -> str:
    label = " ".join((label or "").split())
    if not LABEL_RE.match(label):
        raise HTTPException(400, "Name: 1-40 letters, numbers, spaces, - or _ (start with a letter or number).")
    return label


def clean_phone_id(phone_id: str, provider: str = "meta") -> str:
    if provider == "360dialog":
        digits = re.sub(r"\D", "", phone_id or "")
        if not 8 <= len(digits) <= 15:
            raise HTTPException(400, "Enter the WhatsApp number with country code, e.g. 918339039324.")
        return digits
    phone_id = (phone_id or "").strip()
    if not re.fullmatch(r"\d{5,30}", phone_id):
        raise HTTPException(400, "Phone Number ID should be the long number from Meta's API Setup page (digits only).")
    return phone_id


def clean_waba_id(value: str) -> str:
    value = (value or "").strip()
    if value and not re.fullmatch(r"\d{5,30}", value):
        raise HTTPException(400, "WhatsApp Business Account ID should be digits only (from WhatsApp Manager).")
    return value


def clean_wa_token(token: str, provider: str = "meta") -> str:
    token = (token or "").strip()
    if len(token) < 20 or " " in token:
        what = "360dialog API key" if provider == "360dialog" else "access token"
        raise HTTPException(400, f"That {what} looks incomplete. Copy the whole value.")
    return token


async def meta_check(phone_id: str, token: str) -> Dict[str, Any]:
    """Ask Meta about this number. Raises HTTPException(424) with Meta's message if it's rejected."""
    url = f"https://graph.facebook.com/{WA_GRAPH_VERSION}/{phone_id}"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                url,
                params={"fields": "display_phone_number,verified_name,quality_rating"},
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError:
        raise HTTPException(META_CHECK_FAILED, "Couldn't reach Meta to check this number. Try again, or save anyway.")
    data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
    if resp.status_code >= 300:
        msg = (data.get("error") or {}).get("message") if isinstance(data, dict) else None
        raise HTTPException(META_CHECK_FAILED, f"Meta rejected these details: {msg or resp.status_code}")
    # Reading the number only needs whatsapp_business_management; sending needs whatsapp_business_messaging too.
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            perms = await client.get(
                f"https://graph.facebook.com/{WA_GRAPH_VERSION}/me/permissions",
                headers={"Authorization": f"Bearer {token}"},
            )
        granted = (
            {p.get("permission") for p in perms.json().get("data", []) if p.get("status") == "granted"}
            if perms.status_code < 300 else None
        )
    except (httpx.HTTPError, ValueError, AttributeError):
        granted = None  # couldn't tell: don't block saving
    if granted and "whatsapp_business_messaging" not in granted:
        raise HTTPException(
            META_CHECK_FAILED,
            "This token can read the number but can't send messages: it's missing the whatsapp_business_messaging "
            "permission. Make a new token with whatsapp_business_messaging and whatsapp_business_management ticked.",
        )
    return data if isinstance(data, dict) else {}


async def d360_set_webhook(api_key: str, url: str) -> None:
    """Point the 360dialog number's webhook at Custom Label. Raises HTTPException(424) on failure."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(f"{D360_BASE}/v1/configs/webhook", json={"url": url}, headers={"D360-API-KEY": api_key})
    except httpx.HTTPError:
        raise HTTPException(META_CHECK_FAILED, "Couldn't reach 360dialog to set the webhook. Try again, or save anyway.")
    if resp.status_code >= 300:
        raise HTTPException(META_CHECK_FAILED, f"360dialog rejected the API key or webhook: {_api_error(resp)}")


def find_number(number_id: str) -> Dict[str, Any]:
    cfg = next((c for c in WA_ALL if c["id"] == number_id), None)
    if not cfg:
        raise HTTPException(404, "That WhatsApp number no longer exists.")
    return cfg


def ensure_unique(label: Optional[str] = None, phone_id: Optional[str] = None, exclude: str = "") -> None:
    for c in WA_ALL:
        if c["id"] == exclude:
            continue
        if label and c["label"].casefold() == label.casefold():
            raise HTTPException(409, f"You already have a number called '{c['label']}'.")
        if phone_id and c["phone_id"] == phone_id:
            raise HTTPException(409, f"This number is already saved as '{c['label']}'.")


# What a staff login gets about a number: enough to read its chats and send from it, never its IDs, key or webhook address
STAFF_NUMBER_FIELDS = ("id", "label", "logical_id", "display", "active", "provider", "token_ok")


@api.get("/wa/numbers")
async def list_wa_numbers(request: Request):
    if employee_permissions.get() is not None:
        return [{k: v for k, v in wa_public(c).items() if k in STAFF_NUMBER_FIELDS} for c in WA_ALL]
    base = public_base_url(request)
    return [wa_public(c, base) for c in WA_ALL]


@api.post("/wa/numbers", status_code=201)
async def add_wa_number(payload: WaNumberIn, request: Request):
    if not AUTH_SECRET:
        raise HTTPException(503, "Set AUTH_SECRET on the server before saving WhatsApp numbers.")
    provider = payload.provider
    label = clean_label(payload.label)
    phone_id = clean_phone_id(payload.phone_id, provider)
    token = clean_wa_token(payload.token, provider)
    ensure_unique(label, phone_id)
    display = " ".join(payload.display.split())[:40]
    number_id = str(uuid.uuid4())
    webhook_key = secrets.token_urlsafe(24) if provider == "360dialog" else ""
    bot_mode = payload.bot_mode or ("read" if provider == "360dialog" else "ask")
    if provider == "360dialog":
        display = display or f"+{phone_id}"
        if not payload.skip_check:
            url = number_webhook_url(public_base_url(request), {"id": number_id, "webhook_key": webhook_key})
            await d360_set_webhook(token, url)
    elif not payload.skip_check:
        info = await meta_check(phone_id, token)
        display = display or info.get("display_phone_number", "")
    verify = payload.verify_token.strip()
    waba_id = clean_waba_id(payload.waba_id) if provider == "meta" else ""
    await db().execute(
        "INSERT INTO wa_numbers (id, label, display, phone_id, token_enc, token_last4, verify_token_enc, "
        "provider, bot_mode, webhook_key, waba_id) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)",
        number_id, label, display, phone_id, secret_box.encrypt(token), token[-4:],
        secret_box.encrypt(verify) if verify else "", provider, bot_mode, webhook_key, waba_id,
    )
    await load_wa_numbers()
    return wa_public(find_number(number_id), public_base_url(request))


@api.patch("/wa/numbers/{number_id}")
async def update_wa_number(number_id: str, payload: WaNumberPatch, request: Request):
    cfg = find_number(number_id)
    provider = cfg.get("provider", "meta")
    changes: Dict[str, Any] = {}
    label = clean_label(payload.label) if payload.label is not None else None
    phone_id = clean_phone_id(payload.phone_id, provider) if payload.phone_id is not None else None
    token = clean_wa_token(payload.token, provider) if payload.token else None
    ensure_unique(
        label if label and label != cfg["label"] else None,
        phone_id if phone_id and phone_id != cfg["phone_id"] else None,
        exclude=number_id,
    )
    if not payload.skip_check:
        if provider == "360dialog" and token:
            await d360_set_webhook(token, number_webhook_url(public_base_url(request), cfg))
        elif provider == "meta" and (token or (phone_id and phone_id != cfg["phone_id"])):
            check_token = token or cfg["token"]
            if check_token:
                await meta_check(phone_id or cfg["phone_id"], check_token)
    if label is not None:
        changes["label"] = label
    if phone_id is not None:
        changes["phone_id"] = phone_id
    if token:
        changes["token_enc"] = secret_box.encrypt(token)
        changes["token_last4"] = token[-4:]
    if payload.display is not None:
        changes["display"] = " ".join(payload.display.split())[:40]
    if payload.verify_token is not None:
        v = payload.verify_token.strip()
        changes["verify_token_enc"] = secret_box.encrypt(v) if v else ""
    if payload.active is not None:
        changes["active"] = payload.active
    if payload.staff_inquiries is not None:
        changes["staff_inquiries"] = payload.staff_inquiries
    if payload.bot_mode is not None:
        changes["bot_mode"] = payload.bot_mode
    if payload.waba_id is not None and provider == "meta":
        changes["waba_id"] = clean_waba_id(payload.waba_id)
    TEMPLATE_CACHE.pop(number_id, None)
    if changes:
        cols = list(changes)  # fixed names from this function
        sets = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
        async with db().acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    f"UPDATE wa_numbers SET {sets}, updated_at = now() WHERE id = $1",
                    number_id,
                    *[changes[c] for c in cols],
                )
                if label and label != cfg["label"]:
                    # keep chats, messages and in-progress bot conversations attached to the renamed number
                    for table, col in (("wa_conversations", "business_number_id"), ("wa_messages", "number_label"),
                                       ("wa_contacts", "number_label")):
                        await conn.execute(f"UPDATE {table} SET {col} = $1 WHERE {col} = $2", label, cfg["label"])
        await load_wa_numbers()
    return wa_public(find_number(number_id), public_base_url(request))


@api.delete("/wa/numbers/{number_id}")
async def delete_wa_number(number_id: str):
    cfg = find_number(number_id)
    async with db().acquire() as conn:
        async with conn.transaction():
            await conn.execute("DELETE FROM wa_numbers WHERE id = $1", number_id)
            await conn.execute("DELETE FROM wa_conversations WHERE business_number_id = $1", cfg["label"])
    await load_wa_numbers()  # chat history (wa_messages) is kept
    return {"deleted": 1}


@api.post("/wa/numbers/{number_id}/check")
async def check_wa_number(number_id: str, request: Request):
    cfg = find_number(number_id)
    if cfg["token"] is None:
        raise HTTPException(400, "The saved token can't be read any more. Edit the number and paste it again.")
    if cfg.get("provider") == "360dialog":
        url = number_webhook_url(public_base_url(request), cfg)
        await d360_set_webhook(cfg["token"], url)  # (re)points the webhook at Custom Label
        return {"ok": True, "display_phone_number": cfg["display"], "verified_name": "", "quality_rating": "",
                "message": "360dialog accepted the API key and now sends this number's messages to Custom Label."}
    info = await meta_check(cfg["phone_id"], cfg["token"])
    if not cfg["display"] and info.get("display_phone_number"):
        await db().execute(
            "UPDATE wa_numbers SET display = $2, updated_at = now() WHERE id = $1",
            number_id,
            info["display_phone_number"][:40],
        )
        await load_wa_numbers()
    return {
        "ok": True,
        "display_phone_number": info.get("display_phone_number", ""),
        "verified_name": info.get("verified_name", ""),
        "quality_rating": info.get("quality_rating", ""),
    }
