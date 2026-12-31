"""Photos, voice notes, videos, stickers and files in Chats: showing them and sending them."""
import re
from typing import Any, Dict

import httpx
from fastapi import File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from core import WA_ALL, db
from logins import api
from whatsapp import MEDIA_CACHE, SEND_TYPES, _api_error, _cache_media, fetch_media, send_payload, wa_upload
from chat_store import _thread, clean_recipient, ensure_reply_window, sending_number


@api.get("/inbox/media/{message_id}")
async def inbox_media(message_id: str):
    row = await db().fetchrow("SELECT number_label, media_id, media_mime, media_name FROM wa_messages WHERE id = $1", message_id)
    if not row or not row["media_id"]:
        raise HTTPException(404, "No file on this message.")
    cached = MEDIA_CACHE.get(row["media_id"])
    if row["media_id"].startswith("team:"):  # shared by the team inside the app: kept in the database
        f = await db().fetchrow("SELECT data, mime FROM team_files WHERE id = $1", row["media_id"][5:])
        if not f:
            raise HTTPException(410, "This file was removed.")
        data, mime = bytes(f["data"]), f["mime"]
    elif cached:
        data, mime = cached
        MEDIA_CACHE.move_to_end(row["media_id"])
    else:
        cfg = next((c for c in WA_ALL if c["logical_id"] == row["number_label"] and c["token"]), None)
        if not cfg:
            raise HTTPException(410, f"'{row['number_label']}' isn't in Settings any more, so its files can't be loaded.")
        data, mime = await fetch_media(cfg, row["media_id"])
        _cache_media(row["media_id"], data, mime)
    name = re.sub(r'[^A-Za-z0-9._ -]', "_", row["media_name"] or "") or f"whatsapp-{message_id[:8]}"
    return Response(
        content=data,
        media_type=row["media_mime"] or mime,
        headers={"Cache-Control": "private, max-age=86400", "Content-Disposition": f'inline; filename="{name}"'},
    )


@api.post("/inbox/send-media")
async def inbox_send_media(
    number_label: str = Form(...),
    to: str = Form(...),
    caption: str = Form(""),
    file: UploadFile = File(...),
):
    cfg = sending_number(number_label)
    to = clean_recipient(to)
    await ensure_reply_window(cfg, to)
    mime = (file.content_type or "").split(";")[0].strip().lower()
    if mime == "image/jpg":
        mime = "image/jpeg"
    if mime not in SEND_TYPES:
        raise HTTPException(
            400, "WhatsApp can't send this type of file. Send a JPG/PNG photo, an MP4 video, an audio file, or a PDF/Word/Excel file."
        )
    kind, limit_mb = SEND_TYPES[mime]
    data = await file.read(limit_mb * 1024 * 1024 + 1)
    if len(data) > limit_mb * 1024 * 1024:
        raise HTTPException(413, f"That file is too big. WhatsApp allows up to {limit_mb} MB for this type.")
    if not data:
        raise HTTPException(400, "The file is empty.")
    filename = re.sub(r"[\r\n\"]", "", file.filename or "file")[:200] or "file"
    caption = caption.strip()[:1024]
    media_id = await wa_upload(cfg, data, mime, filename)
    _cache_media(media_id, data, mime)
    content: Dict[str, Any] = {"id": media_id}
    if caption and kind != "audio":
        content["caption"] = caption
    if kind == "document":
        content["filename"] = filename
    try:
        resp = await send_payload(
            cfg, to, {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": kind, kind: content},
            kind=kind, text=caption if kind != "audio" else "", source="staff",
            media={"media_id": media_id, "media_mime": mime, "media_name": filename if kind == "document" else ""},
        )
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not reach WhatsApp: {e}")
    if resp.status_code >= 300:
        raise HTTPException(502, f"WhatsApp didn't accept the file: {_api_error(resp)}")
    return await _thread(cfg["logical_id"], to)
