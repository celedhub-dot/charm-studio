"""Which order a message is about: an open one, an older one, or a corrected order ID."""
import re
from typing import Any, Dict, List

import asyncpg

from core import ORDER_SELECT, db, row_dict
from order_ids import FLIPKART_ID_DIGITS, bad_od_id, clean_order_id, id_core, id_digits, norm_id
from whatsapp import send_wa
from orders import insert_order
from bot.words import CHANGE_RE, CHASE_RE
from bot.language import localize_reply


S_CODE_RE = re.compile(r"\b[sS]\s*-\s*\d{6,}\b")


def too_short_for_id(value: str) -> bool:
    """Meesho and Flipkart Order IDs have 15+ digits: 11 or fewer is a phone number or something else."""
    return not (value or "").startswith("wa-") and len(id_digits(value)) < 12


OPEN_ORDER_HOURS = 48


async def open_orders(label: str, customer: str, known=None) -> List[asyncpg.Record]:
    """Orders of this chat still waiting for details (seen on a screenshot or typed), newer than the last saved one."""
    rows = await db().fetch(
        f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND source IN ('screenshot','pending') "
        "AND order_id NOT LIKE 'wa-%' AND created_at > now() - make_interval(hours => $3) "
        "AND ($4::timestamptz IS NULL OR created_at > $4) ORDER BY created_at", label, customer, OPEN_ORDER_HOURS,
        known["created_at"] if known else None)
    return [r for r in rows if not bad_od_id(r["order_id"]) and not (known and norm_id(r["order_id"]) == norm_id(known["order_id"]))]


OLDER_ORDER_RE = re.compile(r"\b(?:first|1st|old|older|earlier|previous|pehle|pehla|pehli|purana|purani)\b(?:\s+\w+)?\s+order\b", re.I)

EDIT_WHAT_RE = re.compile(r"\b(?:names?|naam|nam|charms?|spelling|details?|colou?r|rang|letters?|logo|symbol|prefix)\b"
                          r"|नाम|चार्म|रंग", re.I)
EDIT_VERB_RE = re.compile(r"\b(?:chng|chnge|replace|remove|hata\w*|nikal\w*)\b|बदल|गलत|हटा", re.I)
EXTRA_ASK_RE = re.compile(r"\b(?:add\w*|extra|one\s+more|another|additional|ek\s+aur|aur\s+ek|bhi\s+(?:add|lag\w*|dal\w*)"
                          r"|as\s+well)\b", re.I)
NO_EXTRA_RE = re.compile(r"\b(?:no|not|don'?t|without)\s+(?:need\w*\s+)?(?:any\s+)?(?:extra|add\w*)\b"
                         r"|\b(?:extra|add\w*)\b.{0,25}\b(?:nahi|nahin|nhi|mat|mt|not\s+need\w*|no\s+need|not\s+required)\b", re.I)
PER_ITEM_RE = re.compile(r"\b(?:different|alag|alg|separate\w*|dusr\w*|each|har\s+ek|dono\s+pe?r?)\b", re.I)


def edit_asked(text: str) -> str:
    """Owner (19 Dec 2026): the customer wants to change the order's details, read from the chat's keywords:
    "extra" (add a charm, name or logo: Rs 20 each), "names" (a different name on each item), "change" (name, charm,
    colour, spelling: "order me name change karwana hai", "Change 19 to 5 charm", "colour change ho skta hai"), or ""
    ("any update on my name?" is a chase; "no extra charm needed" answers the Rs 20 question)."""
    said = CHASE_RE.sub(" ", text or "")
    if not EDIT_WHAT_RE.search(said):
        return ""
    if EXTRA_ASK_RE.search(said):
        return "" if NO_EXTRA_RE.search(said) else "extra"
    if PER_ITEM_RE.search(said) and re.search(r"\bnames?\b|\bnaam\b|\bnam\b|नाम", said, re.I):
        return "names"
    return "change" if CHANGE_RE.search(said) or EDIT_VERB_RE.search(said) else ""


# Owner (19 Dec 2026): "query hai", "Query thi kuch", "kuch puchna hai", "mujhe kuch batana hai": the Query form
QUERY_ASK_RE = re.compile(r"\b(?:query|queries|quary|qurey|sawa+l|savaa?l|questions?|doubt|pu+chh?na|poo?chh?na"
                          r"|kuch\s+(?:pu+chh?|poo?chh?|bata)\w*|batana)\b|सवाल|पूछना|कुछ\s+बताना", re.I)


