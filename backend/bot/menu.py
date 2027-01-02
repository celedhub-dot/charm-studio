"""The menus of the BOT Rule: the start menu, the query menu, the query form, and what each tap does."""
import re
from typing import Any, Dict, List, Optional, Tuple

import asyncpg

import bot_rule
import query_form
from core import BOT_RULE, ORDER_SELECT, chat_platform, db, platform_of
from order_ids import detect_ids
from ai import ai_ready
from whatsapp import send_payload, send_wa
from pieces import keep_emojis
from form_sync import query_form_id
from bot.words import CHANGE_RE, CHASE_RE, GREETING_RE, PHOTO_REPLY
from bot.language import localize_reply
from bot.team import BULK_WORDS_RE, flag_query, flag_staff_inquiry
from bot.charm import apply_charm
from bot.product import not_a_charm, product_context
from bot.details import DETAIL_KEYS, UPSERT_CONV_SQL, next_step, pattern_details, send_order_form
from bot.screenshots import SCREENSHOT_NOTE
from bot.form import form_saved
from bot.inquiry import route_staff_inquiry
from bot.ask_ai import ai_bot_turn
from bot.payment import GIFT_NO, GIFT_YES, latest_order_id


QUERY_MARK = "\U0001F4CB Query form sent (Raise a query)"


async def send_query_form(cfg: Dict[str, Any], to: str, question: str, order_id: str = "") -> bool:
    """Owner (19 Dec 2026): the Query form (8 topics) instead of typing the query; False when it isn't live."""
    flow_id = query_form_id(cfg)
    if not flow_id:
        return False
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "interactive",
            "interactive": {"type": "flow", "body": {"text": question[:1000]},
                            "action": {"name": "flow", "parameters": {
                                "flow_message_version": "3", "flow_token": query_form.FLOW_TOKEN, "flow_id": flow_id,
                                "flow_cta": "Raise a query", "flow_action": "navigate",
                                "flow_action_payload": {"screen": "TOPIC", "data": {"order_id": (order_id or "")[:60]}}}}}}
    resp = await send_payload(cfg, to, body, kind="text", text=f"{question}\n\n{QUERY_MARK}", source="bot")
    return resp.status_code < 300


def rule_text(text: str) -> str:
    return (text or "").replace("{platform}", chat_platform.get() or "Meesho or Flipkart")


async def editable_order(biz: str, customer: str) -> Optional[asyncpg.Record]:
    """Rule (BOT Rule sheet): the customer's latest order while it can still change (its label not downloaded), also
    one still waiting for a detail (e.g. its charm): its label isn't made either."""
    return await db().fetchrow(
        "SELECT order_id FROM orders o WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' "
        "AND NOT EXISTS (SELECT 1 FROM label_customers l "
        "WHERE l.order_id = o.order_id OR l.order_key = o.order_id) ORDER BY created_at DESC LIMIT 1", biz, customer)


async def send_list(cfg: Dict[str, Any], customer: str, text: str, button: str, rows: List[Dict[str, str]],
                    prefix: str) -> bool:
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": customer, "type": "interactive",
            "interactive": {"type": "list", "body": {"text": text[:1000]}, "action": {
                "button": (button or "Choose an option")[:20],
                "sections": [{"title": "Options", "rows": [{"id": f"{prefix}_{r['id']}", "title": r["title"]} for r in rows[:10]]}]}}}
    resp = await send_payload(cfg, customer, body, kind="text", text=text, source="bot")
    return resp.status_code < 300


FOLLOW_MARK = "\U0001F44D Follow buttons sent"


