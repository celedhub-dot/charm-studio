"""WhatsApp: calling Meta or 360dialog, sending messages and files, and keeping every message in its chat."""
import asyncio
import os
import re
import uuid
from collections import OrderedDict
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException, Request

from core import WA_ALL, WA_GRAPH_VERSION, WA_VERIFY_TOKEN, db, log, now_utc, one_platform, row_dict, said_before
from ai import ocr_text


D360_BASE = (os.environ.get("D360_BASE_URL", "").strip() or "https://waba-v2.360dialog.io").rstrip("/")
STATUS_ORDER = ["", "received", "sent", "delivered", "read", "failed"]


async def wa_post(cfg: Dict[str, Any], path: str, payload: Dict[str, Any]) -> httpx.Response:
    """POST to the number's provider. Meta Cloud API and 360dialog take the same message JSON."""
    if cfg.get("provider") == "360dialog":
        url, headers = f"{D360_BASE}/{path}", {"D360-API-KEY": cfg["token"] or ""}
    else:
        url = f"https://graph.facebook.com/{WA_GRAPH_VERSION}/{cfg['phone_id']}/{path}"
        headers = {"Authorization": f"Bearer {cfg['token']}"}
    if is_bsuid(payload.get("to") or ""):
        # Rule: a customer known only by their WhatsApp user ID (number hidden) is messaged with "recipient", not "to"
        payload = {**{k: v for k, v in payload.items() if k != "to"}, "recipient": payload["to"]}
    async with httpx.AsyncClient(timeout=20) as client:
        return await client.post(url, json=payload, headers=headers)


TOKEN_HELP = (
    " - the access token saved in Settings > WhatsApp numbers isn't allowed to send from this number. "
    "Make a new token for a system user with Full control of the WhatsApp account that holds this number, "
    "with the whatsapp_business_messaging and whatsapp_business_management permissions, then paste it there."
)


def is_token_error(err: Dict[str, Any]) -> bool:
    """Meta's codes for a bad, expired or under-permitted token (not for a problem with the message itself)."""
    try:
        code = int(err.get("code"))
    except (TypeError, ValueError):
        code = None
    text = str(err.get("message") or "").lower()
    return code in (0, 3, 10, 190) or (code is not None and 200 <= code < 300) or "authoriz" in text or "permission" in text


def _api_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return f"HTTP {resp.status_code}"
    if isinstance(data, dict):
        err = data.get("error") or (data.get("errors") or [{}])[0]
        if isinstance(err, dict):
            msg = str(err.get("message") or err.get("title") or err.get("details") or f"HTTP {resp.status_code}")
            if "error" in data:  # Meta's format (360dialog uses "errors")
                # Meta's code, sub-code and details pinpoint the cause; keep them so problems can be diagnosed
                extra = [f"code {err['code']}" if err.get("code") is not None else "",
                         f"subcode {err['error_subcode']}" if err.get("error_subcode") else ""]
                details = (err.get("error_data") or {}).get("details") if isinstance(err.get("error_data"), dict) else ""
                if details and details not in msg:
                    extra.append(str(details)[:200])
                if err.get("fbtrace_id"):
                    extra.append(f"trace {err['fbtrace_id']}")
                if any(extra):
                    msg += " (" + "; ".join(x for x in extra if x) + ")"
                if is_token_error(err):
                    msg += TOKEN_HELP
            return msg
    return f"HTTP {resp.status_code}"


PREVIEW_KIND = {"image": "Photo", "video": "Video", "audio": "Voice note", "document": "File", "sticker": "Sticker",
                "location": "Location", "template": "Template"}


def message_preview(direction: str, kind: str, body: str, media_name: str = "") -> str:
    """The one-line text the Chats list shows for a message: "You: ..." for ours, "[Photo] ..." for pictures."""
    shown = body if kind != "document" else (body or media_name)
    if kind in PREVIEW_KIND and kind != "template":
        shown = f"[{PREVIEW_KIND[kind]}] {shown or ''}".strip()
    return (("You: " if direction == "out" else "") + (shown or f"[{kind}]")).replace("\n", " ")[:120]


