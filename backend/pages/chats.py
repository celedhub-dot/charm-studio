"""Chats: the list, one chat with its orders, its switches (bot, important, bulk ...), and sending a message."""
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field

from core import FUZZY_MIN, WA_ALL, db, fuzzy_score, fuzzy_text
from logins import api, current_user, permitted
from order_ids import id_prefix, id_text_regex, norm_id
from ai import ai_ready
from whatsapp import MEDIA_CACHE, _api_error, bot_stays_out, is_group_chat, message_preview, send_wa
from orders import save_buyer_name
from customer_list import bulk_chats
from pieces import KEEP, KEEP_NOTES
from bot.team import BULK_WORDS_RE
from bot.screenshots import read_screenshot, save_extracted_order, screenshot_note
from bot.reading import read_order_details
from chat_store import (
    _thread, clean_recipient, conversation_public, ensure_reply_window, late_reply_template_name, reply_window_open,
    sending_number,
)
from templates import send_late_reply


class InboxSendIn(BaseModel):
    number_label: str
    to: str
    text: str = Field(..., min_length=1, max_length=4096)


@api.get("/inbox/conversations")
async def inbox_conversations(
    q: Optional[str] = None, number: Optional[str] = None, limit: int = 60, archived: bool = False, unread: bool = False,
    important: bool = False, booking: bool = False,
):
    conds: List[str] = []
    args: List[Any] = []
    ranking = ""  # a typo-tolerant search puts direct matches first
    if important:  # the Important page: every marked chat, archived or not
        conds.append("c.important_at IS NOT NULL")
    elif booking:  # the Required Order Booking page, the same way
        conds.append("c.booking_at IS NOT NULL")
    elif not (q and q.strip()):  # searching looks through archived chats too
        conds.append("c.archived" if archived else "NOT c.archived")
    if number:
        args.append(number)
        conds.append(f"c.number_label = ${len(args)}")
    if q and q.strip():
        query = q.strip()
        args.append("%" + re.sub(r"([\\%_])", r"\\\1", query) + "%")
        i = len(args)
        # Orders and messages are each looked through once and the chats picked from the hits, never chat by chat (that
        # reads every chat's messages). ai_note <> '' lets the small index on the bot's notes be used.
        orders_with = [f"o.order_id ILIKE ${i} OR o.product_name ILIKE ${i} OR o.charm ILIKE ${i} OR o.buyer_name ILIKE ${i}"]
        body_with, note_with = [f"m.body ILIKE ${i}"], [f"m.ai_note ILIKE ${i}"]
        cond = f"(c.name ILIKE ${i} OR c.last_preview ILIKE ${i} OR c.customer_phone ILIKE ${i}"
        digits = re.sub(r"\D", "", query)
        if len(digits) >= 4:
            args.append(f"%{digits}%")
            cond += f" OR c.customer_phone LIKE ${len(args)}"
        wanted = norm_id(query)
        if len(wanted) >= 6 and re.search(r"\d{6}", wanted):
            args.append(f"%{wanted}%")
            orders_with.append(f"regexp_replace(upper(o.order_id), '[^A-Z0-9]', '', 'g') LIKE ${len(args)}")
        if id_prefix(query):  # Rule: the first 8 digits of an order ID find it in orders and in the chat's messages
            args.append(id_prefix(query) + "%")
            orders_with.append(f"regexp_replace(o.order_id, '[^0-9]', '', 'g') LIKE ${len(args)}")
            args.append(id_text_regex(id_prefix(query)))
            note_with.append(f"m.ai_note ~ ${len(args)}")
            # The index on every message's digits finds the few that can hold it; the one on the text alone gave 16,000
            # messages to read for one ID (2 Jan 2027).
            args.append(f"%{id_prefix(query)}%")
            body_with.append(f"(m.body ~ '[0-9]' AND regexp_replace(m.body, '[^0-9]', '', 'g') LIKE ${len(args)} AND m.body ~ ${len(args) - 1})")
        if fuzzy_text(query):  # Rule: a name with a typo finds the chat (profile name, or the name / buyer on its orders)
            args.append(fuzzy_text(query))
            f = f"${len(args)}"
            fuzzy_order = f"{fuzzy_score(f, ['c.name'])}"
            cond += f" OR {fuzzy_score(f, ['c.name'])} >= {FUZZY_MIN}"
            orders_with.append(f"{fuzzy_score(f, ['o.product_name', 'o.buyer_name'])} >= {FUZZY_MIN}")
            ranking = (f"(c.name ILIKE ${i} OR c.last_preview ILIKE ${i} OR c.customer_phone ILIKE ${i}) DESC, "
                       f"round({fuzzy_order}::numeric, 1) DESC, ")
        cond += f" OR c.customer_phone IN (SELECT o.customer_phone FROM orders o WHERE o.customer_phone <> '' AND ({' OR '.join(orders_with)}))"
        in_messages = (" OR ".join(body_with), f"m.ai_note <> '' AND ({' OR '.join(note_with)})")
        for found in in_messages if len(query) > 2 else ():  # 1 or 2 letters are in nearly every message, and no index finds them
            cond += f" OR (c.number_label, c.customer_phone) IN (SELECT m.number_label, m.customer_phone FROM wa_messages m WHERE {found})"
        conds.append(cond + ")")
    args.append(current_user.get())
    me = len(args)
    if unread:
        conds.append(f"(c.unread > 0 OR {TEAM_UNREAD_SQL.format(me=me)} > 0)")
    args.append(max(1, min(limit, 1000)))
    # Important and Required Order Booking: newest message first, pins don't count there
    pins = "" if important or booking else "(c.pinned_at IS NOT NULL AND NOT c.archived) DESC, c.pinned_at DESC NULLS LAST, "
    rows = await db().fetch(
        f"""SELECT c.*, EXISTS (SELECT 1 FROM saved_contacts s WHERE s.phone = c.customer_phone) AS saved_contact, (SELECT count(*) FROM orders o WHERE o.customer_phone = c.customer_phone
                          AND c.customer_phone <> '') AS order_count, {TEAM_UNREAD_SQL.format(me=me)} AS team_unread
            FROM wa_contacts c {"WHERE " + " AND ".join(conds) if conds else ""}
            ORDER BY {ranking}{pins}c.last_message_at DESC LIMIT ${len(args)}""",
        *args,
    )
    bulk = await bulk_chats()
    return [{**conversation_public(r), "bulk": bulk.get((r["number_label"], r["customer_phone"]), "")} for r in rows]