async def send_follow_buttons(cfg: Dict[str, Any], customer: str, order_id: str, language: str) -> int:
    """Owner's rule (18 Dec 2026): after an order's details are saved, a button to follow the shop on Instagram and one
    for Facebook (WhatsApp allows one link button per message). Once per customer. Returns how many were sent."""
    if not BOT_RULE.get("follow_on") or cfg.get("provider", "meta") != "meta":
        return 0
    # Owner (25 Dec 2026): both pages on every number; Settings > Bot setting can pick one per marketplace
    platform = platform_of(cfg.get("logical_id", ""))
    pick = BOT_RULE.get(f"follow_{platform.lower()}", "both") if platform else "both"
    links = [(t, BOT_RULE.get(k)) for t, k in (("Instagram", "instagram_url"), ("Facebook", "facebook_url"))
             if BOT_RULE.get(k) and pick in ("both", t.lower())]
    if not links:
        return 0
    biz = cfg["logical_id"]
    if await db().fetchval("SELECT 1 FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' "
                           "AND position($3 in body) > 0 LIMIT 1", biz, customer, FOLLOW_MARK):
        return 0
    text = await localize_reply(BOT_RULE.get("follow_text") or "Follow us", language)
    sent = 0
    for i, (site, url) in enumerate(links):
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": customer, "type": "interactive",
                "interactive": {"type": "cta_url", "body": {"text": (text if i == 0 else f"Also follow us on {site}")[:1000]},
                                "action": {"name": "cta_url", "parameters": {"display_text": f"Follow on {site}"[:20], "url": url}}}}
        shown = (text if i == 0 else site) + f"\n\n{FOLLOW_MARK} · {site} · Order ID {order_id}\n{url}"  # the team sees the link too
        resp = await send_payload(cfg, customer, body, kind="text", text=shown, source="bot")
        sent += resp.status_code < 300
    return sent


async def send_start_menu(cfg: Dict[str, Any], customer: str, language: str, returning: bool) -> bool:
    """Rule (BOT Rule sheet): the start message with its options. New customers: Share Order ID; returning customers:
    Previous order / New order; then Bulk order, Delivery time, Other queries."""
    if not BOT_RULE.get("menu_on") or cfg.get("provider", "meta") != "meta":
        return False
    rows = bot_rule.menu_rows(BOT_RULE, True, returning)
    if not rows:
        return False
    text = rule_text(BOT_RULE["returning_text"] if returning else BOT_RULE["menu_text"])
    text = await localize_reply(text, language)
    return await send_list(cfg, customer, text, BOT_RULE.get("menu_button") or "Choose an option", rows, "menu")


async def send_query_list(cfg: Dict[str, Any], customer: str, text: str) -> bool:
    """Rule (BOT Rule sheet): Other queries: the kinds of query to choose from."""
    rows = BOT_RULE.get("queries") or []
    if not rows or cfg.get("provider", "meta") != "meta":
        return False
    return await send_list(cfg, customer, text, BOT_RULE.get("query_button") or "Choose a query", rows, "query")


def menu_choice(text: str) -> Optional[Dict[str, str]]:
    t = " ".join((text or "").split()).casefold()
    return next((r for r in BOT_RULE.get("menu") or [] if r["title"].casefold() == t), None) if t else None


