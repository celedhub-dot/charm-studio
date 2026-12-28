"""The bot's answer to a customer: every message of a chat with the bot on goes through handle_bot_message()."""
import re
import uuid
from datetime import timedelta
from typing import Any, Dict, List

import catalogue as cat
import engraving
import order_form
import query_form
from core import (
    BOT_RULE, COLOURS_OUT, ORDER_SELECT, PARTIAL_SOURCES, SETTINGS, chat_catalogue_shop, chat_platform,
    chat_rule_mode, db, log, now_utc, platform_of, row_dict,
)
from order_ids import bad_od_id, detect_ids, ids_match, norm_id, parse_order_date
from ai import ai_ready
from whatsapp import bot_stays_out, send_wa
from pieces import (
    EXTRA_CHARM_NOTE, NO_CHARM_REPLY, OFF_CHART_REPLY, capitalize_engraving_name, charms_by_name, clean_caption,
    combo_charms, combo_names, item_label, item_takes_charm, keep_emojis, limit_charms, merge_extra_pens, name_parts,
    piece_charms,
)
from orders import insert_order
from form_sync import order_form_id
from bot.words import (
    CHANGE_RE, FEWER_FOLLOWUPS, GREETING_RE, GREETING_REPLY, PHOTO_REPLY, RESET_WORDS, SKIP_WORDS, STEP_KEYS,
    S_CODE_REPLY, WHICH_ORDER, _acknowledgment, _dispatch_notice, bot_text, fill_template,
)
from bot.language import _updated_order_reply, chat_language, language_request, localize_reply
from bot.team import flag_query
from bot.charm import (
    CHARM_HELP_RE, apply_charm, charm_given, charm_out_note, extra_pens_said, save_extra_pens, send_charm_chart,
)
from bot.product import (
    FULL_ID_RE, ONLY_ITEMS_RE, PRODUCT_NOTE_RE, PRO_NAME_RE, PRO_WORDS_RE, SET_ONLY_RE, apply_item_answers,
    apply_product, chat_product, choose_set, item_answer_text, item_answers, not_a_charm, pick_set, product_context,
    professional_keychain, set_from_words,
)
from bot.details import (
    DETAIL_KEYS, NEW_CHAT_HOURS, UPSERT_CONV_SQL, fill_late_details, form_sent_for, missing_questions, next_step,
    numbered_reply, pattern_details, prompt_for_details, send_order_form, send_order_guide, step_filled,
)
from bot.screenshots import SCREENSHOT_NOTE, save_extracted_order
from bot.form import save_form_sets, sets_text, shop_menu
from bot.which_order import (
    OLDER_ORDER_RE, ORDER_ID_CHANGED_RE, S_CODE_RE, edit_asked, misread_pair, move_to_new_id, open_orders,
    query_asked, settle_order_id, too_short_for_id,
)
from bot.reading import STAFF_HOLD_MIN, schedule_read
from bot.inquiry import route_staff_inquiry
from bot.ask_ai import ai_bot_turn, recent_chat
from bot.payment import GIFT_NO, GIFT_YES, answer_gift, ask_extra_payment, latest_order_id
from bot.menu import (
    DELIVERY_ASK_RE, PHOTO_ASK_RE, URGENT_RE, answer_form_tap, answer_menu, answer_query_choice, answer_query_form,
    chase_open_query, form_tap, menu_choice, portal_reply, query_choice, rule_text, send_follow_buttons,
    send_query_form, send_query_list, send_start_menu, take_query,
)
from bot.detail_asks import answer_details_ask
from bot.colours_out import _colour_orders, _named_orders, answer_colour_out, ask_colour_out
from bot.follow_up import follow_up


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
        if saved:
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
        await ask_colour_out(cfg, customer, before, since, any(ln.strip() == "Order form" for ln in text.splitlines()))
    except Exception:  # noqa: BLE001  (the order is saved; the label still says Check Colour)
        log.exception("Could not check the colours out of stock")