async def record_message(
    label: str,
    phone: str,
    direction: str,
    kind: str,
    body: str,
    wa_message_id: Optional[str],
    status: str,
    source: str,
    error: str = "",
    name: str = "",
    at: Optional[datetime] = None,
    media: Optional[Dict[str, str]] = None,
) -> Optional[Dict[str, Any]]:
    """Store one message and update the Chats list. Returns None for a duplicate WhatsApp message id."""
    at = at or now_utc()
    media = media or {}
    async with db().acquire() as conn, conn.transaction():  # the message and its chat row, or neither
        row = await conn.fetchrow(
            "INSERT INTO wa_messages (id, number_label, customer_phone, direction, kind, body, wa_message_id, "
            "status, source, error, created_at, media_id, media_mime, media_name) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) ON CONFLICT DO NOTHING RETURNING *",
            str(uuid.uuid4()), label, phone, direction, kind, body[:20000 if body.startswith("Order form") else 4096], wa_message_id, status, source, error[:300], at,
            media.get("media_id", ""), media.get("media_mime", ""), media.get("media_name", ""),
        )
        if not row:
            return None
        preview = message_preview(direction, kind, body, media.get("media_name", ""))
        await conn.execute(
            """
            INSERT INTO wa_contacts (number_label, customer_phone, name, last_preview, last_message_at, last_inbound_at,
                                     window_inbound_at, unread)
            VALUES ($1, $2, $3, $4, $5::timestamptz, CASE WHEN $6::boolean THEN $5::timestamptz END,
                    CASE WHEN $6::boolean THEN $5::timestamptz END, CASE WHEN $6::boolean THEN 1 ELSE 0 END)
            ON CONFLICT (number_label, customer_phone) DO UPDATE SET
                name = CASE WHEN EXCLUDED.name <> '' THEN EXCLUDED.name ELSE wa_contacts.name END,
                last_preview = CASE WHEN EXCLUDED.last_message_at >= wa_contacts.last_message_at
                                    THEN EXCLUDED.last_preview ELSE wa_contacts.last_preview END,
                last_message_at = GREATEST(wa_contacts.last_message_at, EXCLUDED.last_message_at),
                last_inbound_at = CASE WHEN $6::boolean
                                       THEN GREATEST(COALESCE(wa_contacts.last_inbound_at, EXCLUDED.last_message_at),
                                                     EXCLUDED.last_message_at)
                                       ELSE wa_contacts.last_inbound_at END,
                window_inbound_at = CASE WHEN $6::boolean
                                         THEN GREATEST(COALESCE(wa_contacts.window_inbound_at, EXCLUDED.last_message_at),
                                                       EXCLUDED.last_message_at)
                                         ELSE wa_contacts.window_inbound_at END,
                unread = CASE WHEN $6::boolean THEN wa_contacts.unread + 1 ELSE wa_contacts.unread END,
                archived = CASE WHEN $6::boolean THEN false ELSE wa_contacts.archived END
            """,
            label, phone, name, preview, at, direction == "in",
        )
    if direction == "out" and kind == "image" and source in ("staff", "phone_app") and media.get("media_id"):
        asyncio.create_task(read_staff_picture(label, phone, row["id"], media["media_id"]))
    return row_dict(row)


async def graph_call(cfg: Dict[str, Any], method: str, path: str, **kw: Any) -> httpx.Response:
    async with httpx.AsyncClient(timeout=30) as client:
        return await client.request(method, f"https://graph.facebook.com/{WA_GRAPH_VERSION}/{path}",
                                    headers={"Authorization": f"Bearer {cfg['token']}"}, **kw)


WA_TEXT_LIMIT = 4000  # WhatsApp refuses a text over 4096 letters


