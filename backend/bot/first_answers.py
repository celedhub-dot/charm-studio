"""The answers that need no order details: the language, forms and buttons, the menus, a greeting, the charm chart, delivery and photos.
Each step gets the message and says whether it answered it."""
import re
from datetime import timedelta

import query_form
from core import BOT_RULE, ORDER_SELECT, chat_rule_mode, db, log, now_utc
from order_ids import detect_ids
from whatsapp import bot_stays_out, send_wa
from pieces import NO_CHARM_REPLY
from form_sync import order_form_id
from bot.words import (
    CHANGE_RE, GREETING_RE, GREETING_REPLY, PHOTO_REPLY, RESET_WORDS, S_CODE_REPLY, bot_text,
)
from bot.language import chat_language, language_request, localize_reply
from bot.team import flag_query
from bot.charm import CHARM_HELP_RE, charm_given, send_charm_chart
from bot.product import FULL_ID_RE, PRO_NAME_RE, PRO_WORDS_RE, chat_product
from bot.details import NEW_CHAT_HOURS, UPSERT_CONV_SQL, prompt_for_details, send_order_guide
from bot.which_order import edit_asked, query_asked
from bot.reading import STAFF_HOLD_MIN
from bot.inquiry import route_staff_inquiry
from bot.payment import GIFT_NO, GIFT_YES, answer_gift, latest_order_id
from bot.menu import (
    DELIVERY_ASK_RE, PHOTO_ASK_RE, URGENT_RE, answer_form_tap, answer_menu, answer_query_choice, answer_query_form,
    chase_open_query, form_tap, menu_choice, portal_reply, query_choice, rule_text, send_query_form, send_query_list,
    send_start_menu, take_query,
)
from bot.detail_asks import answer_details_ask
from bot.form import save_form_quietly
from bot.colours_out import answer_colour_out
from bot.message import Message


async def _save_quietly(msg: Message) -> None:
    """Staff are in this chat: the bot sends nothing, but a filled form and an answer to its question about missing
    details are saved all the same."""
    try:
        if any(ln.strip() == "Order form" for ln in msg.text.splitlines()):
            await save_form_quietly(msg.biz, msg.customer, msg.text)
        else:
            await answer_details_ask(msg.cfg, msg.customer, msg.text, quiet=True)
    except Exception:  # noqa: BLE001  (the chat is still read a little later)
        log.exception("Saving a detail quietly failed for %s", msg.customer)


async def staff_in_chat(biz: str, customer: str) -> bool:
    """Staff look after this chat now: the bot sends nothing."""
    if await db().fetchval("SELECT bot_paused_at IS NOT NULL FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2",
                           biz, customer):
        return True  # Rule: staff paused the bot in this chat (screenshots were still read before this point)
    recent_staff = await db().fetch(
        "SELECT body FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' "
        "AND source='staff' AND created_at > now() - make_interval(mins => $3)", biz, customer, STAFF_HOLD_MIN)
    # Rule: staff replied from Chats in the last few minutes: the bot stays quiet (details are still read quietly).
    # Not for the WhatsApp app's automatic greeting, nor a staff message that is only the Order ID (the bot uses it).
    return any(not FULL_ID_RE.fullmatch(re.sub(r"\s+", "", r["body"] or "")) for r in recent_staff or [])


async def stay_quiet(msg: Message) -> bool:
    if await bot_stays_out(msg.customer):
        return True  # group or saved contact: never reply, never read
    if await staff_in_chat(msg.biz, msg.customer):
        await _save_quietly(msg)
        return True
    return False


async def reply_to_ask(msg: Message) -> bool:
    if await answer_details_ask(msg.cfg, msg.customer, msg.text):
        return True  # Rule: a reply to the item list sent at label download fills each item's own details
    return await answer_colour_out(msg.cfg, msg.customer, msg.text)  # Rule: another colour for the one that is out of stock


async def choose_language(msg: Message) -> bool:
    asked_language = language_request(msg.cleaned, msg.history)
    if asked_language:
        # Rule: "Hindi me send kero" / "English please" switches straight away and repeats the last question in that
        # language. The sentence is never read as a name, charm or other order detail.
        await db().execute("UPDATE wa_contacts SET reply_language=$3 WHERE number_label=$1 AND customer_phone=$2",
                           msg.biz, msg.customer, asked_language)
        last = msg.last_outbound
        again = last["body"] if last and last["source"] == "bot" else ""
        await send_wa(msg.cfg, msg.customer, await localize_reply(again or "Sure! How can we help you?", asked_language))
        return True
    msg.language = await chat_language(msg.biz, msg.customer, msg.cleaned)
    return False