TEAM_UNREAD_SQL = """(CASE WHEN c.chat_kind = 'group' THEN (SELECT count(*) FROM wa_messages tm
    WHERE tm.number_label = c.number_label AND tm.customer_phone = c.customer_phone AND tm.source = 'team'
      AND tm.team_user <> ${me} AND tm.created_at > coalesce((SELECT tr.read_at FROM team_reads tr WHERE tr.username = ${me}
      AND tr.number_label = c.number_label AND tr.customer_phone = c.customer_phone), '-infinity'::timestamptz)) ELSE 0 END)"""


@api.get("/inbox/unread")
async def inbox_unread(number: str = "", archived: bool = False, important: bool = False, booking: bool = False):
    """Unread counts. shown: the messages behind the list's Unread filter (this number; archived or not, or the Important
    or Required Order Booking page). booking: the chats waiting on that page, read or not."""
    # all in one query: each trip to the database takes longer than the counting
    row = await db().fetchrow(
        f"SELECT (SELECT COALESCE(sum(c.unread + {TEAM_UNREAD_SQL.format(me=1)}), 0) FROM wa_contacts c "
        "WHERE (c.unread > 0 OR c.chat_kind = 'group') AND (CASE WHEN $4 THEN c.important_at IS NOT NULL WHEN $5 THEN c.booking_at IS NOT NULL ELSE c.archived = $2 END) "
        "AND ($3 = '' OR c.number_label = $3)) AS shown, extra.*, totals.* FROM "
        "(SELECT COALESCE(sum(t.team) FILTER (WHERE t.chat_kind = 'group'), 0) AS team, "
        "COALESCE(sum(t.unread + t.team) FILTER (WHERE t.important_at IS NOT NULL), 0) AS important "
        f"FROM (SELECT c.chat_kind, c.unread, c.important_at, {TEAM_UNREAD_SQL.format(me=1)} AS team FROM wa_contacts c "
        "WHERE (c.chat_kind = 'group' OR c.important_at IS NOT NULL) AND NOT c.muted) t) extra, "
        "(SELECT COALESCE(sum(unread) FILTER (WHERE NOT muted), 0) AS unread, "  # muted chats don't add to the count
        "count(*) FILTER (WHERE archived) AS archived, count(*) FILTER (WHERE booking_at IS NOT NULL) AS booking, "
        "COALESCE(sum(unread) FILTER (WHERE NOT muted AND (inquiry_status IN ('open','in_progress') OR unanswered <> '')), 0) AS staff_unread, "
        "COALESCE(sum(unread) FILTER (WHERE archived AND NOT muted), 0) AS archived_unread FROM wa_contacts) totals",
        current_user.get(), archived, number, important, booking)
    return {"unread": int(row["unread"]), "archived": int(row["archived"]), "archived_unread": int(row["archived_unread"]),
            "shown": int(row["shown"]), "team_unread": int(row["team"]), "staff_unread": int(row["staff_unread"]),
            "important_unread": int(row["important"]), "booking": int(row["booking"])}