async def _handle_bot_message(cfg: Dict[str, Any], customer: str, text: str):
    biz = cfg["logical_id"]
    chat_platform.set(platform_of(biz))
    chat_rule_mode.set(bool(BOT_RULE.get("menu_on") and order_form_id(cfg)))
    shop = biz.casefold()
    chat_catalogue_shop.set(next((name for name in ("celed hub", "meestuffs") if shop.startswith(name)), ""))
    if await bot_stays_out(customer):
        return  # group or saved contact: never reply, never read
    if await db().fetchval("SELECT bot_paused_at IS NOT NULL FROM wa_contacts WHERE number_label=$1 AND customer_phone=$2",
                           biz, customer):
        return  # Rule: staff paused the bot in this chat (screenshots were still read before this point)
    recent_staff = await db().fetch(
        "SELECT body FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='out' "
        "AND source='staff' AND created_at > now() - make_interval(mins => $3)", biz, customer, STAFF_HOLD_MIN)
    if any(not FULL_ID_RE.fullmatch(re.sub(r"\s+", "", r["body"] or "")) for r in recent_staff or []):
        # Rule: staff replied from Chats in the last few minutes: the bot stays quiet (details are still read quietly).
        # Not for the WhatsApp app's automatic greeting, nor a staff message that is only the Order ID (the bot uses it).
        return
    if await answer_details_ask(cfg, customer, text):
        return  # Rule: a reply to the item list sent at label download fills each item's own details
    if await answer_colour_out(cfg, customer, text):
        return  # Rule: another colour for the one that is out of stock
    conv = await db().fetchrow(
        "SELECT step, fields FROM wa_conversations WHERE business_number_id = $1 AND customer_phone = $2",
        biz,
        customer,
    )
    cleaned = text.strip()
    s_code = bool(S_CODE_RE.search(cleaned)) and not detect_ids(S_CODE_RE.sub(" ", cleaned))
    cleaned = S_CODE_RE.sub(" ", cleaned).strip() if s_code else cleaned
    photo_only = cleaned and all(line.strip() == "[photo]" for line in cleaned.splitlines() if line.strip())
    lowered = cleaned.lower().strip(" !.")

    history = await recent_chat(biz, customer)
    courtesy = bool(cleaned) and all(_acknowledgment.fullmatch(line.strip()) for line in cleaned.splitlines() if line.strip())
    last_outbound = next((m for m in reversed(history) if m["direction"] == "out"), None)
    has_outbound = last_outbound is not None
    if courtesy and (not has_outbound or not ai_ready()
                     or _dispatch_notice.fullmatch(" ".join(last_outbound["body"].split()))):
        return
    # Right after the bot's own last message (e.g. its thank-you) with no order being collected, a short closing
    # reply ("ok", "thanks", "none", "no") ends the conversation: stay silent, no AI call. Replies to staff still
    # go through the context check below, since "no" may answer a staff question.
    if (courtesy or lowered in SKIP_WORDS) and conv is None and has_outbound and last_outbound["source"] == "bot":
        return
    asked_language = language_request(cleaned, history)
    if asked_language:
        # Rule: "Hindi me send kero" / "English please" switches straight away and repeats the last question in that
        # language. The sentence is never read as a name, charm or other order detail.
        await db().execute("UPDATE wa_contacts SET reply_language=$3 WHERE number_label=$1 AND customer_phone=$2",
                           biz, customer, asked_language)
        again = last_outbound["body"] if last_outbound and last_outbound["source"] == "bot" else ""
        await send_wa(cfg, customer, await localize_reply(again or "Sure! How can we help you?", asked_language))
        return
    language = await chat_language(biz, customer, cleaned)
    if s_code and not cleaned and not (conv and (conv["fields"] or {}).get("order_id")):
        reply = await localize_reply(S_CODE_REPLY, language)  # only an S- code: explain and show where the Order ID is
        if not await send_order_guide(cfg, customer, reply):
            await send_wa(cfg, customer, reply)
        return
    collecting = bool(conv and any((conv["fields"] or {}).get(k) for k in ("order_id", *DETAIL_KEYS)))
    query = query_form.read_text(cleaned)
    if query:  # Owner (19 Dec 2026): a filled Query form
        await answer_query_form(cfg, customer, query, cleaned, language)
        return
    if lowered in (GIFT_YES.casefold(), GIFT_NO.casefold()):  # the gift wrap offer's buttons
        await answer_gift(cfg, customer, lowered == GIFT_YES.casefold(), language)
        return
    choice = menu_choice(cleaned)
    if choice:  # Rule (BOT Rule sheet): an option picked from the start menu
        await answer_menu(cfg, customer, choice, language)
        return
    picked = query_choice(cleaned)
    if picked:  # Rule (BOT Rule sheet): a kind of query picked from Other queries
        await answer_query_choice(cfg, customer, picked, language)
        return
    if conv and (conv["fields"] or {}).get("_query") and cleaned and not detect_ids(cleaned):
        await take_query(cfg, customer, cleaned, conv["fields"]["_query"], language)  # the typed query goes to staff
        return
    if order_form_id(cfg) and cleaned and not detect_ids(cleaned) and not cleaned.lstrip().startswith("Order form") \
            and edit_asked(cleaned):
        # Owner (19 Dec 2026): a typed change ("name change karwana hai", "add one more charm") is the Query form's
        # Change my order: the order form with Edit details while the label isn't downloaded; after that, the order is
        # already being made
        kind = edit_asked(cleaned)  # (checked first: "name change ki query hai" is a change)
        await answer_query_form(cfg, customer, {"topic": "change", "option": "" if kind == "change" else kind,
                                                "details": cleaned}, cleaned, language)
        return
    if query_asked(cleaned):  # Owner (19 Dec 2026): "query hai": the Query form (8 topics), never the charm question
        ask = await localize_reply("Please choose what your query is about.", language)
        if await send_query_form(cfg, customer, ask, await latest_order_id(biz, customer)) \
                or await send_query_list(cfg, customer, ask):
            return
    tap, rest = form_tap(cleaned)
    if tap and detect_ids(rest):
        cleaned = rest  # the Order ID came with the tap: the form follows with it filled in
    elif tap:
        await answer_form_tap(cfg, customer, tap, rest, conv, history, language)
        return
    if chat_rule_mode.get() and not collecting and not photo_only and not detect_ids(cleaned) \
            and not GREETING_RE.fullmatch(cleaned) and cleaned \
            and (not last_outbound or last_outbound["created_at"] < now_utc() - timedelta(hours=NEW_CHAT_HOURS)):
        # Rule (BOT Rule sheet): every new chat starts with the start message and its options, whatever the first
        # message is (what the customer wrote stays in the chat and is read once they share the Order ID)
        returning = bool(await db().fetchval(
            "SELECT 1 FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' LIMIT 1", biz, customer))
        if await send_start_menu(cfg, customer, language, returning):
            return
    if GREETING_RE.fullmatch(cleaned) and re.search(r"[^\W\d_]|👋", cleaned) and not collecting:
        # Rule: a message that is only "Hi" / "Hello" gets the greeting reply for this number: place the order on
        # Meesho / Flipkart and share the Order ID, name and charm (Settings > Charm, Colour & Bot), with the start menu
        # (Settings > Bot setting). Not twice in a row, and not right after the WhatsApp app's own automatic greeting
        # or a staff reply.
        reply = await localize_reply(bot_text(GREETING_REPLY), language)
        menu_texts = {rule_text(BOT_RULE.get("menu_text", "")), rule_text(BOT_RULE.get("returning_text", ""))}
        if last_outbound and (last_outbound["body"] or "").strip() in ({reply, bot_text(GREETING_REPLY)} | menu_texts):
            return
        if last_outbound and last_outbound["source"] in ("phone_app", "staff") and                 last_outbound["created_at"] > now_utc() - timedelta(minutes=10):
            return
        returning = bool(await db().fetchval(
            "SELECT 1 FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' LIMIT 1", biz, customer))
        if await send_start_menu(cfg, customer, language, returning):
            return
        await send_wa(cfg, customer, reply)
        return
    if lowered in {"reset", "restart", "start"} or (lowered in RESET_WORDS and not conv and not has_outbound):
        fields = {"_guide_sent": "yes"} if conv and (conv["fields"] or {}).get("_guide_sent") else {}
        await db().execute(UPSERT_CONV_SQL, biz, customer, 0, fields)
        await prompt_for_details(cfg, customer, fields, 0, language)
        return
    # Rule: "what is a charm / show options" gets the charm chart (any time, even if sent before)
    if CHARM_HELP_RE.search(cleaned) and not detect_ids(cleaned) and not charm_given(cleaned):
        no_charm = (conv["fields"] or {}).get("_no_charm") if conv and (conv["fields"] or {}).get("_product") \
            else (await chat_product(biz, customer)).get("_no_charm")
        if not no_charm and not (conv and (conv["fields"] or {}).get("_product")):
            last = await db().fetchrow("SELECT product_name, charm FROM orders WHERE channel=$1 AND customer_phone=$2 "
                                       "ORDER BY created_at DESC LIMIT 1", biz, customer)
            name = (conv["fields"] or {}).get("product_name") if conv else (last["product_name"] if last and not last["charm"] else "")
            no_charm = bool(name and PRO_NAME_RE.match(name)) or any(
                PRO_WORDS_RE.search(m["body"] or "") for m in history if m["direction"] == "in")
        if no_charm:
            await send_wa(cfg, customer, await localize_reply(NO_CHARM_REPLY, language))
            return
        caption = await localize_reply("Please send the number of the charm you'd like.", language)
        if await send_charm_chart(cfg, customer, caption):
            return

    # Rule: once this customer's order is saved, later messages are changes, extra instructions, questions or chat.
    # The bot never restarts the order or asks for the Order ID again (unless they send a different ID / a new order).
    known = await db().fetchrow(
        f"SELECT {ORDER_SELECT} FROM orders WHERE channel=$1 AND customer_phone=$2 AND order_id NOT LIKE 'wa-%' "
        "AND source NOT IN ('screenshot','pending') ORDER BY created_at DESC LIMIT 1", biz, customer)
    if cleaned and not courtesy and not photo_only and not detect_ids(cleaned) and not CHANGE_RE.search(cleaned):
        if DELIVERY_ASK_RE.search(cleaned) and not URGENT_RE.search(cleaned):
            # Owner: "kab aayega": check the date in the Flipkart / Meesho app (by this number's platform)
            await send_wa(cfg, customer, await localize_reply(portal_reply(biz), language))
            return
        if PHOTO_ASK_RE.search(cleaned) and known:
            # Owner: "send photo before dispatch": PHOTO_REPLY, and the label tells the packer
            await flag_query(biz, customer, {"topic": "photo"}, known["order_id"], cleaned)
            await send_wa(cfg, customer, await localize_reply(PHOTO_REPLY, language))
            return
    if cleaned and not courtesy and not photo_only and await chase_open_query(cfg, customer, cleaned, language):
        return
    if cfg.get("staff_inquiries") and not courtesy and not photo_only and await route_staff_inquiry(
        cfg, customer, cleaned, history, known, language
    ):
        return
    conv_id = (conv["fields"] or {}).get("order_id") if conv else ""
    if known and last_outbound and last_outbound["source"] == "bot" and detect_ids(cleaned) and not conv_id:
        asked_about = {norm_id(i) for i in detect_ids(last_outbound["body"])}
        if len(asked_about) > 1 and norm_id(known["order_id"]) in asked_about and not re.sub(r"[\W\d_]|OD", "", cleaned, flags=re.I):
            # their answer to "Which order is this for?": read it together with the change they asked for
            asked = next((m["body"] for m in reversed(history) if m["direction"] == "in" and CHANGE_RE.search(m["body"] or "")), "")
            cleaned = f"{asked}\n{cleaned}" if asked else cleaned
    other_ids = [i for i in detect_ids(cleaned) if not bad_od_id(i) and (not known or norm_id(i) != norm_id(known["order_id"]))]
    waiting_orders = [] if conv_id or other_ids else await open_orders(biz, customer, known)
    if known and (OLDER_ORDER_RE.search(cleaned) or detect_ids(cleaned)):
        waiting_orders = []  # they named the saved order
    if known and len(waiting_orders) == 1 and known["product_name"] and CHANGE_RE.search(cleaned):
        # Rule: a change while a second order is open: ask which order, never guess
        ask = await localize_reply(WHICH_ORDER, language)
        await send_wa(cfg, customer, f"{ask}\n{waiting_orders[0]['order_id']}\n{known['order_id']}")
        return
    if known and len(other_ids) == 1 and ORDER_ID_CHANGED_RE.search(cleaned) and not conv_id:
        await move_to_new_id(cfg, customer, known, other_ids[0], language)
        return
    if known and not other_ids and not conv_id and not s_code and not waiting_orders and not NEW_ORDER_RE.search(cleaned):
        if conv:  # a half-started intake after the order was saved: drop it
            await db().execute("DELETE FROM wa_conversations WHERE business_number_id=$1 AND customer_phone=$2", biz, customer)
        await follow_up(cfg, customer, known, cleaned, history, language)
        return

    is_new = conv is None
    fields: Dict[str, str] = dict(conv["fields"] or {}) if conv else {}
    if len(waiting_orders) == 1 and not fields.get("order_id"):
        # Rule: their order is already here (its screenshot or ID came earlier): the name and charm go on it
        row = waiting_orders[0]
        is_new = False
        if not any(fields.get(k) for k in ("_product", "_no_charm", "_items")):
            fields = {**await chat_product(biz, customer), **fields}
        fields["order_id"] = row["order_id"]
        for k in ("product_name", "charm", "colour", "quantity"):
            if row[k] and not fields.get(k):
                fields[k] = row[k]
    typed = list(dict.fromkeys(i for i in detect_ids("\n".join(
        ln for ln in cleaned.splitlines() if not ln.startswith(SCREENSHOT_NOTE))) if not bad_od_id(i)))
    if (conv_id and fields.get("product_name") and len(typed) == 1 and len(detect_ids(cleaned)) == 1
            and not ids_match(typed[0], conv_id) and not misread_pair(typed[0], conv_id) and not ORDER_ID_CHANGED_RE.search(cleaned)):
        # Rule: another Order ID starts another order. The first one is already in Orders with what they gave for it,
        # and its name never moves to the new one.
        await save_draft(biz, customer, fields)
        fields = {"_guide_sent": "yes"} if fields.get("_guide_sent") else {}
    for m in PRODUCT_NOTE_RE.finditer(cleaned):  # read from an order screenshot
        apply_product(fields, m.group(1).strip(), seen=m.group(2) or "")
    logo_now = False
    if any(line.strip() == "[photo]" for line in cleaned.splitlines()) and fields.get("order_id")             and fields.get("_logo_ok") and not fields.get("charm"):
        fields["charm"] = "logo: sent as image"  # a keychain logo sent as a photo (alone or with other messages)
        logo_now = True
    if photo_only:
        if logo_now:
            await db().execute(UPSERT_CONV_SQL, biz, customer, next_step(fields), fields)
            if next_step(fields) < len(STEP_KEYS) and not (FEWER_FOLLOWUPS and STEP_KEYS[next_step(fields)] == "notes"):
                return
        elif not s_code:
            return  # a photo that isn't an order screenshot: nothing to answer
    step = next_step(fields)

    ids = detect_ids(cleaned)  # order IDs by pattern (also from a screenshot note): works with or without an AI key
    bad_ids = [i for i in ids if bad_od_id(i)]  # Rule: OD + a wrong digit count (misread / mistyped) is never saved
    ids = [i for i in ids if not bad_od_id(i)]  # a correct ID typed in the same messages wins
    if bad_ids and not ids and not fields.get("order_id"):
        fields["_bad_id"] = "yes"
    if order_form.quantity(cleaned):  # a form for 2 or more sets: its sets are kept until the order is saved
        fields["_sets"] = cleaned
        cleaned = order_form.first_set(cleaned)
    # the customer's own words: a screenshot note gives the order ID and product only, never the name or charm
    said = "\n".join(ln for ln in cleaned.splitlines() if not ln.startswith(SCREENSHOT_NOTE) and ln.strip() != "[photo]").strip()
    # Rule: an Order ID your staff typed in this chat counts (they read it from the customer's screenshot)
    partial = fields.get("order_id") and not FULL_ID_RE.fullmatch(fields["order_id"].replace(" ", ""))
    if (not fields.get("order_id") or partial) and not ids:  # a partial ID (from older chats) is replaced too
        for m in reversed(history):
            staff_ids = [i for i in detect_ids(m["body"]) if FULL_ID_RE.fullmatch(i)] if m["direction"] == "out" \
                and m.get("source") in ("staff", "phone_app") else []
            if partial:
                staff_ids = [i for i in staff_ids if norm_id(fields["order_id"]) in norm_id(i)]
            if staff_ids:  # only a complete ID (staff sometimes type part of it first)
                fields["order_id"] = staff_ids[0]
                break
    # Rule: a cut-off screenshot title that fits several sets: the customer's reply picks one ("2", "wallet and pen")
    choice_only = False
    if fields.get("_set_choices") and said:
        picked = pick_set(said, fields) or set_from_words(said, fields)
        if picked:
            choose_set(fields, picked)
            if SET_ONLY_RE.fullmatch(said):  # the whole message was the choice: never read "2" as a charm or name
                step = next_step(fields)
                if missing_questions(fields).strip() if FEWER_FOLLOWUPS else step < len(STEP_KEYS):
                    await db().execute(UPSERT_CONV_SQL, biz, customer, step, fields)
                    await prompt_for_details(cfg, customer, fields, step, language)
                    return
                # Rule: the name and charm came before the set was known: nothing left to ask, save the order now
                choice_only, said = True, ""
    # Rule: item-wise answers ("Wallet pr 47", "Purse pr 100NU SAINI") pick the set and fill each item's name and charm
    answers = item_answers(said) if said and not choice_only and (fields.get("_set_choices") or fields.get("_items")) else []
    if answers:
        apply_item_answers(fields, answers)
        said = item_answer_text(said)
        cleaned = item_answer_text(cleaned) or cleaned
        choice_only = choice_only or not said  # nothing else in the message: never re-read it as a name or charm
    # Rule: the product can also come from the customer's own words ("CA keychain", "wallet")
    if not fields.get("_product"):
        for txt in [said] + [m["body"] for m in reversed(history) if m["direction"] == "in"]:
            if txt and len(txt) < 300 and not txt.startswith(SCREENSHOT_NOTE) and cat.items_in(txt):
                apply_product(fields, txt, from_words=True)
                break
    # Rule: "I ordered only key chain" corrects the item list (the bot never keeps asking for an item they didn't buy)
    said_items = cat.items_in(said) if said and len(said) < 300 else []
    if said_items and fields.get("_items") and ONLY_ITEMS_RE.search(said):
        kept = [i for i in fields["_items"].split(",") if i in said_items
                or (i.endswith("keychain") and any(s.endswith("keychain") for s in said_items))]
        if kept and len(kept) < len(fields["_items"].split(",")):
            names = combo_names(fields)
            apply_product(fields, said, from_words=True)
            kept_name = next((names[i] for i in kept if names.get(i)), "")
            if kept_name:
                fields["product_name"] = kept_name  # the name they already gave for the item they did buy
    step = next_step(fields)
    # labelled details ("name AARAV", "charm no 5") and replies laid out like the shop's numbered list (no AI needed)
    labelled = {**pattern_details(said), **numbered_reply(said, shop_menu(history))} if said else {}
    if not is_new and STEP_KEYS[step] == "notes" and set(labelled) == {"notes"} and not re.search(r"\bnotes?\b", said, re.I):
        labelled = {}  # answering "Any notes?": keep the whole reply ("gift wrap please"), not just the keyword

    def merge(found: Dict[str, str]) -> None:
        for k, v in found.items():
            if k in DETAIL_KEYS and not fields.get(k) and (v or k == "notes"):
                fields[k] = v
        if ids and not fields.get("order_id"):
            fields["order_id"] = ids[0]

    # With an AI key, the AI reads every message in context (any wording, language, several details or a
    # correction). Without one, or if it finds nothing, fall back to patterns and the step-by-step answer.
    turn = await ai_bot_turn(cleaned, None if is_new else STEP_KEYS[step], fields, history, language,
                             product_context(fields)) if ai_ready() and not choice_only else None
    understood, action, answer = turn if turn else (None, "", "")
    # A reference ID in a status question identifies the subject; it isn't a new intake.
    if action == "answer" and not (set(understood) - {"order_id"}):
        await send_wa(cfg, customer, answer)
        return
    step = next_step(fields)
    ready = step >= len(STEP_KEYS) or (FEWER_FOLLOWUPS and STEP_KEYS[step] == "notes")
    # an order ID (typed or read from a screenshot) is never ignored, and neither is a message that completes the order
    # (e.g. "Kada" naming the product: nothing else is needed, so it's saved even if the AI chose to stay quiet)
    if ((action == "silent" and not ids) or (courtesy and not understood)) and not (ready and fields.get("order_id")):
        return
    if not turn and has_outbound and not ids and not labelled and ("?" in cleaned or is_new):
        return
    pens_now = (understood.pop("extra_pens", "") if understood else "") or extra_pens_said(said)
    if pens_now:  # extra pens (Rs 40 each) are kept with the order being collected and saved on it with the details
        fields["_extra_pens"] = merge_extra_pens(fields.get("_extra_pens", ""), pens_now)
    if understood is not None and not understood and not ids:
        # The AI found no order details (off-topic, a question, "thanks"...): save nothing; the bot simply
        # asks its current question again below, so it never strays from taking the order.
        pass
    elif understood:
        # (a colour the customer states is kept for any product, e.g. a silver kada; the bot only never asks for one)
        if understood.get("product_name"):
            understood["product_name"] = keep_emojis(understood["product_name"], said)
        if fields.get("_no_charm") and "logo" not in (understood.get("charm") or "").lower():
            understood.pop("charm", None)  # Rule: no charm on keychains, pens, bracelets... ("CA" there is part of the name)
        if understood.get("charm") and not_a_charm(understood["charm"]):
            understood.pop("charm")  # "Keychain", "N/A", "Doctor keychain": a product or "none", never a charm
            if not fields.get("_product"):
                fields["_no_charm"] = "yes"
        if S_CODE_RE.fullmatch(understood.get("order_id", "") or "x"):
            understood.pop("order_id")
        for k, v in understood.items():
            fields[k] = v  # the AI only returns what this message says, so a new value is a correction
        if ids and not fields.get("order_id"):
            fields["order_id"] = ids[0]
    elif len(said.split()) >= 6:
        merge(labelled)
        if not labelled and not ids and not is_new and STEP_KEYS[step] == "notes":
            fields["notes"] = said[:200]  # a long answer to "Any notes?" (never a whole sentence as an ID/name/charm)
    elif any(not step_filled(fields, k) for k in labelled):
        merge(labelled)  # a short message with labelled details still missing, e.g. "name AARAV, heart charm"
    elif is_new and not re.search(r"\d", cleaned):
        pass  # first contact with a short non-ID message: just greet below
    else:
        # Plain answers. Several lines (or several quick messages read together) answer the next questions in turn.
        if not said:
            merge({})  # only a screenshot: take its order ID
        for line in [ln.strip() for ln in said.splitlines() if ln.strip()]:
            step = next_step(fields)
            if step >= len(STEP_KEYS):
                break
            current = STEP_KEYS[step]
            line_ids = detect_ids(line)
            if current == "order_id":
                if line_ids:
                    fields["order_id"] = line_ids[0]
                elif re.fullmatch(r"(?=[\w-]*\d)[A-Za-z0-9_-]{8,}", line):
                    fields["order_id"] = line  # an ID in a format we don't know: take it as typed
                else:
                    break  # e.g. "ok": the bot simply asks for the Order ID again
            elif current == "notes" and line.lower().strip(" !.") in SKIP_WORDS:
                fields["notes"] = ""
            elif current in ("product_name", "charm") and (len(line.split()) > 5 or "?" in line):
                break  # a sentence or question isn't a name/charm: ask again instead of saving it
            else:
                fields[current] = line

    if fields.get("order_id") and too_short_for_id(fields["order_id"]):
        fields.pop("order_id")  # Rule: a phone number ("AB9000012345") is never an Order ID; the bot asks for it again
    if fields.get("order_id") and bad_od_id(fields["order_id"]):
        fields.pop("order_id")  # Rule: OD + 17/19 digits never matches a label: use a correct ID from the messages, or ask
        if ids:
            fields["order_id"] = ids[0]
        else:
            fields["_bad_id"] = "yes"
    if fields.get("order_id"):
        fields.pop("_bad_id", None)
        fields["order_id"] = await settle_order_id(biz, customer, fields["order_id"])
    details_open = bool(fields.get("_set_choices") or fields.get("_set_staff")
                        or (fields.get("_items") and not step_filled(fields, "product_name")))
    if not details_open and (ids or not re.search(r"\b(?:new|another|second)\s+order\b", cleaned, re.I)) and (
            not conv or fields.get("order_id") or not any((conv["fields"] or {}).get(k) for k in DETAIL_KEYS)):
        # (Rule: never "details updated" while the set is unanswered or an item has no name: the bot asks instead)
        late, out_note = dict(fields), ""
        apply_charm(late)
        if late.get("_charm_out"):  # an out-of-stock charm is never saved: the other details are, and we ask for another
            out_note = await localize_reply(charm_out_note([int(n) for n in late["_charm_out"].split(",")],
                                                           [n for n in (late.get("_charm_out_for") or "").split(" | ") if n]), language)
            if late.get("_charm_keep") and set(late["_charm_keep"].split(" | ")) != {"-"} and len(name_parts(late.get("product_name") or "")) > 1:
                late["charm"] = late["_charm_keep"]
        else:
            late = fields
        updated = await fill_late_details(biz, customer, late, corrections=(understood or labelled) if ids else ())
        if updated:
            shown = await save_form_sets(biz, customer, updated["order_id"], fields.get("_sets") or "")
            if shown:
                out_note = "\n\n".join(filter(None, (sets_text(shown), shown["check"], out_note)))
            if conv:
                await db().execute("DELETE FROM wa_conversations WHERE business_number_id=$1 AND customer_phone=$2",
                                   biz, customer)
            template = await localize_reply(_updated_order_reply, language)
            confirmation = fill_template(template, {"order_id": updated["order_id"]})
            if fields.get("_extra_pens"):
                out_note = "\n\n".join(filter(None, (out_note, await save_extra_pens(row_dict(updated), fields["_extra_pens"], language))))
            await send_wa(cfg, customer, "\n\n".join(filter(None, (answer, confirmation, out_note))))
            if shown and shown.get("extra"):
                await ask_extra_payment(cfg, customer, updated["order_id"], language)
            return

    if fields.get("_charm_pick") and not fields.get("charm") and said:
        picked = [int(x) for x in re.findall(r"\b\d{1,2}\b", said) if x in fields["_charm_pick"].split(",")]
        if picked:  # "3" after "Which crown? 2, 3 or 4"
            fields["charm"] = str(picked[0])
    professional_keychain(fields, [said] + [m["body"] for m in history if m["direction"] == "in"])
    if fields.get("order_id"):
        fields["order_id"] = re.sub(r"^\s*OD(?=\d{8})", "", fields["order_id"], flags=re.I)  # numbers only, like the saved orders
    apply_charm(fields)  # chart charm -> "52 (Om)"; "crown" -> ask 2, 3 or 4
    step = next_step(fields)
    if step >= len(STEP_KEYS) or (FEWER_FOLLOWUPS and STEP_KEYS[step] == "notes"):
        base = {
            "order_id": fields.get("order_id") or f"wa-{uuid.uuid4().hex[:8]}",
            "product_name": fields.get("product_name", ""),
            "charm": fields.get("charm", ""),
            "notes": fields.get("notes", ""),
            "colour": fields.get("colour", ""),
            "quantity": fields.get("quantity", ""),
            "caption": clean_caption(fields.get("caption", "")),
            "source": "whatsapp",
            "channel": biz,
            "customer_phone": customer,
            "order_date": fields.get("order_date"),
        }
        pre_id = await db().fetchval(
            "SELECT id FROM orders WHERE channel=$1 AND customer_phone=$2 AND source IN ('screenshot','pending') "
            "AND regexp_replace(upper(regexp_replace(order_id,'[^A-Za-z0-9]','','g')),'^OD(?=[0-9])','')=$3 ORDER BY created_at LIMIT 1",
            biz, customer, norm_id(base["order_id"]))

        async def save_row(data):
            nonlocal pre_id
            data = {**data, "product_name": capitalize_engraving_name(data["product_name"])}
            data["charm"] = piece_charms(data["product_name"], data["charm"])
            if pre_id:  # the order saved from the screenshot: fill it in
                oid, pre_id = pre_id, None
                row = await db().fetchrow(
                    f"UPDATE orders SET product_name=$2, charm=$3, notes=$4, colour=$5, "
                    f"quantity=CASE WHEN $6 <> '' THEN $6 ELSE quantity END, order_date=COALESCE($7, order_date), source='whatsapp', "
                    f"caption=$8, extra_charms=$9 WHERE id=$1 RETURNING {ORDER_SELECT}",
                    oid, data["product_name"], data["charm"], data["notes"], data["colour"], data["quantity"],
                    parse_order_date(data.get("order_date")) if data.get("order_date") else None,
                    data.get("caption", ""), data.get("extra_charms", ""))
                return row_dict(row)
            return await insert_order(data)

        names = combo_names(fields) if fields.get("_items") else {}
        waiting: List[str] = []  # extra charms that need the Rs 20 payment first
        # Several order screenshots in one go (3 keychains ordered separately): one order per Order ID. When the
        # customer sent as many names as orders, each order gets its own name in that order; otherwise the names are
        # noted on each order for staff to assign.
        shot_ids = list(dict.fromkeys(
            norm_id(i) for ln in cleaned.splitlines() if ln.startswith(SCREENSHOT_NOTE) for i in detect_ids(ln)))
        if len(shot_ids) > 1 and not names:
            name_list = [x.strip() for x in re.split(r"\s*(?:\||\n|/|,|;)\s*", fields.get("product_name", "")) if x.strip()]
            paired = len(name_list) == len(shot_ids)
            lines, first = [], None
            for k, oid in enumerate(shot_ids):
                one = {**base, "order_id": oid, "product_name": capitalize_engraving_name(name_list[k]) if paired else "",
                       "notes": base["notes"] if paired else "; ".join(filter(None, (
                           f"Names given for {len(shot_ids)} orders: {fields.get('product_name', '')}", base["notes"])))}
                pid = await db().fetchval(
                    "SELECT id FROM orders WHERE channel=$1 AND customer_phone=$2 AND source IN ('screenshot','pending') "
                    "AND regexp_replace(upper(regexp_replace(order_id,'[^A-Za-z0-9]','','g')),'^OD(?=[0-9])','')=$3 LIMIT 1", biz, customer, oid)
                if pid:
                    row = row_dict(await db().fetchrow(
                        f"UPDATE orders SET product_name=$2, charm=$3, notes=$4, source='whatsapp' WHERE id=$1 RETURNING {ORDER_SELECT}",
                        pid, one["product_name"], one["charm"], one["notes"]))
                else:
                    row = await insert_order(one)
                first = first or row
                lines.append(f"{row['order_id']}: {row['product_name'] or '(name to be confirmed)'}")
            order = {**first, "order_id": ", ".join(o.split(":")[0] for o in lines), "product_name": "\n" + "\n".join(lines)}
        elif names:  # a combo: one row per item, same order ID, so each item's name (and charm) prints on the label
            item_charms = combo_charms(fields)
            saved_rows = []
            for item in fields["_items"].split(","):
                charm, extra_c = limit_charms(item_charms.get(item, "") if item_takes_charm(item) else "",
                                              item, engraving.caption_cover(base) and item == "passport cover")
                if extra_c:
                    waiting.append(f"{item_label(item)}: {extra_c}")
                saved_rows.append(await save_row({
                    **base, "product_name": names.get(item, ""), "charm": charm, "extra_charms": extra_c,
                    "caption": base["caption"] if item == "passport cover" else "",
                    "colour": base["colour"] if item in cat.COLOUR_CHANGE_OK else "",
                    "notes": "; ".join(filter(None, (f"Item: {item_label(item)}", base["notes"]))),
                }))
            order = dict(saved_rows[0])
            order["product_name"] = " | ".join(
                f"{item_label(i)}: {r['product_name']}" for i, r in zip(fields["_items"].split(","), saved_rows)
            )
            order["charm"] = " | ".join(f"{item_label(i)}: {r['charm']}" for i, r in zip(fields["_items"].split(","), saved_rows)
                                        if r.get("charm"))
            order["notes"] = base["notes"]
        else:
            items = cat.items_in(fields.get("_product") or "")
            one = items[0] if len(items) == 1 else ""
            charm = piece_charms(base["product_name"], base["charm"])
            each, people = charm.split(" | "), name_parts(base["product_name"])
            if len(people) > 1 and len(each) == len(people):  # the free charms count for every piece, not for the order
                split = [limit_charms(x, one, engraving.caption_cover(base)) for x in each]
                charm, extra_c = " | ".join(x for x, _ in split), "; ".join(f"{who}: {x}" for who, (_, x) in zip(people, split) if x)
            else:
                charm, extra_c = limit_charms(base["charm"], one, engraving.caption_cover(base))
            if extra_c:
                waiting.append(extra_c)
            notes = base["notes"]
            if len(items) == 1 and items[0] in ("metal pen", "glitter pen", "pen", "diary", "kada"):
                notes = "; ".join(filter(None, (f"Item: {item_label(items[0])}", notes)))
            order = await save_row({**base, "notes": notes, "charm": charm, "extra_charms": extra_c})
        await db().execute(
            "DELETE FROM wa_conversations WHERE business_number_id = $1 AND customer_phone = $2", biz, customer
        )
        shown = await save_form_sets(biz, customer, order["order_id"], fields.get("_sets") or "")
        one = shown if shown and shown.get("one") else None
        if shown:  # Owner (20 Dec 2026): a form for 2 or more sets: each set's own name and charm
            order = {**order, **{k: shown[k] for k in ("product_name", "charm", "quantity")}}
        if one:  # Owner (23 Dec 2026): one set as the form was filled, each item with its own colour
            order["colour"] = one["colour"] or order.get("colour") or ""
            if one["extra"]:
                waiting.append("form")
        template = bot_text("thank_you")
        if shown and not one or fields.get("_no_charm") and not order.get("charm"):
            template = re.sub(r"\n[^\n]*\{charm\}[^\n]*", "", template)  # no "Charm: -" line: it makes customers ask
        extra = []
        for field, title in (("colour", "Colour"), ("quantity", "Quantity")):
            if order.get(field):
                extra.append((field, title))
        template = template.replace("{extra}", "".join(f"\n{title}: {{{field}}}" for field, title in extra))
        summary = fill_template(
            await localize_reply(template, language),
            {
                "shop_name": (SETTINGS.get("shop") or {}).get("shop_name", ""),
                "order_id": order["order_id"],
                "name": "\n" + sets_text(shown) if shown and not one else order["product_name"] or "-",
                "charm": charms_by_name(order["product_name"], order["charm"]) or "-",
                "notes": order["notes"] or "-",
                "colour": order.get("colour") or "-",
                "quantity": order.get("quantity") or "-",
            },
        )
        if shown and shown["check"]:
            summary += "\n" + shown["check"] + ". " + await localize_reply(OFF_CHART_REPLY, language)
        if order.get("caption"):
            summary += "\nCaption: " + order["caption"].replace("\n", " / ")
        if fields.get("_extra_pens") and order.get("id"):
            summary += "\n\n" + await save_extra_pens(order, fields["_extra_pens"], language)
        if waiting:  # Rule: extra charms are Rs 20 each, added after staff confirm the payment
            summary += "\n\n" + await localize_reply(EXTRA_CHARM_NOTE, language)
        if BOT_RULE.get("saved_text") and BOT_RULE["saved_text"] not in summary:  # Rule (BOT Rule sheet)
            summary += "\n\n" + await localize_reply(BOT_RULE["saved_text"], language)
        if answer:
            summary = answer + "\n\n" + summary
        from_form = any(line.strip() == "Order form" for line in text.splitlines())
        # Owner: a filled form is confirmed with an "Edit details" button on the same message (then the follow
        # buttons); anything else gets the summary as text. Never the example picture with the saved summary.
        if not (from_form and len(summary) <= 1000 and await send_order_form(
                cfg, customer, summary, order["order_id"], order["product_name"] or "", order["charm"] or "", edit=True)):
            await send_wa(cfg, customer, summary)
        # Rule (BOT Rule sheet): the form after every Order ID, with the saved details filled in to check or change
        # (not when the details just came from the form)
        if order_form_id(cfg) and not from_form \
                and not await form_sent_for(biz, customer, order["order_id"]):
            await send_order_form(cfg, customer, await localize_reply(BOT_RULE.get("form_saved_text") or "", language)
                                  or "Tap Fill details to check your details.", order["order_id"],
                                  order["product_name"] or "", order["charm"] or "")
        if waiting or order.get("extra_pens"):  # Owner (19 Dec 2026): the extras on their own, with the payment QR
            await ask_extra_payment(cfg, customer, order["order_id"], language)
        return

    if s_code and not fields.get("order_id"):
        answer = "\n\n".join(filter(None, (answer, await localize_reply(S_CODE_REPLY, language))))
        fields.pop("_guide_sent", None)  # show the Order ID picture again
    await db().execute(UPSERT_CONV_SQL, biz, customer, step, fields)
    # Rule: once the Order ID is known it's in Orders straight away ("in progress"), so staff and Label Studio see
    # it even if the customer stops replying; the bot fills in the rest when it arrives.
    # Each detail is saved as it comes: a name is never kept waiting for the charm.
    await save_draft(biz, customer, fields)
    if not fields.get("order_id") and fields.get("product_name") and await open_orders(biz, customer):
        await schedule_read(biz, customer)  # several orders are open: the whole chat tells which one the name is for
    await prompt_for_details(cfg, customer, fields, step, language, answer)