async def only_an_s_code(msg: Message) -> bool:
    if msg.s_code and not msg.cleaned and not (msg.conv and (msg.conv["fields"] or {}).get("order_id")):
        reply = await localize_reply(S_CODE_REPLY, msg.language)  # explain, and show where the Order ID is
        if not await send_order_guide(msg.cfg, msg.customer, reply):
            await send_wa(msg.cfg, msg.customer, reply)
        return True
    return False


async def form_or_button(msg: Message) -> bool:
    cfg, customer, cleaned, language = msg.cfg, msg.customer, msg.cleaned, msg.language
    query = query_form.read_text(cleaned)
    if query:  # Owner (19 Dec 2026): a filled Query form
        await answer_query_form(cfg, customer, query, cleaned, language)
        return True
    if msg.lowered in (GIFT_YES.casefold(), GIFT_NO.casefold()):  # the gift wrap offer's buttons
        await answer_gift(cfg, customer, msg.lowered == GIFT_YES.casefold(), language)
        return True
    choice = menu_choice(cleaned)
    if choice:  # Rule (BOT Rule sheet): an option picked from the start menu
        await answer_menu(cfg, customer, choice, language)
        return True
    picked = query_choice(cleaned)
    if picked:  # Rule (BOT Rule sheet): a kind of query picked from Other queries
        await answer_query_choice(cfg, customer, picked, language)
        return True
    if msg.conv and (msg.conv["fields"] or {}).get("_query") and cleaned and not detect_ids(cleaned):
        await take_query(cfg, customer, cleaned, msg.conv["fields"]["_query"], language)  # the typed query goes to staff
        return True
    return False


async def _order_charm(msg: Message) -> str:
    """The charm on the customer's order: one more is an extra one (Rs 20)."""
    return ((msg.conv["fields"] or {}).get("charm") if msg.conv else "") or await db().fetchval(
        "SELECT charm FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' ORDER BY created_at DESC LIMIT 1",
        msg.biz, msg.customer) or ""


async def change_or_query(msg: Message) -> bool:
    cfg, customer, cleaned, language = msg.cfg, msg.customer, msg.cleaned, msg.language
    if order_form_id(cfg) and cleaned and not detect_ids(cleaned) and not cleaned.lstrip().startswith("Order form") \
            and edit_asked(cleaned) and (kind := edit_asked(cleaned, await _order_charm(msg))):
        # Owner (19 Dec 2026): a typed change ("name change karwana hai", "add one more charm") is the Query form's
        # Change my order: the order form with Edit details while the label isn't downloaded; after that, the order is
        # already being made (checked first: "name change ki query hai" is a change)
        await answer_query_form(cfg, customer, {"topic": "change", "option": "" if kind == "change" else kind,
                                                "details": cleaned}, cleaned, language)
        return True
    if query_asked(cleaned):  # Owner (19 Dec 2026): "query hai": the Query form (8 topics), never the charm question
        ask = await localize_reply("Please choose what your query is about.", language)
        return await send_query_form(cfg, customer, ask, await latest_order_id(msg.biz, customer)) \
            or await send_query_list(cfg, customer, ask)
    return False


async def order_form_button(msg: Message) -> bool:
    tap, rest = form_tap(msg.cleaned)
    if tap and detect_ids(rest):
        msg.cleaned = rest  # the Order ID came with the tap: the form follows with it filled in
    elif tap:
        await answer_form_tap(msg.cfg, msg.customer, tap, rest, msg.conv, msg.history, msg.language)
        return True
    return False


async def _start_menu(msg: Message) -> bool:
    returning = bool(await db().fetchval(
        "SELECT 1 FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' LIMIT 1", msg.biz, msg.customer))
    return await send_start_menu(msg.cfg, msg.customer, msg.language, returning)


async def new_chat(msg: Message) -> bool:
    cleaned, last = msg.cleaned, msg.last_outbound
    if chat_rule_mode.get() and not msg.collecting and not msg.photo_only and not detect_ids(cleaned) \
            and not GREETING_RE.fullmatch(cleaned) and cleaned \
            and (not last or last["created_at"] < now_utc() - timedelta(hours=NEW_CHAT_HOURS)):
        # Rule (BOT Rule sheet): every new chat starts with the start message and its options, whatever the first
        # message is (what the customer wrote stays in the chat and is read once they share the Order ID)
        return await _start_menu(msg)
    return False


