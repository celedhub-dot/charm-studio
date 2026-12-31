"""Handing a chat to the team: why, and the note that stands in Team Inquiry Chat."""
import re
from typing import Any, Dict

import query_form
from core import db


INQUIRY_REASONS = {
    "additional_quantity", "custom_order", "logo", "add_on", "human_request", "payment",
    "cancellation_refund", "order_problem", "urgent_delivery", "packing_change", "complaint",
}

# Owner (19 Dec 2026): a query with bulk words sits under Bulk in Team Inquiry Chat, whatever else the AI read in it
BULK_WORDS_RE = re.compile(r"\bbulk\b|\bwholesale\b|\bcorporate\b|\bresell\w*|\bthok\b|थोक|बल्क"
                           r"|\b\d{2,5}\s*(?:pcs|pieces|piece|units|nos|qty|quantity|quantities)\b", re.I)


def inquiry_topic(reason: str, message: str) -> str:
    return "bulk" if BULK_WORDS_RE.search(message or "") else query_form.topic_of_reason(reason)


async def flag_staff_inquiry(label, customer, reason, message="", order_id=""):
    if BULK_WORDS_RE.search(message or "") and reason in ("human_request", "manual", "other", ""):
        reason = "custom_order"
    return await db().fetchval(
        """UPDATE wa_contacts SET inquiry_status='open', inquiry_reason=$3, inquiry_message=$4,
                  inquiry_order_id=$5, inquiry_updated_at=now(), inquiry_clarified=false,
                  inquiry_topic=$6, inquiry_option='', inquiry_need_by='', inquiry_details='', inquiry_photos=false, inquiry_proof='',
                  inquiry_reassured=false
           WHERE number_label=$1 AND customer_phone=$2 AND chat_kind='direct'
             AND (inquiry_status IS NULL OR inquiry_status IN ('resolved','dismissed'))
           RETURNING true""", label, customer, reason, message[:1600], order_id, inquiry_topic(reason, message),
    )


TOPIC_REASON = {"change": "add_on", "delivery": "urgent_delivery", "photo": "photo", "gift": "packing_change",
                "problem": "complaint", "cancel": "cancellation_refund", "bulk": "custom_order", "other": "human_request",
                "payment": "payment"}


async def flag_query(label: str, customer: str, q: Dict[str, Any], order_id: str, message: str) -> None:
    """Owner (19 Dec 2026): a query from the Query form (or a typed photo request) for the Team Inquiry Chat, with
    its topic; it opens a new query or updates the open one (moved to the top)."""
    await db().execute(
        """UPDATE wa_contacts SET inquiry_status='open', inquiry_reason=$3, inquiry_message=left($4, 1600),
                  inquiry_order_id=$5, inquiry_updated_at=now(), inquiry_clarified=false, inquiry_topic=$6,
                  inquiry_option=$7, inquiry_need_by=$8, inquiry_details=$9, inquiry_photos=$10, inquiry_reassured=false, inquiry_proof=''
           WHERE number_label=$1 AND customer_phone=$2""",
        label, customer, TOPIC_REASON.get(q["topic"], "human_request"), message, order_id or "", q["topic"],
        q.get("option") or "", q.get("need_by") or "", (q.get("details") or "")[:600], bool(q.get("photos")),
    )


async def mark_for_team(label: str, customer: str, note: str) -> None:
    """Something in this chat needs a person ("Photo in the chat"). The customer isn't told, and the bot goes on answering. It stands
    in Team Inquiry Chat and on the labels of the customer's orders until the team clears it; a second one adds a line."""
    await db().execute(
        """UPDATE wa_contacts SET unanswered = CASE WHEN unanswered = '' THEN $3::text
                      WHEN right(E'\\n' || unanswered, length($3::text) + 1) = E'\\n' || $3::text THEN unanswered
                      ELSE left(unanswered || E'\\n' || $3::text, 1600) END,
                  unanswered_at = now()
           WHERE number_label=$1 AND customer_phone=$2 AND chat_kind='direct'""", label, customer, note)