@api.get("/inbox/alerts")
async def inbox_alerts():
    """Owner (20 Dec 2026): the side popup. One alert per chat with an unread customer message from the last 24 hours
    that is on an Important chat or speaks of a bulk order; muted chats give none. Reading the chat ends it."""
    rows = await db().fetch(
        """SELECT m.id, c.number_label, c.customer_phone, c.name, m.kind, m.body, m.created_at,
                  c.important_at IS NOT NULL AS important
           FROM wa_contacts c CROSS JOIN LATERAL (
               SELECT id, kind, body, created_at FROM wa_messages
               WHERE number_label = c.number_label AND customer_phone = c.customer_phone AND direction = 'in'
               ORDER BY created_at DESC LIMIT LEAST(c.unread, 50)) m
           WHERE c.unread > 0 AND NOT c.muted AND c.last_inbound_at > now() - interval '24 hours'
             AND m.created_at > now() - interval '24 hours'
           ORDER BY m.created_at DESC""")
    found: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in rows:  # newest first: a bulk message is shown ahead of a later "ok" in the same chat
        bulk = bool(BULK_WORDS_RE.search(r["body"] or ""))
        key = (r["number_label"], r["customer_phone"])
        if not (bulk or r["important"]) or (key in found and (found[key]["bulk"] or not bulk)):
            continue
        found[key] = {"id": r["id"], "number_label": key[0], "customer_phone": key[1], "name": r["name"], "bulk": bulk,
                      "important": r["important"], "text": (r["body"] or f"[{r['kind']}]")[:200], "at": r["created_at"].isoformat()}
    return sorted(found.values(), key=lambda a: a["at"], reverse=True)


@api.get("/inbox/history-labels")
async def inbox_history_labels():
    """Names of chats that aren't connected to a WhatsApp number (imported history), for the number filters."""
    known = [c["logical_id"] for c in WA_ALL]
    return [r["number_label"] for r in await db().fetch(
        "SELECT DISTINCT number_label FROM wa_contacts WHERE number_label <> ALL($1::text[]) ORDER BY 1", known)]


@api.get("/inbox/conversations/{label}/{phone}")
async def inbox_thread(label: str, phone: str):
    data = await _thread(label, phone)
    if is_group_chat(phone):
        await db().execute(
            "INSERT INTO team_reads (username, number_label, customer_phone, read_at) VALUES ($1,$2,$3,now()) "
            "ON CONFLICT (username, number_label, customer_phone) DO UPDATE SET read_at = now()",
            current_user.get(), label, phone)
    await db().execute("UPDATE wa_contacts SET unread = 0 WHERE number_label = $1 AND customer_phone = $2", label, phone)
    data["contact"]["unread"] = 0
    return data


@api.post("/inbox/conversations/{label}/{phone}/read-orders")
async def inbox_read_orders(label: str, phone: str):
    """Read the customer's recent messages again and save any order details found."""
    await _thread(label, phone)  # 404 if unknown
    # the button reads further back than the automatic read: the last 14 days, up to 80 messages
    result = await read_order_details(label, phone, days=14, limit=80)
    saved = await db().fetchval("SELECT count(*) FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%'",
                                label, phone)
    return {**result, "ai_ready": ai_ready(), "days": 14, "saved_total": saved}


PENDING_FIELDS = ("product_name", "charm", "colour", "quantity", "notes")


class PendingIn(BaseModel):
    product_name: str = Field("", max_length=KEEP["product_name"])
    charm: str = Field("", max_length=KEEP["charm"])
    colour: str = Field("", max_length=KEEP["colour"])
    quantity: str = Field("", max_length=20)
    notes: str = Field("", max_length=KEEP_NOTES)


