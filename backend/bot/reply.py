"""The bot's answer to a customer: every message of a chat with the bot on goes through handle_bot_message()."""
from typing import Any, Dict

from core import (
    BOT_RULE, COLOURS_OUT, chat_catalogue_shop, chat_platform, chat_rule_mode, db, log, platform_of,
)
from form_sync import order_form_id
from bot.language import chat_language
from bot.menu import send_follow_buttons
from bot.colours_out import _colour_orders, _named_orders, ask_colour_out
from bot.details import gives_details
from bot.message import Message, closing_word, read_chat
from bot.reading import schedule_read
from bot.first_answers import (
    change_or_query, charm_help, choose_language, delivery_or_photo, for_the_team, form_or_button, greeting, new_chat,
    only_an_s_code, order_form_button, reply_to_ask, staff_in_chat, start_again, stay_quiet,
)
from bot.collect import (
    ask_what_is_missing, check_order_id, choose_from_sets, find_order_id, finish_details, late_details, names_on_the_order, photo,
    product_from_words, read_details, saved_order, start_details, take_details,
)
from bot.save_order import save_order

# What the bot looks at, in this order. Each step says whether it answered the message; the next one only comes when it didn't.
STEPS = (
    stay_quiet,  # a group or saved contact, a chat staff paused, a chat staff is writing in
    reply_to_ask,  # the answer to what we asked about an item or a colour that is out of stock
    read_chat,
    closing_word,  # "ok", "thanks"
    choose_language,
    only_an_s_code,
    form_or_button,  # a filled Query form, a tap on a button or a menu
    change_or_query,  # "name change karwana hai", "query hai"
    order_form_button,
    new_chat,  # the start menu
    greeting,
    start_again,
    charm_help,  # the charm chart
    delivery_or_photo,  # "kab aayega", "send photo before dispatch"
    for_the_team,  # a question for staff
    saved_order,  # a change to an order that is saved
    # an order's details
    start_details,
    photo,
    find_order_id,
    choose_from_sets,
    product_from_words,
    read_details,
    take_details,
    check_order_id,
    late_details,  # they belong to an order that is here already
    names_on_the_order,  # a waiting order can hold names already
    finish_details,
    save_order,  # nothing is missing
    ask_what_is_missing,
)


ANSWERS_ONLY = (new_chat, charm_help, delivery_or_photo, for_the_team)  # they answer the message and save no detail of it


async def handle_bot_message(cfg: Dict[str, Any], customer: str, text: str):
    """Every message the bot answers comes through here. Owner's rule (25 Dec 2026): however the bot saved an order's
    details, the customer gets the Follow buttons (once). Checked here, in one place, so no way of saving can miss it."""
    biz = cfg["logical_id"]
    before = await _named_orders(biz, customer) if BOT_RULE.get("follow_on") else None
    await _handle_with_colours(cfg, customer, text)
    if before is None:
        return
    try:
        saved = [now[0] for i, now in (await _named_orders(biz, customer)).items() if before.get(i) != now]
        ask = await db().fetchval("SELECT details_ask FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2", biz, customer) if saved else None
        if isinstance(ask, dict) and any(e.get("need") for e in ask.get("entries") or []):
            return  # an item's details are still asked: the buttons follow the last answer, never hide the question
        if saved and not await staff_in_chat(biz, customer):
            await send_follow_buttons(cfg, customer, saved[-1], await chat_language(biz, customer, ""))
    except Exception:  # noqa: BLE001  (the order is saved and confirmed already)
        log.exception("Could not send the follow buttons")


async def _handle_with_colours(cfg: Dict[str, Any], customer: str, text: str):
    if not COLOURS_OUT:
        return await _handle_bot_message(cfg, customer, text)
    since = await db().fetchval("SELECT now()")
    before = {r["id"]: r["colour"] for r in await _colour_orders(cfg["logical_id"], customer)}
    await _handle_bot_message(cfg, customer, text)
    try:
        if await staff_in_chat(cfg["logical_id"], customer):
            return
        await ask_colour_out(cfg, customer, before, since, any(ln.strip() == "Order form" for ln in text.splitlines()))
    except Exception:  # noqa: BLE001  (the order is saved; the label still says Check Colour)
        log.exception("Could not check the colours out of stock")


async def _handle_bot_message(cfg: Dict[str, Any], customer: str, text: str):
    biz = cfg["logical_id"]
    chat_platform.set(platform_of(biz))
    chat_rule_mode.set(bool(BOT_RULE.get("menu_on") and order_form_id(cfg)))
    shop = biz.casefold()
    chat_catalogue_shop.set(next((name for name in ("celed hub", "meestuffs") if shop.startswith(name)), ""))
    msg = Message(cfg, customer, text, biz)
    for step in STEPS:
        if await step(msg):
            if step in ANSWERS_ONLY and gives_details(msg.cleaned):
                await schedule_read(biz, customer)  # "Asha, charm 5, kab tak milega?": their details are read from the chat
            return