def query_asked(text: str) -> bool:
    """A short message that only says the customer has a query (no detail, ID or question of its own)."""
    said = (text or "").strip()
    return bool(said and len(said.split()) <= 8 and QUERY_ASK_RE.search(said) and not EDIT_WHAT_RE.search(said)
                and not re.search(r"\d", said))


def misread_pair(a: str, b: str) -> bool:
    """Two readings of one Order ID: at most two digits differ, are missing or are extra."""
    a, b = id_core(a), id_core(b)
    if a == b or min(len(a), len(b)) < 15 or abs(len(a) - len(b)) > 2:
        return False
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1] <= 2


async def settle_order_id(label: str, customer: str, order_id: str) -> str:
    """The customer typed an ID that is their own screenshot's ID with a digit or two different: one order, not two.
    Rule: only this customer's own order, and only while it holds no name or charm yet, so nobody's details ever move.
    The typed ID wins, unless it has a digit count no order has and the screenshot's is right. Returns the ID to use."""
    if len(id_core(order_id)) < 15:
        return order_id
    rows = await db().fetch(
        f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND source='screenshot' AND product_name='' "
        "AND charm='' AND created_at > now() - interval '3 days'", label, customer)
    near = [r for r in rows if misread_pair(r["order_id"], order_id)]
    if len(near) != 1:
        return order_id
    shot = near[0]
    if len(id_core(order_id)) != FLIPKART_ID_DIGITS and len(id_core(shot["order_id"])) == FLIPKART_ID_DIGITS:
        return shot["order_id"]
    new = clean_order_id(order_id, label)
    if await db().fetchval("SELECT 1 FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 LIMIT 1", label, customer, new):
        await db().execute("DELETE FROM orders WHERE id=$1 AND source='screenshot' AND product_name='' AND charm=''", shot["id"])
    else:
        await db().execute("UPDATE orders SET order_id=$2 WHERE id=$1", shot["id"], new)
    return order_id


# "my order was cancelled, the new order ID is ...": the same details go on the new ID (not a second, empty order)
ORDER_ID_CHANGED_RE = re.compile(
    r"\bcancel+(?:l?ed|led)?\b|\bcancel\s*ho|\b(?:id|order)\b[^\n]{0,40}\b(?:chang(?:ed|e)|replac(?:ed|e)|badal)\b|"
    r"\b(?:re-?order(?:ed)?|placed\s+(?:it\s+)?again|order(?:ed)?\s+again|instead\s+of)\b|\bnew\s+order\s+id\b[^\n]{0,60}\b(?:same|previous|old|earlier)\b",
    re.I)


async def move_to_new_id(cfg: Dict[str, Any], customer: str, known: asyncpg.Record, new_id: str, language: str) -> None:
    """Rule: the customer's order was cancelled and re-placed: the saved details move to the new Order ID.
    The old order stays (marked cancelled) so staff can see what happened; nothing is asked again."""
    biz = cfg["logical_id"]
    new_id = clean_order_id(new_id, biz)
    old_rows = await db().fetch(f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 "
                                "ORDER BY created_at", biz, customer, known["order_id"])
    async with db().acquire() as conn, conn.transaction():
        # an empty "in progress" row for the new ID (the bot saw the ID first) is replaced by the copied details
        await conn.execute("DELETE FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id=$3 AND product_name='' "
                           "AND source IN ('pending','screenshot','whatsapp')", biz, customer, new_id)
        await conn.execute("UPDATE orders SET notes = trim(BOTH '; ' FROM notes || '; Cancelled: replaced by ' || $4) "
                           "WHERE channel=$1 AND customer_phone=$2 AND order_id=$3", biz, customer, known["order_id"], new_id)
    for r in old_rows:
        d = row_dict(r)
        await insert_order({**{k: d.get(k) or "" for k in ("product_name", "charm", "colour", "quantity", "caption", "extra_charms",
                                                           "buyer_name")},
                            "order_id": new_id, "channel": biz, "customer_phone": customer, "source": "whatsapp",
                            "notes": "; ".join(filter(None, (d.get("notes") or "", f"Replaces cancelled order {known['order_id']}")))})
    first = row_dict(old_rows[0]) if old_rows else row_dict(known)
    text = (f"Updated: your new Order ID {new_id} has the same details as before.\n\n"
            f"Name: {first.get('product_name') or '-'}\nCharm: {first.get('charm') or '-'}"
            + (f"\nColour: {first['colour']}" if first.get("colour") else "")
            + "\n\nIf anything should change, just tell us here.")
    await send_wa(cfg, customer, await localize_reply(text, language))