async def greeting(msg: Message) -> bool:
    if GREETING_RE.fullmatch(msg.cleaned) and re.search(r"[^\W\d_]|👋", msg.cleaned) and not msg.collecting:
        # Rule: a message that is only "Hi" / "Hello" gets the greeting reply for this number: place the order on
        # Meesho / Flipkart and share the Order ID, name and charm (Settings > Charm, Colour & Bot), with the start menu
        # (Settings > Bot setting). Not twice in a row, and not right after the WhatsApp app's own automatic greeting
        # or a staff reply.
        reply, last = await localize_reply(bot_text(GREETING_REPLY), msg.language), msg.last_outbound
        menu_texts = {rule_text(BOT_RULE.get("menu_text", "")), rule_text(BOT_RULE.get("returning_text", ""))}
        if last and (last["body"] or "").strip() in ({reply, bot_text(GREETING_REPLY)} | menu_texts):
            return True
        if last and last["source"] in ("phone_app", "staff") and last["created_at"] > now_utc() - timedelta(minutes=10):
            return True
        if not await _start_menu(msg):
            await send_wa(msg.cfg, msg.customer, reply)
        return True
    return False


async def start_again(msg: Message) -> bool:
    if msg.lowered in {"reset", "restart", "start"} or (msg.lowered in RESET_WORDS and not msg.conv and not msg.has_outbound):
        fields = {"_guide_sent": "yes"} if msg.conv and (msg.conv["fields"] or {}).get("_guide_sent") else {}
        await db().execute(UPSERT_CONV_SQL, msg.biz, msg.customer, 0, fields)
        await prompt_for_details(msg.cfg, msg.customer, fields, 0, msg.language)
        return True
    return False


async def charm_help(msg: Message) -> bool:
    """Rule: "what is a charm / show options" gets the charm chart (any time, even if sent before)."""
    if not (CHARM_HELP_RE.search(msg.cleaned) and not detect_ids(msg.cleaned) and not charm_given(msg.cleaned)):
        return False
    if await _takes_no_charm(msg):
        await send_wa(msg.cfg, msg.customer, await localize_reply(NO_CHARM_REPLY, msg.language))
        return True
    caption = await localize_reply("Please send the number of the charm you'd like.", msg.language)
    return await send_charm_chart(msg.cfg, msg.customer, caption)


async def _takes_no_charm(msg: Message) -> bool:
    """The product this chat is about comes without a charm."""
    fields = (msg.conv["fields"] or {}) if msg.conv else {}
    if fields.get("_product"):
        return bool(fields.get("_no_charm"))
    if (await chat_product(msg.biz, msg.customer)).get("_no_charm"):
        return True
    last = await db().fetchrow("SELECT product_name, charm FROM orders WHERE channel=$1 AND customer_phone=$2 "
                               "ORDER BY created_at DESC LIMIT 1", msg.biz, msg.customer)
    name = fields.get("product_name") if msg.conv else (last["product_name"] if last and not last["charm"] else "")
    return bool(name and PRO_NAME_RE.match(name)) or any(
        PRO_WORDS_RE.search(m["body"] or "") for m in msg.history if m["direction"] == "in")


async def delivery_or_photo(msg: Message) -> bool:
    biz, customer, cleaned = msg.biz, msg.customer, msg.cleaned
    msg.known = await db().fetchrow(
        f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' "
        "AND source NOT IN ('screenshot','pending') ORDER BY created_at DESC LIMIT 1", biz, customer)
    if cleaned and not msg.courtesy and not msg.photo_only and not detect_ids(cleaned) and not CHANGE_RE.search(cleaned):
        if DELIVERY_ASK_RE.search(cleaned) and not URGENT_RE.search(cleaned):
            # Owner: "kab aayega": check the date in the Flipkart / Meesho app (by this number's platform)
            await send_wa(msg.cfg, customer, await localize_reply(portal_reply(biz), msg.language))
            return True
        if PHOTO_ASK_RE.search(cleaned) and msg.known:
            # Owner: "send photo before dispatch": PHOTO_REPLY, and the label tells the packer
            await flag_query(biz, customer, {"topic": "photo"}, msg.known["order_id"], cleaned)
            await send_wa(msg.cfg, customer, await localize_reply(PHOTO_REPLY, msg.language))
            return True
    return False


async def for_the_team(msg: Message) -> bool:
    cfg, customer, cleaned = msg.cfg, msg.customer, msg.cleaned
    if cleaned and not msg.courtesy and not msg.photo_only and await chase_open_query(cfg, customer, cleaned, msg.language):
        return True
    return bool(cfg.get("staff_inquiries")) and not msg.courtesy and not msg.photo_only and await route_staff_inquiry(
        cfg, customer, cleaned, msg.history, msg.known, msg.language)
