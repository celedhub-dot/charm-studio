"""The team's own posts in a group chat: they stay in the app and are never sent on WhatsApp."""
import re
import uuid
from typing import Dict, Optional

from fastapi import File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from core import db
from logins import api, current_user, user_display
from whatsapp import is_group_chat
from chat_store import _thread


TEAM_FILE_MAX = 10 * 1024 * 1024


class TeamPostIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4096)


async def _team_record(label: str, phone: str, kind: str, body: str, media: Optional[Dict[str, str]] = None) -> None:
    if not is_group_chat(phone):
        raise HTTPException(400, "Team posts are for group chats.")
    if not await db().fetchval("SELECT 1 FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2", label, phone):
        raise HTTPException(404, "No such group.")
    media = media or {}
    name = user_display()
    await db().execute(
        "INSERT INTO wa_messages (id, number_label, customer_phone, direction, kind, body, status, source, error, created_at, "
        "sender, team_user, media_id, media_mime, media_name) VALUES ($1,$2,$3,'out',$4,$5,'team','team','',now(),$6,$7,$8,$9,$10)",
        str(uuid.uuid4()), label, phone, kind, body[:4096], name, current_user.get(),
        media.get("media_id", ""), media.get("media_mime", ""), media.get("media_name", ""))
    shown = body or media.get("media_name", "") or kind
    preview = f"{name}: " + (f"[{kind.capitalize()}] " if kind != "text" else "") + shown.replace("\n", " ")
    await db().execute("UPDATE wa_contacts SET last_preview=$3, last_message_at=now() WHERE number_label=$1 AND customer_phone=$2",
                       label, phone, preview[:120])
    await db().execute(
        "INSERT INTO team_reads (username, number_label, customer_phone, read_at) VALUES ($1,$2,$3,now()) "
        "ON CONFLICT (username, number_label, customer_phone) DO UPDATE SET read_at = now()", current_user.get(), label, phone)


@api.post("/team/{label}/{phone}/post")
async def team_post(label: str, phone: str, payload: TeamPostIn):
    """A team message inside a group chat: stays in Custom Label, never sent on WhatsApp."""
    await _team_record(label, phone, "text", payload.text.strip())
    return await _thread(label, phone)


@api.post("/team/{label}/{phone}/file")
async def team_file(label: str, phone: str, caption: str = Form(""), file: UploadFile = File(...)):
    """A file shared with the team inside a group chat (stored in the database, up to 10 MB)."""
    data = await file.read(TEAM_FILE_MAX + 1)
    if not data:
        raise HTTPException(400, "The file is empty.")
    if len(data) > TEAM_FILE_MAX:
        raise HTTPException(413, "That file is too big. Team files can be up to 10 MB.")
    mime = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()
    kind = "image" if mime.startswith("image/") else "video" if mime.startswith("video/") else "audio" if mime.startswith("audio/") else "document"
    fname = re.sub(r"[\r\n\\/]+", "_", file.filename or "file")[:120]
    fid = uuid.uuid4().hex
    await db().execute("INSERT INTO team_files (id, data, mime, name, size) VALUES ($1,$2,$3,$4,$5)", fid, data, mime, fname, len(data))
    await _team_record(label, phone, kind, caption.strip()[:1024], {"media_id": f"team:{fid}", "media_mime": mime, "media_name": fname})
    return await _thread(label, phone)