async def save_draft(label: str, customer: str, fields: Dict[str, str]) -> None:
    """Put what the bot has so far on the order ("in progress"). A correction replaces the earlier draft value;
    an order that is already complete is never touched."""
    oid = fields.get("order_id") or ""
    if not oid or oid.startswith("wa-") or S_CODE_RE.fullmatch(oid) or bad_od_id(oid):
        return
    got = {k: (fields.get(k) or "")[:2000] for k in ("product_name", "charm", "colour", "quantity") if fields.get(k)}
    if fields.get("_charm_pick"):
        got.pop("charm", None)  # "crown" fits several numbers: not a charm yet
    row = await save_extracted_order(label, customer, {"order_id": oid, "source": "pending", **got})
    if row and row.get("source") in PARTIAL_SOURCES:
        if got.get("product_name"):
            got["product_name"] = capitalize_engraving_name(got["product_name"])
        if got.get("charm"):
            got["charm"] = piece_charms(got.get("product_name") or row.get("product_name") or "", got["charm"])
        changed = {k: v for k, v in got.items() if v != (row.get(k) or "")}
        if changed:
            sets = ", ".join(f"{k}=${i}" for i, k in enumerate(changed, 2))
            await db().execute(f"UPDATE orders SET {sets} WHERE id=$1", row["id"], *changed.values())


NEW_ORDER_RE = re.compile(r"\b(?:new|another|second|2nd|one more|ek aur|dusra)\s+order\b", re.I)