async def _pending(label: str, phone: str) -> List[Dict[str, Any]]:
    await _thread(label, phone)  # 404 if unknown
    items = await db().fetchval("SELECT pending_details FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2", label, phone)
    return list(items or [])


@api.put("/inbox/conversations/{label}/{phone}/pending/{index}")
async def inbox_edit_pending(label: str, phone: str, index: int, body: PendingIn):
    """Fix details the bot collected without an Order ID ("Pending order ID" in the chat's order details)."""
    items = await _pending(label, phone)
    if not 0 <= index < len(items):
        raise HTTPException(404, "That pending entry is gone: refresh the chat")
    items[index] = {**items[index], **{k: getattr(body, k).strip() for k in PENDING_FIELDS}}
    await db().execute("UPDATE wa_contacts SET pending_details=$3 WHERE number_label=$1 AND customer_phone=$2", label, phone, items)
    return {"pending_orders": items}


@api.delete("/inbox/conversations/{label}/{phone}/pending/{index}")
async def inbox_drop_pending(label: str, phone: str, index: int):
    """Drop a pending entry: it was saved as an order with its Order ID, or it isn't an order."""
    items = await _pending(label, phone)
    if not 0 <= index < len(items):
        raise HTTPException(404, "That pending entry is gone: refresh the chat")
    items.pop(index)
    await db().execute("UPDATE wa_contacts SET pending_details=$3 WHERE number_label=$1 AND customer_phone=$2", label, phone, items)
    return {"pending_orders": items}


class ChatStateIn(BaseModel):
    pinned: Optional[bool] = None
    muted: Optional[bool] = None
    archived: Optional[bool] = None
    unread: Optional[bool] = None  # true = mark as unread, false = mark as read
    saved: Optional[bool] = None  # true = saved contact (bot never replies or reads), on every number
    important: Optional[bool] = None  # true = on the Important Chat/Order page; false also drops its note
    important_note: Optional[str] = Field(None, max_length=300)  # team only, never sent to the customer
    booking: Optional[bool] = None  # true = on the Required Order Booking page


@api.patch("/inbox/conversations/{label}/{phone}")
async def inbox_chat_state(label: str, phone: str, payload: ChatStateIn):
    """Pin, mute, archive, mark as Important or for order booking, or mark a chat read/unread (shared by the whole team)."""
    if payload.saved is not None and not permitted("show:set-saved"):  # it stops the bot: goes with the Saved contacts page
        raise HTTPException(403, "Saved contacts are switched off for your login.")
    sets: List[str] = []
    args: List[Any] = [label, phone]
    if payload.pinned is not None:
        sets.append("pinned_at = now()" if payload.pinned else "pinned_at = NULL")
    if payload.muted is not None:
        sets.append(f"muted = {'true' if payload.muted else 'false'}")
    if payload.archived is not None:
        sets.append(f"archived = {'true' if payload.archived else 'false'}")
        if payload.archived and payload.pinned is None:
            sets.append("pinned_at = NULL")  # archiving unpins, like on a phone
    if payload.important is not None:
        sets.append("important_at = COALESCE(important_at, now())" if payload.important else "important_at = NULL")
        if not payload.important:
            sets.append("important_note = ''")
    if payload.important_note is not None and payload.important is not False:
        args.append(payload.important_note.strip())  # a note only stays on a chat that is marked
        sets.append("important_note = " + (f"${len(args)}::text" if payload.important
                                           else f"CASE WHEN important_at IS NULL THEN '' ELSE ${len(args)}::text END"))
    if payload.booking is not None:
        sets.append("booking_at = COALESCE(booking_at, now())" if payload.booking else "booking_at = NULL")
    if payload.unread is not None:
        sets.append("unread = GREATEST(unread, 1)" if payload.unread else "unread = 0")
    if payload.saved is not None:
        if is_group_chat(phone):
            raise HTTPException(400, "A group can't be a saved contact. The bot already stays out of groups.")
        exists = await db().fetchval("SELECT name FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2", label, phone)
        if exists is None:
            raise HTTPException(404, "No chat with this customer on that number.")
        if payload.saved:
            await db().execute("INSERT INTO saved_contacts (phone, name) VALUES ($1,$2) ON CONFLICT (phone) DO NOTHING",
                               phone, exists or "")
            await db().execute("UPDATE wa_contacts SET bot_due_at = NULL, bot_since = NULL, read_due_at = NULL "
                               "WHERE customer_phone = $1", phone)  # cancel anything already waiting
        else:
            await db().execute("DELETE FROM saved_contacts WHERE phone = $1", phone)
        sets.append("number_label = number_label")  # nothing else to change on the chat row itself
    if not sets:
        raise HTTPException(400, "Nothing to change.")
    row = await db().fetchrow(
        f"UPDATE wa_contacts c SET {', '.join(sets)} WHERE number_label = $1 AND customer_phone = $2 "
        "RETURNING c.*, EXISTS (SELECT 1 FROM saved_contacts s WHERE s.phone = c.customer_phone) AS saved_contact, (SELECT count(*) FROM orders o WHERE o.customer_phone = c.customer_phone "
        "AND c.customer_phone <> '') AS order_count",
        *args,
    )
    if not row:
        raise HTTPException(404, "No chat with this customer on that number.")
    return conversation_public(row)


