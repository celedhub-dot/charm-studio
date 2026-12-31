"""Team Inquiry Chat: the questions the bot handed to the team, and payments the team confirms."""
from datetime import datetime
from typing import Dict, List, Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel

import query_form
from core import active_numbers, db, row_dict
from logins import api
from whatsapp import send_wa
from pieces import GIFT_NOTE
from orders import ExtraCharmsIn, confirm_extra_charms
from bot.language import localize_reply
from bot.team import flag_staff_inquiry


class StaffInquiryUpdate(BaseModel):
    status: Literal["open", "in_progress", "resolved", "dismissed"]


# A chat the bot only marked by itself (bot/unanswered.py): it stands among the open ones, under Something else
_ASKED = "coalesce(inquiry_status, '') IN ('open','in_progress')"
_MARKED = f"(unanswered <> '' AND NOT {_ASKED})"


def _list_sql() -> str:
    own = lambda column, else_: f"CASE WHEN {_MARKED} THEN {else_} ELSE {column} END AS {column}"  # noqa: E731
    return f"""SELECT number_label, customer_phone, name, {own("inquiry_reason", "'unanswered'")}, {own("inquiry_status", "'open'")},
        {own("inquiry_order_id", "''")}, {own("inquiry_option", "''")}, {own("inquiry_need_by", "''")},
        {own("inquiry_photos", "false")}, {own("inquiry_proof", "''")},
        CASE WHEN {_MARKED} THEN 'other' ELSE {_topic_sql()} END AS inquiry_topic,
        CASE WHEN {_MARKED} THEN unanswered ELSE concat_ws(E'\\n', NULLIF(inquiry_message, ''), NULLIF(unanswered, '')) END AS inquiry_message,
        CASE WHEN {_MARKED} THEN unanswered_at ELSE GREATEST(inquiry_updated_at, unanswered_at) END AS inquiry_updated_at
        FROM wa_contacts WHERE inquiry_status=$1 OR unanswered <> ''"""


async def _take_marks(chats: List[tuple], closing: bool = True) -> None:
    """The team takes these chats in hand: what the bot marked by itself becomes their query, or a part of it, and closes with it.
    Not closing (Mark in progress): the note stays as it is, and on the label, until they are done."""
    kept = lambda column, else_="''": f"{column} = CASE WHEN {_ASKED} THEN {column} ELSE {else_} END"  # noqa: E731
    note = "left(concat_ws(E'\\n', NULLIF(inquiry_message, ''), unanswered), 1600)"
    await db().execute(
        f"""UPDATE wa_contacts c SET {kept("inquiry_reason", "'unanswered'")}, {kept("inquiry_topic", "'other'")},
               {kept("inquiry_order_id")}, {kept("inquiry_option")}, {kept("inquiry_need_by")}, {kept("inquiry_details")},
               {kept("inquiry_proof")}, {kept("inquiry_photos", "false")}, {kept("inquiry_reassured", "false")}, {kept("inquiry_status", "'open'")},
               inquiry_message = CASE WHEN {_ASKED} THEN {note if closing else "inquiry_message"} ELSE {"unanswered" if closing else "''"} END,
               inquiry_updated_at = now(){", unanswered = '', unanswered_at = NULL" if closing else ""}
            FROM unnest($1::text[], $2::text[]) AS p(label, phone)
            WHERE c.number_label=p.label AND c.customer_phone=p.phone AND c.unanswered <> ''""", [c[0] for c in chats], [c[1] for c in chats])


def _topic_sql() -> str:
    cases = " ".join(f"WHEN '{r}' THEN '{t}'" for r, t in query_form.REASON_TOPIC.items())
    return f"COALESCE(NULLIF(inquiry_topic, ''), CASE inquiry_reason {cases} ELSE 'other' END)"


@api.get("/inbox/staff-inquiries")
async def staff_inquiries(status: Literal["open", "in_progress", "resolved"] = "open", offset: int = 0,
                          date_from: Optional[str] = None, date_to: Optional[str] = None, topic: Optional[str] = None):
    """Team Inquiry Chat: by status, the dates the query came or changed (India time) and its topic."""
    conds, args = ["inquiry_status=$1"], [status]
    for value, op, extra in ((date_from, ">=", ""), (date_to, "<", " + 1")):
        if value:
            try:
                day = datetime.strptime(value[:10], "%Y-%m-%d").date()
            except ValueError:
                raise HTTPException(400, "Dates must look like 2026-12-19.") from None
            args.append(day)
            conds.append(f"(inquiry_updated_at AT TIME ZONE 'Asia/Kolkata')::date {op} ${len(args)}::date{extra}")
    if topic and topic != "all":
        args.append(topic)
        conds.append(f"inquiry_topic = ${len(args)}")
    args.append(max(0, offset))
    rows = await db().fetch(
        f"""SELECT * FROM ({_list_sql()}) c WHERE {' AND '.join(conds)}
            ORDER BY inquiry_updated_at DESC, number_label, customer_phone LIMIT 201 OFFSET ${len(args)}""", *args)
    return [row_dict(row) for row in rows]