def form_tap(text: str) -> Tuple[Optional[Dict[str, str]], str]:
    """Share Order ID / Previous order / New order tapped between other quick messages (read together): the last such
    option, and what the customer wrote besides it. A filled order form is never a tap."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if text.lstrip().startswith("Order form"):
        return None, text
    taps = [t for t in map(menu_choice, lines) if t and t["id"] in ("order", "new", "previous")]
    if not taps:
        return None, text
    return taps[-1], "\n".join(ln for ln in lines if menu_choice(ln) not in taps)


def query_choice(text: str) -> Optional[Dict[str, str]]:
    t = " ".join((text or "").split()).casefold()
    return next((r for r in BOT_RULE.get("queries") or [] if r["title"].casefold() == t), None) if t else None


async def set_conv_flag(biz: str, customer: str, key: str, value: str) -> None:
    conv = await db().fetchrow("SELECT step, fields FROM wa_conversations WHERE business_number_id=$1 AND customer_phone=$2",
                               biz, customer)
    fields = dict((conv["fields"] or {}) if conv else {})
    if value:
        fields[key] = value
    else:
        fields.pop(key, None)
    if fields:
        await db().execute(UPSERT_CONV_SQL, biz, customer, conv["step"] if conv else 0, fields)
    elif conv:
        await db().execute("DELETE FROM wa_conversations WHERE business_number_id=$1 AND customer_phone=$2", biz, customer)


async def answer_form_tap(cfg: Dict[str, Any], customer: str, choice: Dict[str, str], rest: str, conv: Any,
                          history: List[Dict[str, Any]], language: str) -> None:
    """Owner (24 Dec 2026): the form opens on a menu tap even when other messages came with it. A query among them goes
    to staff first; a name and charm among them are kept and filled in on the form."""
    biz, fields = cfg["logical_id"], dict((conv["fields"] or {}) if conv else {})
    said = "\n".join(ln for ln in rest.splitlines() if ln.strip() != "[photo]" and not ln.startswith(SCREENSHOT_NOTE)).strip()
    known = await db().fetchrow(
        f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' "
        "AND source NOT IN ('screenshot','pending') ORDER BY created_at DESC LIMIT 1", biz, customer) if said else None
    if said and not GREETING_RE.fullmatch(said) and not (
            cfg.get("staff_inquiries") and await route_staff_inquiry(cfg, customer, said, history, known, language)):
        turn = await ai_bot_turn(said, None, fields, history, language, product_context(fields)) if ai_ready() else None
        found, action, answer = turn if turn else (None, "", "")
        found = {k: v for k, v in (found or pattern_details(said)).items() if k in DETAIL_KEYS and k != "order_id" and v}
        if found.get("product_name"):
            found["product_name"] = keep_emojis(found["product_name"], said)
        if found.get("charm") and not_a_charm(found["charm"]):
            found.pop("charm")
        if found and choice["id"] != "previous":  # (the previous order's form shows what is saved)
            fields.update(found)
            apply_charm(fields)
            await db().execute(UPSERT_CONV_SQL, biz, customer, next_step(fields), fields)
        if action == "answer" and answer and not found:
            await send_wa(cfg, customer, answer)  # a question among the messages is still answered
    await answer_menu(cfg, customer, choice, language, fields.get("product_name", ""), fields.get("charm", ""))


async def answer_menu(cfg: Dict[str, Any], customer: str, choice: Dict[str, str], language: str,
                      typed_name: str = "", typed_charm: str = "") -> None:
    biz = cfg["logical_id"]
    reply = await localize_reply(rule_text(choice.get("reply") or ""), language)
    if choice["id"] in ("previous", "edit"):
        # Rule: the form with the previous order filled in, to check or change it while its label isn't made
        order = await editable_order(biz, customer)
        if order:
            name, charm = await form_saved(biz, customer, order["order_id"])
            if await send_order_form(cfg, customer, reply or "Check your details", order["order_id"], name, charm):
                return
        elif await db().fetchval("SELECT 1 FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' "
                                 "LIMIT 1", biz, customer):
            text = await localize_reply("Your order is already being made, so the name and charm can't be changed now. "
                                        "For anything else, please choose your query below.", language)
            if await send_query_form(cfg, customer, text, order["order_id"] if order else "") or await send_query_list(cfg, customer, text):
                return
            reply = text
        else:
            choice = {**choice, "id": "new"}
            reply = await localize_reply(rule_text(BOT_RULE.get("ask_order_id") or ""), language)
    if choice["id"] in ("order", "new"):  # Rule: the form opens on the Order ID
        if await send_order_form(cfg, customer, reply or "Please enter your Order ID", "", typed_name, typed_charm):
            return
    if choice["id"] == "other" and (await send_query_form(cfg, customer, reply or "Please choose your query.",
                                                          await latest_order_id(cfg["logical_id"], customer))
                                    or await send_query_list(cfg, customer, reply or "Please choose your query.")):
        return
    if reply:
        await send_wa(cfg, customer, reply)


async def answer_query_choice(cfg: Dict[str, Any], customer: str, choice: Dict[str, str], language: str) -> None:
    """Rule (BOT Rule sheet): a query kind picked: ask the customer to type it; the next message goes to staff."""
    await set_conv_flag(cfg["logical_id"], customer, "_query", choice["id"] + "|" + choice["title"])
    await send_wa(cfg, customer, await localize_reply(BOT_RULE.get("query_ask") or "Please type your query.", language))


async def take_query(cfg: Dict[str, Any], customer: str, text: str, query: str, language: str) -> None:
    qid, _, title = query.partition("|")
    biz = cfg["logical_id"]
    order_id = await db().fetchval("SELECT order_id FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' "
                                   "ORDER BY created_at DESC LIMIT 1", biz, customer) or ""
    await set_conv_flag(biz, customer, "_query", "")
    await flag_staff_inquiry(biz, customer, bot_rule.QUERY_REASON.get(qid, "human_request"), f"{title}: {text}"[:1600], order_id)
    await send_wa(cfg, customer, await localize_reply(BOT_RULE.get("query_done") or "Thank you! Our team will reply soon.", language))


# Owner (19 Dec 2026): typed questions the bot answers itself
DELIVERY_ASK_RE = re.compile(
    r"\bkab\s*(?:tak|tk)?\s*(?:aa?(?:y|e)\w*|mil\w*|deliver\w*|pahunch\w*|ready)|\bdeliver(?:y|ed)?\s*(?:date|time|kab|status)"
    r"|\bwhen\b.{0,40}\b(?:come|arrive|deliver\w*|receive|reach|ship\w*|dispatch\w*)|\bexpected\s+(?:date|deliver\w*)"
    r"|\bwhere\s+is\s+my\s+(?:order|parcel)|\btrack(?:ing)?\b|\bshipped\s+or\s+not|\bkitne\s+din|\bhow\s+many\s+days", re.I)
URGENT_RE = re.compile(r"\b(?:urgent\w*|jaldi|asap|birthday|anniversary|tomorrow|kal\s+tak|before\s+\d|by\s+\d|faster)\b", re.I)
PHOTO_ASK_RE = re.compile(
    r"\bpreview\b|\b(?:send|share|show|bhej\w*|dikha\w*)\b.{0,25}\b(?:photo|pic|pics|picture|image)s?\b"
    r"|\b(?:photo|pic|pics|picture|image)s?\b.{0,25}\b(?:send|share|bhej\w*|dikha\w*|before\s+dispatch)", re.I)


def portal_reply(biz: str) -> str:
    where = platform_of(biz) or "Flipkart or Meesho"
    return f"Please check your delivery date in the {where} app: open My Orders and tap your order."


async def send_buttons(cfg: Dict[str, Any], customer: str, text: str, buttons: List[Tuple[str, str]]) -> bool:
    if cfg.get("provider", "meta") != "meta":
        return False
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": customer, "type": "interactive",
            "interactive": {"type": "button", "body": {"text": text[:1024]}, "action": {"buttons": [
                {"type": "reply", "reply": {"id": bid, "title": title[:20]}} for bid, title in buttons]}}}
    shown = text + "\n\n" + "  ".join(f"[{title}]" for _, title in buttons)
    resp = await send_payload(cfg, customer, body, kind="text", text=shown, source="bot")
    return resp.status_code < 300


async def answer_query_form(cfg: Dict[str, Any], customer: str, q: Dict[str, Any], text: str, language: str) -> None:
    """Owner (19 Dec 2026): route a filled Query form: the bot settles it, or it goes to the team (Team Inquiry
    Chat) and, where the packer must act, onto the label."""
    biz = cfg["logical_id"]
    order_id = q.get("order_id") or await latest_order_id(biz, customer)
    done = BOT_RULE.get("query_done") or "Thank you! We've shared your query with our team. Someone will reply here soon."
    message = text[text.find(query_form.HEADER) + len(query_form.HEADER):].strip() if query_form.HEADER in text else text
    topic, option = q["topic"], q.get("option") or ""
    if topic == "change":
        editable = await editable_order(biz, customer)
        if editable:
            name, charm = await form_saved(biz, customer, editable["order_id"])
            ask = "Please change the details in the form and send it."
            if option == "extra":
                ask = "An extra name or charm is Rs 20 each. " + ask
                await flag_query(biz, customer, q, editable["order_id"], message)
            elif option == "names":
                ask = "Please choose Combo in the form, fill a name for each item and send it."
            if await send_order_form(cfg, customer, await localize_reply(ask, language), editable["order_id"],
                                     name, charm, edit=True):
                return
        elif order_id and await db().fetchval("SELECT 1 FROM orders WHERE channel=$1 AND customer_phone=$2 "
                                             "AND order_id NOT LIKE 'wa-%' LIMIT 1", biz, customer):
            await send_wa(cfg, customer, await localize_reply(
                "Your order is already being made, so the name and charm can't be changed now.", language))
            return
        elif await send_order_form(cfg, customer, await localize_reply(
                "Please enter your Order ID and the details in the form.", language), q.get("order_id") or ""):
            return
    if topic == "delivery" and option in ("", "where") and not q.get("need_by"):
        await send_wa(cfg, customer, await localize_reply(portal_reply(biz), language))
        return
    if topic == "gift" and option == "wrap":
        await send_buttons(cfg, customer, await localize_reply("Gift wrap is Rs 40. Shall we add it?", language),
                           [("gift_yes", GIFT_YES), ("gift_no", GIFT_NO)])
        return
    await flag_query(biz, customer, q, order_id, message)
    if topic == "photo":
        reply = PHOTO_REPLY
    elif topic == "delivery":
        reply = "Thank you! We've noted the date for our team. " + portal_reply(biz)
    elif topic == "cancel":
        reply = ("Please cancel your order in the {p} app (My Orders). We've also told our team." if option != "return"
                 else "Please request the return in the {p} app (My Orders). We've also told our team.").format(
                     p=platform_of(biz) or "Flipkart or Meesho")
    elif topic in ("problem", "bulk") and not q.get("photos"):
        reply = done + " Please share photos here in this chat."
    else:
        reply = done
    await send_wa(cfg, customer, await localize_reply(reply, language))


async def chase_open_query(cfg: Dict[str, Any], customer: str, text: str, language: str) -> bool:
    """Owner: a customer with an open query writes again: the message is added to the query (it moves to the top);
    a chase ("any update?") gets "Your query is with our team" once, then the bot stays quiet."""
    biz = cfg["logical_id"]
    row = await db().fetchrow("SELECT inquiry_reassured FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2 "
                              "AND inquiry_status IN ('open','in_progress')", biz, customer)
    if not row:
        return False
    await db().execute("UPDATE wa_contacts SET inquiry_message = left(inquiry_message || E'\\n' || $3, 1600), "
                       "inquiry_topic = CASE WHEN $4 AND inquiry_topic IN ('', 'other') THEN 'bulk' ELSE inquiry_topic END, "
                       "inquiry_updated_at=now() WHERE number_label=$1 AND customer_phone=$2", biz, customer, text[:400],
                       bool(BULK_WORDS_RE.search(text)))  # a later "bulk" message moves the query under Bulk
    if not CHASE_RE.search(text) or detect_ids(text) or CHANGE_RE.search(CHASE_RE.sub(" ", text)):  # "any update?" isn't a change
        return False
    if not row["inquiry_reassured"]:
        await db().execute("UPDATE wa_contacts SET inquiry_reassured=true WHERE number_label=$1 AND customer_phone=$2",
                           biz, customer)
        await send_wa(cfg, customer, await localize_reply("Your query is with our team. Someone will reply here soon.", language))
    return True