def text_parts(text: str, limit: int = WA_TEXT_LIMIT) -> List[str]:
    """A long reply (a bulk order's 50 names) as several messages, cut after a line, else between two names or words."""
    out = []
    while len(text) > limit:
        cut = next((at for at in (text.rfind(sep, limit // 2, limit) for sep in ("\n", " | ", " ")) if at > 0), limit)
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip(" |\n")
    return out + [text]


async def send_wa(cfg: Dict[str, Any], to: str, text: str, source: str = "bot") -> httpx.Response:
    if source == "bot":
        *first, text = text_parts(one_platform(text))
        for part in first:
            resp = await _send_text(cfg, to, part, source)
            if resp.status_code >= 300:
                return resp
    return await _send_text(cfg, to, text, source)


async def _send_text(cfg: Dict[str, Any], to: str, text: str, source: str) -> httpx.Response:
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "text", "text": {"body": text}}
    return await send_payload(cfg, to, body, kind="text", text=text, source=source)


async def send_payload(
    cfg: Dict[str, Any], to: str, body: Dict[str, Any], kind: str, text: str, source: str,
    media: Optional[Dict[str, str]] = None,
) -> httpx.Response:
    """Send one message and record it in Chats (as sent or failed)."""
    lines = {x.strip() for x in text[:4096].splitlines() if x.strip()}
    if source == "bot" and lines and lines <= said_before.get():
        return httpx.Response(200, json={})  # the customer has this answer already
    resp = await wa_post(cfg, "messages", body)
    wamid, error = None, ""
    if resp.status_code < 300:
        try:
            wamid = ((resp.json().get("messages") or [{}])[0]).get("id")
        except (ValueError, AttributeError):
            wamid = None
    else:
        error = _api_error(resp)
        log.warning("WhatsApp send failed (%s): %s", resp.status_code, resp.text[:500])
        if '"code":131047' in resp.text.replace(" ", ""):  # WhatsApp says its 24-hour window is closed: believe it
            await db().execute("UPDATE wa_contacts SET window_inbound_at = NULL WHERE number_label = $1 AND customer_phone = $2",
                               cfg["logical_id"], to)
            error = "The 24-hour reply window is closed on WhatsApp's side. Send a template instead."
    try:
        await record_message(cfg["logical_id"], to, "out", kind, text, wamid, "sent" if resp.status_code < 300 else "failed",
                             source, error, media=media)
    except Exception:  # noqa: BLE001
        log.exception("Could not record outgoing message")
    return resp


STAFF_PICTURE_NOTE = "\U0001F5BC Text on the shop's picture"


async def read_staff_picture(label: str, phone: str, row_id: str, media_id: str) -> None:
    """Rule: a picture staff send to a customer is read by OCR (only that picture, only its text); the text is kept with
    the message so the bot reads it with the chat and replies in line with it. Never for groups or saved contacts."""
    try:
        cfg = next((c for c in WA_ALL if c["logical_id"] == label), None)
        if not cfg or await bot_stays_out(phone):
            return
        data, mime = await fetch_media(cfg, media_id)
        if mime not in ("image/jpeg", "image/png", "image/webp") or len(data) > 4_500_000:
            return
        text = " ".join((await ocr_text(data)).split())[:380]
        await db().execute("UPDATE wa_messages SET ai_note=$2 WHERE id=$1",
                           row_id, f"{STAFF_PICTURE_NOTE}: {text}" if text else f"{STAFF_PICTURE_NOTE} (no text)")
    except Exception:  # noqa: BLE001
        log.exception("Could not read the staff picture %s", row_id)


def normalize_contact_phone(raw: str) -> str:
    """A phone number as WhatsApp sends it: digits with country code (Indian 10-digit numbers get 91)."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "6789":
        digits = "91" + digits
    return digits if 8 <= len(digits) <= 15 else ""


async def is_saved_contact(phone: str) -> bool:
    """Saved contacts (team, family, suppliers...): the bot never replies to them or reads their chats."""
    return bool(phone) and bool(await db().fetchval("SELECT 1 FROM saved_contacts WHERE phone = $1", phone))


# WhatsApp user ID (BSUID) of a customer who hides their number behind a username: "CA.896149593580927"
BSUID_RE = re.compile(r"[A-Z]{2}\.[A-Za-z0-9.]{1,140}")


def is_bsuid(key: str) -> bool:
    return bool(BSUID_RE.fullmatch(key or ""))


GROUP_PREFIX = "g-"  # group chats (imported from the phone app) are keyed "g-<group id>", never a phone number


def is_group_chat(phone: str) -> bool:
    return (phone or "").startswith(GROUP_PREFIX)


async def bot_stays_out(phone: str) -> bool:
    """Groups and saved contacts: the bot never replies there and never reads those chats."""
    return is_group_chat(phone) or await is_saved_contact(phone)


def all_verify_tokens() -> set:
    tokens = {c["verify"] for c in WA_ALL if c.get("verify")}
    if WA_VERIFY_TOKEN:
        tokens.add(WA_VERIFY_TOKEN)
    return tokens


def public_base_url(request: Request) -> str:
    override = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if override:
        return override
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


MEDIA_KINDS = ("image", "video", "audio", "document", "sticker")
MEDIA_MAX_FETCH = 25 * 1024 * 1024
MEDIA_CACHE: "OrderedDict[str, tuple]" = OrderedDict()  # media id -> (bytes, mime); small in-memory cache
MEDIA_CACHE_LIMIT = 40 * 1024 * 1024

# What staff can send, by type: (WhatsApp message type, size limit). WhatsApp's own limits, capped at 16 MB.
SEND_TYPES = {
    "image/jpeg": ("image", 5), "image/png": ("image", 5),
    "video/mp4": ("video", 16), "video/3gpp": ("video", 16),
    "audio/aac": ("audio", 16), "audio/mp4": ("audio", 16), "audio/mpeg": ("audio", 16),
    "audio/amr": ("audio", 16), "audio/ogg": ("audio", 16),
    "application/pdf": ("document", 16), "text/plain": ("document", 16),
    "application/msword": ("document", 16), "application/vnd.ms-excel": ("document", 16),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ("document", 16),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ("document", 16),
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ("document", 16),
}


def message_media(msg: Dict[str, Any]) -> Dict[str, str]:
    """The media fields of an incoming/echoed message, or empty strings."""
    t = msg.get("type")
    if t not in MEDIA_KINDS:
        return {"media_id": "", "media_mime": "", "media_name": ""}
    m = msg.get(t) or {}
    return {
        "media_id": str(m.get("id") or ""),
        "media_mime": str(m.get("mime_type") or "").split(";")[0].strip(),
        "media_name": str(m.get("filename") or "")[:200],
    }


def _cache_media(media_id: str, data: bytes, mime: str) -> None:
    MEDIA_CACHE[media_id] = (data, mime)
    MEDIA_CACHE.move_to_end(media_id)
    while sum(len(v[0]) for v in MEDIA_CACHE.values()) > MEDIA_CACHE_LIMIT and len(MEDIA_CACHE) > 1:
        MEDIA_CACHE.popitem(last=False)


async def fetch_media(cfg: Dict[str, Any], media_id: str) -> tuple:
    """Download a media file from WhatsApp. Returns (bytes, mime). Raises HTTPException."""
    d360 = cfg.get("provider") == "360dialog"
    headers = {"D360-API-KEY": cfg["token"] or ""} if d360 else {"Authorization": f"Bearer {cfg['token']}"}
    info_url = f"{D360_BASE}/{media_id}" if d360 else f"https://graph.facebook.com/{WA_GRAPH_VERSION}/{media_id}"
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            info = await client.get(info_url, headers=headers)
            if info.status_code in (400, 404):
                raise HTTPException(410, "WhatsApp no longer has this file (files are kept for about 30 days).")
            if info.status_code >= 300:
                raise HTTPException(502, f"WhatsApp didn't give the file: {_api_error(info)}")
            meta = info.json()
            url = str(meta.get("url") or "")
            if not url:
                raise HTTPException(410, "WhatsApp no longer has this file.")
            if d360:  # 360dialog proxies Meta's media host
                url = re.sub(r"^https://lookaside\.fbsbx\.com", D360_BASE, url)
            if int(meta.get("file_size") or 0) > MEDIA_MAX_FETCH:
                raise HTTPException(413, "This file is too big to show here.")
            resp = await client.get(url, headers=headers)
    except httpx.HTTPError:
        raise HTTPException(502, "Couldn't reach WhatsApp to get the file. Try again.")
    if resp.status_code >= 300:
        raise HTTPException(410 if resp.status_code == 404 else 502, "WhatsApp didn't give the file.")
    mime = str(meta.get("mime_type") or resp.headers.get("content-type") or "application/octet-stream").split(";")[0]
    return resp.content, mime


async def wa_upload(cfg: Dict[str, Any], data: bytes, mime: str, filename: str) -> str:
    """Upload a file to WhatsApp for sending. Returns the media id. Raises HTTPException."""
    d360 = cfg.get("provider") == "360dialog"
    if d360:
        url, headers = f"{D360_BASE}/media", {"D360-API-KEY": cfg["token"] or ""}
    else:
        url = f"https://graph.facebook.com/{WA_GRAPH_VERSION}/{cfg['phone_id']}/media"
        headers = {"Authorization": f"Bearer {cfg['token']}"}
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(url, headers=headers, data={"messaging_product": "whatsapp", "type": mime},
                                     files={"file": (filename, data, mime)})
    except httpx.HTTPError:
        raise HTTPException(502, "Couldn't reach WhatsApp to upload the file. Try again.")
    if resp.status_code >= 300:
        raise HTTPException(502, f"WhatsApp didn't accept the file: {_api_error(resp)}")
    try:
        body = resp.json()
    except ValueError:
        body = {}
    media_id = body.get("id") or ((body.get("media") or [{}])[0] or {}).get("id")
    if not media_id:
        raise HTTPException(502, "WhatsApp didn't return an id for the uploaded file.")
    return str(media_id)