class TeamInquiryClear(BaseModel):
    chats: List[Dict[str, str]]  # [{"number_label", "customer_phone"}]


@api.post("/inbox/staff-inquiries/clear")
async def clear_team_inquiries(payload: TeamInquiryClear):
    """Team Inquiry Chat: Clear the selected chats in one go (marked Resolved; their label notes go)."""
    chats = [(c.get("number_label") or "", c.get("customer_phone") or "") for c in payload.chats[:1000]]
    if not chats:
        return {"cleared": 0}
    await _take_marks(chats)
    rows = await db().fetch(
        """UPDATE wa_contacts c SET inquiry_status='resolved', inquiry_updated_at=now(), inquiry_clarified=false
           FROM unnest($1::text[], $2::text[]) AS p(label, phone)
           WHERE c.number_label=p.label AND c.customer_phone=p.phone AND c.inquiry_status IN ('open','in_progress')
           RETURNING 1""", [c[0] for c in chats], [c[1] for c in chats])
    return {"cleared": len(rows)}


class PaymentCheck(BaseModel):
    confirm: bool  # true: payment received; false: not paid, the extras are dropped


@api.post("/inbox/staff-inquiries/{label}/{phone}/payment")
async def confirm_inquiry_payment(label: str, phone: str, payload: PaymentCheck):
    """Owner (19 Dec 2026): Team Inquiry Chat > Payment: the team checks the screenshot and confirms (the extras go on
    the label as "(paid for extra)", gift wrap is marked paid) or drops them; the query is resolved."""
    q = await db().fetchrow("SELECT inquiry_topic, inquiry_option, inquiry_order_id FROM wa_contacts WHERE number_label=$1 "
                            "AND customer_phone=$2 AND inquiry_status IN ('open','in_progress')", label, phone)
    if not q or not (q["inquiry_topic"] == "payment" or (q["inquiry_topic"] == "gift" and q["inquiry_option"] == "wrap")):
        raise HTTPException(409, "This chat has no payment waiting.")
    oid = q["inquiry_order_id"] or ""
    if q["inquiry_topic"] == "gift":
        await db().execute(
            "UPDATE orders SET notes = replace(notes, $4, $5) WHERE channel=$1 AND customer_phone=$2 AND order_id=$3",
            label, phone, oid, GIFT_NOTE, "GIFT WRAP (paid)" if payload.confirm else "NO GIFT WRAP (not paid)")
    else:
        for row in await db().fetch("SELECT id FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 AND "
                                    "(extra_charms<>'' OR extra_names<>'' OR extra_pens<>'') AND NOT extra_paid", label, phone, oid):
            await confirm_extra_charms(row["id"], ExtraCharmsIn(confirm=payload.confirm))
    await db().execute("UPDATE wa_contacts SET inquiry_status='resolved', inquiry_updated_at=now() WHERE number_label=$1 "
                       "AND customer_phone=$2", label, phone)
    cfg = next((c for c in active_numbers() if c["logical_id"] == label), None)
    if payload.confirm and cfg:
        lang = await db().fetchval("SELECT reply_language FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2",
                                   label, phone) or "English"
        await send_wa(cfg, phone, await localize_reply("Payment received, thank you! We've added it to your order.", lang))
    return {"ok": True}


@api.patch("/inbox/staff-inquiries/{label}/{phone}")
async def update_staff_inquiry(label: str, phone: str, payload: StaffInquiryUpdate):
    if payload.status == "open":
        if not await db().fetchval(
            "SELECT true FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2 AND chat_kind='direct'",
            label, phone,
        ):
            raise HTTPException(404, "Customer chat not found")
        await flag_staff_inquiry(label, phone, "manual")
        return {"ok": True}
    await _take_marks([(label, phone)], closing=payload.status != "in_progress")
    if not await db().fetchval(
        """UPDATE wa_contacts SET inquiry_status=$3, inquiry_updated_at=now(), inquiry_clarified=false
           WHERE number_label=$1 AND customer_phone=$2 AND inquiry_status IN ('open','in_progress')
           RETURNING true""", label, phone, payload.status,
    ):
        raise HTTPException(409, "This inquiry has already been closed.")
    return {"ok": True}