class BotPauseIn(BaseModel):
    paused: bool


@api.post("/inbox/conversations/{label}/{phone}/bot-pause")
async def inbox_bot_pause(label: str, phone: str, payload: BotPauseIn):
    """Pause the bot in one chat while staff handle it (until someone resumes it). Screenshots are still read."""
    if payload.paused:
        row = await db().fetchrow(
            "UPDATE wa_contacts c SET bot_paused_at = now(), bot_paused_by = $3, bot_due_at = NULL, bot_since = NULL "
            "WHERE number_label = $1 AND customer_phone = $2 RETURNING c.*, false AS saved_contact, 0 AS order_count",
            label, phone, current_user.get())
    else:
        row = await db().fetchrow(
            "UPDATE wa_contacts c SET bot_paused_at = NULL, bot_paused_by = '' "
            "WHERE number_label = $1 AND customer_phone = $2 RETURNING c.*, false AS saved_contact, 0 AS order_count",
            label, phone)
    if not row:
        raise HTTPException(404, "No chat with this customer on that number.")
    return {"bot_paused_at": row["bot_paused_at"].isoformat() if row["bot_paused_at"] else None,
            "bot_paused_by": row["bot_paused_by"]}


@api.post("/inbox/messages/{mid}/reread")
async def reread_image(mid: str):
    """Read one chat photo again (free OCR first, then Haiku), e.g. after the customer sent a clearer screenshot or
    the first reading missed. An Order ID found is saved for the chat like a fresh screenshot (never overwriting)."""
    row = await db().fetchrow("SELECT id, number_label, customer_phone, kind, media_id, direction FROM wa_messages WHERE id=$1", mid)
    if not row:
        raise HTTPException(404, "Message not found")
    if row["kind"] != "image" or not row["media_id"]:
        raise HTTPException(400, "Only photos can be read.")
    cfg = next((c for c in WA_ALL if c["logical_id"] == row["number_label"]), None)
    if not cfg and not row["media_id"].startswith("team:"):  # a photo kept in the app needs no connected number
        raise HTTPException(400, "This WhatsApp number isn't in Settings any more.")
    got = await read_screenshot(cfg, row["media_id"])
    note = screenshot_note(got)
    await db().execute("UPDATE wa_messages SET ai_note=$2, name_read=true WHERE id=$1", row["id"], note[:400])
    saved = already = False
    if got and got.get("order_id") and row["direction"] == "in" and not await bot_stays_out(row["customer_phone"]):
        already = bool(await db().fetchval(
            "SELECT 1 FROM orders WHERE customer_phone=$1 AND regexp_replace(upper(regexp_replace(order_id,'[^A-Za-z0-9]','','g')),'^OD(?=[0-9])','')=$2 LIMIT 1",
            row["customer_phone"], norm_id(got["order_id"])))
        if not already:
            await save_extracted_order(row["number_label"], row["customer_phone"],
                                       {"order_id": got["order_id"], "quantity": got.get("quantity", ""), "source": "screenshot"})
            saved = True
        await save_buyer_name(row["customer_phone"], got["order_id"], got.get("customer_name", ""))
    return {"ai_note": note, "order_id": (got or {}).get("order_id", ""), "product": (got or {}).get("product", ""),
            "saved": saved, "already_saved": already}


