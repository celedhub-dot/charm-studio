"""Saved contacts: numbers the bot never answers."""
import csv
import io
import re
from typing import List

from fastapi import File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from core import db, row_dict
from logins import api
from whatsapp import normalize_contact_phone


class SavedContactIn(BaseModel):
    phone: str = Field(..., min_length=6, max_length=40)
    name: str = Field("", max_length=120)


@api.get("/saved-contacts")
async def saved_contacts_list():
    rows = await db().fetch("SELECT phone, name, created_at FROM saved_contacts ORDER BY lower(name), phone")
    return [row_dict(r) for r in rows]


@api.post("/saved-contacts")
async def saved_contacts_add(payload: SavedContactIn):
    phone = normalize_contact_phone(payload.phone)
    if not phone:
        raise HTTPException(400, "Enter a phone number, e.g. 98765 43210 or +91 98765 43210.")
    await db().execute("INSERT INTO saved_contacts (phone, name) VALUES ($1,$2) ON CONFLICT (phone) DO UPDATE SET "
                       "name = CASE WHEN EXCLUDED.name <> '' THEN EXCLUDED.name ELSE saved_contacts.name END",
                       phone, payload.name.strip())
    await db().execute("UPDATE wa_contacts SET bot_due_at = NULL, bot_since = NULL, read_due_at = NULL WHERE customer_phone = $1", phone)
    return {"phone": phone, "name": payload.name.strip()}


@api.delete("/saved-contacts/{phone}")
async def saved_contacts_remove(phone: str):
    res = await db().execute("DELETE FROM saved_contacts WHERE phone = $1", normalize_contact_phone(phone) or phone)
    if res.endswith(" 0"):
        raise HTTPException(404, "That number isn't in saved contacts.")
    return {"removed": True}


def parse_contacts_file(text: str) -> List[tuple]:
    """(phone, name) pairs from a phone contacts export: vCard (.vcf) or CSV (e.g. Google Contacts)."""
    out: List[tuple] = []
    if "BEGIN:VCARD" in text.upper():
        for card in re.split(r"(?i)BEGIN:VCARD", text)[1:]:
            card = re.sub(r"\r?\n[ \t]", "", card)  # unfold long lines
            name = ""
            m = re.search(r"(?im)^FN[^:]*:(.*)$", card)
            if m:
                name = m.group(1).strip()
            for tel in re.findall(r"(?im)^(?:item\d+\.)?TEL[^:]*:(.*)$", card):
                phone = normalize_contact_phone(tel)
                if phone:
                    out.append((phone, name))
        return out
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return out
    header = [h.strip().lower() for h in rows[0]]
    name_cols = [i for i, h in enumerate(header) if h in ("name", "full name", "display name", "first name")]
    phone_cols = [i for i, h in enumerate(header) if "phone" in h and "type" not in h and "label" not in h or h in ("mobile", "number")]
    body = rows[1:] if phone_cols else rows
    for r in body:
        cells = phone_cols or range(len(r))
        name = " ".join(r[i].strip() for i in name_cols if i < len(r) and r[i].strip())
        for i in cells:
            if i < len(r):
                for part in re.split(r":::|;|/", r[i]):
                    phone = normalize_contact_phone(part)
                    if phone:
                        out.append((phone, name))
    return out


@api.post("/saved-contacts/import")
async def saved_contacts_import(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "That file is over 5 MB. Export only the contacts you need.")
    found = parse_contacts_file(raw.decode("utf-8-sig", errors="ignore"))
    unique = {}
    for phone, name in found:
        if phone not in unique or (name and not unique[phone]):
            unique[phone] = name
    if not unique:
        raise HTTPException(400, "No phone numbers found. Export your contacts as a .vcf (vCard) or .csv file.")
    before = await db().fetchval("SELECT count(*) FROM saved_contacts")
    async with db().acquire() as conn, conn.transaction():
        await conn.executemany(
            "INSERT INTO saved_contacts (phone, name) VALUES ($1,$2) ON CONFLICT (phone) DO UPDATE SET "
            "name = CASE WHEN saved_contacts.name = '' THEN EXCLUDED.name ELSE saved_contacts.name END",
            [(p, n[:120]) for p, n in unique.items()])
        await conn.execute("UPDATE wa_contacts SET bot_due_at = NULL, bot_since = NULL, read_due_at = NULL "
                           "WHERE customer_phone = ANY($1::text[])", list(unique))
    after = await db().fetchval("SELECT count(*) FROM saved_contacts")
    return {"numbers_in_file": len(unique), "added": after - before, "already_saved": len(unique) - (after - before)}