@api.post("/inbox/conversations/{label}/{phone}/clear")
async def inbox_clear_chat(label: str, phone: str):
    """Remove the chat's messages but keep the chat (and its 24-hour reply window). Orders are kept."""
    async with db().acquire() as conn:
        async with conn.transaction():
            exists = await conn.fetchval(
                "UPDATE wa_contacts SET last_preview = '', unread = 0 WHERE number_label = $1 AND customer_phone = $2 "
                "RETURNING 1", label, phone,
            )
            if not exists:
                raise HTTPException(404, "No chat with this customer on that number.")
            media = await conn.fetch(
                "DELETE FROM wa_messages WHERE number_label = $1 AND customer_phone = $2 RETURNING media_id",
                label, phone,
            )
    for row in media:
        MEDIA_CACHE.pop(row["media_id"], None)
    return {"cleared": len(media)}


@api.delete("/inbox/conversations/{label}/{phone}")
async def inbox_delete_chat(label: str, phone: str):
    """Delete a chat for good: its messages, the Chats list row and any half-finished bot questions.
    Orders saved from the chat are kept. The customer's own WhatsApp is not affected."""
    async with db().acquire() as conn:
        async with conn.transaction():
            media = await conn.fetch(
                "DELETE FROM wa_messages WHERE number_label = $1 AND customer_phone = $2 RETURNING media_id",
                label, phone,
            )
            contact = await conn.execute(
                "DELETE FROM wa_contacts WHERE number_label = $1 AND customer_phone = $2", label, phone
            )
            await conn.execute(
                "DELETE FROM wa_conversations WHERE business_number_id = $1 AND customer_phone = $2", label, phone
            )
    if contact.endswith(" 0") and not media:
        raise HTTPException(404, "No chat with this customer on that number.")
    for row in media:
        MEDIA_CACHE.pop(row["media_id"], None)
    return {"deleted": True, "messages": len(media)}


class ChatKeys(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=1, max_length=64)


class DeleteChats(BaseModel):
    chats: List[ChatKeys] = Field(min_length=1, max_length=500)


class DeleteMessages(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=1, max_length=64)
    ids: List[str] = Field(min_length=1, max_length=1000)


@api.post("/inbox/conversations/delete")
async def inbox_delete_chats(payload: DeleteChats):
    """Owner only: delete several chats for good, as the chat menu's Delete chat does for one. Orders are kept."""
    deleted = messages = 0
    for c in {(c.label, c.phone): c for c in payload.chats}.values():
        try:
            r = await inbox_delete_chat(c.label, c.phone)
        except HTTPException:
            continue  # already gone
        deleted, messages = deleted + 1, messages + r["messages"]
    return {"deleted": deleted, "messages": messages}


@api.post("/inbox/messages/delete")
async def inbox_delete_messages(payload: DeleteMessages):
    """Owner only: delete chosen messages of one chat from Custom Label (never from the customer's WhatsApp).
    Orders saved from them are kept; the Chats list then shows the newest message that's left."""
    async with db().acquire() as conn:
        async with conn.transaction():
            gone = await conn.fetch(
                "DELETE FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND id = ANY($3::text[]) RETURNING media_id",
                payload.label, payload.phone, list(dict.fromkeys(payload.ids)))
            last = await conn.fetchrow(
                "SELECT direction, kind, body, media_name, created_at FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 "
                "ORDER BY created_at DESC, seq DESC LIMIT 1", payload.label, payload.phone)
            await conn.execute(
                "UPDATE wa_contacts SET last_preview=$3, unread=LEAST(unread, $4) WHERE number_label=$1 AND customer_phone=$2",
                payload.label, payload.phone,
                message_preview(last["direction"], last["kind"], last["body"] or "", last["media_name"] or "") if last else "",
                await conn.fetchval("SELECT count(*) FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='in'",
                                    payload.label, payload.phone))
    for row in gone:
        MEDIA_CACHE.pop(row["media_id"], None)
    return {"deleted": len(gone)}


@api.post("/inbox/send")
async def inbox_send(payload: InboxSendIn):
    cfg = sending_number(payload.number_label)
    to = clean_recipient(payload.to)
    if not await reply_window_open(cfg, to):
        if not permitted("templates") or not late_reply_template_name():
            await ensure_reply_window(cfg, to)  # raises the usual 409
        return await send_late_reply(cfg, to, payload.text)
    try:
        resp = await send_wa(cfg, to, payload.text.strip(), source="staff")
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not reach WhatsApp: {e}")
    if resp.status_code >= 300:
        raise HTTPException(502, f"WhatsApp didn't accept the message: {_api_error(resp)}")
    return await _thread(cfg["logical_id"], to)
