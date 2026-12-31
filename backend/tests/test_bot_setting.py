"""Settings > Bot setting: the BOT Rule is read, checked, saved and used (start menu on Hi, menu replies, the edit
option only while the label isn't made). Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_bot_setting.py
"""
import json
import asyncio
import os
import secrets
import sys
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_bot_setting"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "BOT_REPLY_WAIT_SECONDS": "0", "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "",
                   "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


async def drop():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        await conn.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    finally:
        await conn.close()


asyncio.run(drop())

import catalogue as cat  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


sent = []


class Resp:
    status_code = 200

    def json(self):
        return {"messages": [{"id": f"wamid.T{len(sent)}"}]}


async def fake_post(cfg, path, body):
    sent.append(body)
    return Resp()


server.wa_post = fake_post


async def fake_guide(cfg, customer, caption, note=server.GUIDE_NOTE):
    sent.append({"type": "image", "guide": "\n\n".join(filter(None, (note, caption)))})
    return True


server.send_order_guide = fake_guide
SHOP = "Test Shop Meesho"
CFG = {"logical_id": SHOP, "label": SHOP, "provider": "meta", "phone_id": "1", "token": "x", "active": True}

try:
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                     json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        H = {"Authorization": f"Bearer {tok}"}

        print("The Bot setting page reads and saves the BOT Rule")
        got = c.get("/api/settings/bot-rule", headers=H).json()
        check([x["title"] for x in got["rule"]["categories"]][:3] == ["Wallet", "Passport cover", "Pen"] and len(got["rule"]["categories"]) == 16,
              "the sheet's 16 categories, in its order")
        check(len(got["rule"]["rule_text"]) == 7 and "Delivery time" in [m["title"] for m in got["rule"]["menu"]],
              "the rule text and the start menu are there")
        check(set(got["extras"]) == {"paid", "name", "none", "sides", "caption"} and "numbers" in got["form"], "extras choices and the form's state")
        rule = got["rule"]
        bad = {**rule, "categories": rule["categories"] + [{"title": "wallet"}]}
        r = c.put("/api/settings/bot-rule", headers=H, json={"rule": bad})
        check(r.status_code == 400 and "Two categories" in r.json()["detail"], "a duplicate category is refused with a reason", r.text)
        new = {**rule, "instructions": "Always thank the customer.",
               "categories": [{**x, "extras": "paid"} if x["title"] == "Pen" else x for x in rule["categories"]]
               + [{"title": "Bottle", "description": "Steel", "items": "Bottle", "names": 1, "charms": 0, "extras": "none", "remarks": ""}],
               "menu": rule["menu"] + [{"id": "", "title": "Gift wrap", "reply": "Gift wrap is Rs 30."}]}
        saved = c.put("/api/settings/bot-rule", headers=H, json={"rule": new}).json()["rule"]
        check(saved["categories"][-1]["title"] == "Bottle" and saved["menu"][-1]["id"] == "opt7", "a new category and menu option are saved")
        check("pen" not in cat.NO_EXTRA and "bottle" in cat.NO_EXTRA, "the change applies at once (pen now takes paid extras)")
        check("Always thank the customer." in server.bot_rule.ai_text(server.BOT_RULE), "the instructions reach the bot")
        c.portal.call(server.load_settings)
        check(server.BOT_RULE["categories"][-1]["title"] == "Bottle", "kept after a restart")
        check("Bottle" in server.order_form.flow_text(server.BOT_RULE["categories"]), "the form gets the new category")

        print("Hi gets the start menu; a picked option gets its reply")
        server.chat_platform.set("Meesho")

        def titles_of(m):
            return [r["title"] for r in m["interactive"]["action"]["sections"][0]["rows"]]

        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Hi")
        menu = sent[-1].get("interactive") or {}
        check(menu.get("type") == "list" and titles_of(sent[-1]) == ["Share Order ID", "Bulk order", "Delivery time", "Other queries", "Gift wrap"],
              "a new customer's menu", sent[-1])
        check("Meesho" in menu["body"]["text"] and "{platform}" not in menu["body"]["text"], "the number's marketplace is named", menu["body"])
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Hi")
        check(len(sent) == n, "never the same menu twice in a row")
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Delivery time")
        check(sent[-1]["type"] == "text" and "Meesho app" in sent[-1]["text"]["body"], "Delivery time: track in the Meesho app", sent[-1])
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Gift wrap")
        check(sent[-1]["text"]["body"] == "Gift wrap is Rs 30.", "a new option's own reply")

        print("Other queries: pick the kind, type it, it goes to staff")
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Other queries")
        check(sent[-1]["type"] == "interactive" and "Missing item" in titles_of(sent[-1])
              and sent[-1]["interactive"]["action"]["sections"][0]["rows"][1]["id"] == "query_missing", "the list of query kinds", sent[-1])
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Missing item")
        check(sent[-1]["text"]["body"] == server.BOT_RULE["query_ask"], "asks them to type it")
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "My pen was not in the parcel")
        row = c.portal.call(server.db().fetchrow, "SELECT inquiry_status, inquiry_reason, inquiry_message FROM wa_contacts "
                                                  "WHERE number_label=$1 AND customer_phone=$2", SHOP, "919000000777")
        check(row and row["inquiry_status"] == "open" and row["inquiry_reason"] == "order_problem"
              and row["inquiry_message"] == "Missing item: My pen was not in the parcel", "passed to staff with its kind", row)
        check(sent[-1]["text"]["body"] == server.BOT_RULE["query_done"], "and the customer is told", sent[-1])

        print("With a live form: every new chat starts with the menu; the form after every Order ID")
        # an older published form while a newer draft waits: every key IT declares (a missing one breaks its 2nd screen)
        server.ORDER_FORMS[SHOP] = {"live_id": "1111", "draft_id": "1212", "draft_status": "DRAFT"}
        c.portal.call(server.send_order_form, CFG, "919000000554", "Q", "357900001111222288", "Wallet: Asha", "12")
        data = sent[-1]["interactive"]["action"]["parameters"]["flow_action_payload"]["data"]
        check(list(data) == server.PRE_COLOUR_KEYS and data["order_id"] == "357900001111222288" and data["a_name"] == "Asha"
              and data["a_charm"] == "12" and "a_colour" not in data, "an older live form gets all its own keys, filled in", data)
        server.ORDER_FORMS[SHOP] = {"live_id": "1111", "draft_id": "1212", "draft_status": "DRAFT", "live_keys": server.order_form.ALL_KEYS}
        c.portal.call(server.send_order_form, CFG, "919000000554", "Q", "357900001111222289", "Wallet: Asha", "12")
        data = sent[-1]["interactive"]["action"]["parameters"]["flow_action_payload"]["data"]
        check(list(data) == server.order_form.ALL_KEYS, "the live form's saved keys are used while a newer draft waits", list(data)[:6])
        server.ORDER_FORMS[SHOP] = {"live_id": "2222", "draft_id": "2222", "draft_version": server.hashlib.sha256(server.order_form.flow_text(server.BOT_RULE["categories"], server.charm_chart_b64()).encode("utf-8")).hexdigest()[:16]}
        c.portal.call(server.handle_bot_message, CFG, "919000000555", "I ordered a wallet")
        check(sent[-1]["type"] == "interactive" and titles_of(sent[-1])[0] == "Share Order ID", "any first message gets the start menu", sent[-1])
        c.portal.call(server.handle_bot_message, CFG, "919000000555", "Share Order ID")
        p = sent[-1]["interactive"]
        check(p["type"] == "flow" and p["action"]["parameters"]["flow_action_payload"]["data"]["order_id"] == ""
              and server.FORM_MARK in c.portal.call(server.db().fetchval,
                  "SELECT body FROM wa_messages WHERE customer_phone='919000000555' ORDER BY created_at DESC LIMIT 1"),
              "Share Order ID: the form opens on the Order ID, and Chats shows the form went", p)
        check(sent[-2].get("guide", "").startswith(server.ID_GUIDE_NOTE) and "screenshot" not in sent[-2]["guide"],
              "Share Order ID: the Order ID example picture goes first, with no screenshot request", sent[-2])
        print("A menu tap between other quick messages still opens the form")
        def form_of(m):
            i = m.get("interactive") or {}
            return i["action"]["parameters"]["flow_action_payload"]["data"] if i.get("type") == "flow" else None
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000000561", "name Asha\nShare Order ID\ncharm no 14")
        got = form_of(sent[-1])
        check(got and got["order_id"] == "" and got["a_name"] == "Asha" and got["a_charm"].startswith("14") and len(sent) == n + 2,
              "name, tap and charm read together: the form with the name and charm filled in", sent[n:])
        kept = c.portal.call(server.db().fetchval, "SELECT fields FROM wa_conversations WHERE customer_phone='919000000561'")
        check(kept["product_name"] == "Asha" and kept["charm"].startswith("14"), "the typed name and charm are kept", kept)
        c.portal.call(server.handle_bot_message, CFG, "919000000562", "Hi\nShare Order ID\nMain Road, Sample Nagar, 100001")
        got = form_of(sent[-1])
        check(got and got["a_name"] == "" and got["a_charm"] == "", "Hi and an address with the tap: a blank form", sent[-1])
        c.portal.call(server.handle_bot_message, CFG, "919000000563", "Share Order ID\nShare Order ID")
        check(form_of(sent[-1]) is not None, "tapped twice: one form", sent[-1])
        c.portal.call(server.handle_bot_message, CFG, "919000000564", "Share Order ID\n357900001111222233\nname Ravi")
        got = form_of(sent[-1])
        check(got and got["order_id"] == "357900001111222233" and got["a_name"] == "Ravi",
              "the tap with an Order ID typed: the form with that Order ID", sent[-1])
        check(server.form_tap("Order form\nOrder ID: 1\nNew order")[0] is None and server.form_tap("I want to share order id")[0] is None
              and server.form_tap("Bulk order\n50 pens")[0] is None, "a filled form, a sentence and other options are not form taps")
        n = len(sent)
        c.portal.call(server.send_order_form, CFG, "919000000555", "Q", "357900001111222289")
        check(len(sent) == n + 1 and sent[-1]["type"] == "interactive", "a form with the Order ID filled in gets no example picture", sent[n:])
        server.chat_rule_mode.set(True)
        check("screenshot" not in server.bot_text("ask_order_id").lower(), "the Order ID question asks no screenshot",
              server.bot_text("ask_order_id"))
        server.chat_rule_mode.set(False)
        fields = {"order_id": "357900001111222277", "product_name": "Wallet: Asha | Diary: Ravi"}  # the charm still to come
        c.portal.call(server.prompt_for_details, CFG, "919000000556", fields, 1)
        p = sent[-1]["interactive"]
        data = p["action"]["parameters"]["flow_action_payload"]["data"]
        check(p["type"] == "flow" and data["order_id"] == "357900001111222277" and data["a_name"] == "Asha" and "Ravi" in (data.get("b_name"), data.get("a_s2_name")),
              "after the Order ID: the form, with what they typed filled in", data)
        n = len(sent)
        c.portal.call(server.prompt_for_details, CFG, "919000000556", dict(fields, _form_sent=""), 1)
        check(len(sent) == n + 1 and sent[-1]["type"] != "interactive", "the form goes once per order", sent[-1])

        print("A filled form: confirmed with an Edit details button, never the form again (owner, 18 Dec 2026)")
        n = len(sent)
        c.portal.call(server.prompt_for_details, CFG, "919000000559", {
            "order_id": "357900001111222233", "product_name": "Wallet: Asha",
            "_product": "Order form\nOrder ID: 357900001111222233\nWallet - Name: Asha, Charm: Hhdh"}, 1)
        check(len(sent) == n + 1 and (sent[-1]["type"] != "interactive" or sent[-1]["interactive"]["type"] != "flow"),
              "a filled form with a charm that isn't a number: only the question, not the form again", sent[n:])
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000000560",
                      "Order form\nOrder ID: 357900001111222244\nWallet - Name: Asha, Charm: 12, Colour: Black")
        flows = [x for x in sent[n:] if x["type"] == "interactive" and x["interactive"]["type"] == "flow"]
        body = flows[0]["interactive"]["body"]["text"] if flows else ""
        check(len(flows) == 1 and flows[0]["interactive"]["action"]["parameters"]["flow_cta"] == "Edit details"
              and "357900001111222244" in body and "Asha" in body
              and flows[0]["interactive"]["action"]["parameters"]["flow_action_payload"]["data"]["a_name"] == "Asha",
              "the saved order is confirmed on one message with an Edit details button", [x.get("interactive", x.get("text")) for x in sent[n:]])
        check(sent[-1]["type"] == "interactive" and sent[-1]["interactive"]["type"] == "cta_url",
              "then the Follow button", sent[-1])
        check(server.EDIT_MARK in c.portal.call(server.db().fetchval,
              "SELECT string_agg(body, ' ') FROM wa_messages WHERE customer_phone='919000000560'"), "Chats shows the edit form went")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000000560",
                      "Order form\nOrder ID: 357900001111222244\nWallet - Name: Ravi, Charm: 12, Colour: Black")
        flows = [x for x in sent[n:] if x["type"] == "interactive" and x["interactive"]["type"] == "flow"]
        check(len(flows) == 1 and flows[0]["interactive"]["action"]["parameters"]["flow_cta"] == "Edit details"
              and "Ravi" in flows[0]["interactive"]["body"]["text"],
              "an edit made in the form: the update, with the Edit details button again", [x.get("interactive", x.get("text")) for x in sent[n:]])

        print("A form for 2 or more sets (owner, 20 Dec 2026)")
        orders = lambda oid: [dict(r) for r in c.portal.call(server.db().fetch,  # noqa: E731
                              "SELECT product_name, charm, quantity, notes, extra_charms FROM orders WHERE order_id=$1 ORDER BY created_at, notes", oid)]
        form = lambda oid, *lines: "\n".join(["Order form", *lines[:1], f"Order ID: {oid}", *lines[1:]])  # noqa: E731
        def last_flow(n):
            f = [x for x in sent[n:] if x["type"] == "interactive" and x["interactive"]["type"] == "flow"]
            return f[-1]["interactive"] if f else {"body": {"text": ""}, "action": {"parameters": {"flow_action_payload": {"data": {}}}}}
        oid, n = "357900001111222255", len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000000571", form(oid, "Quantity: 3", "Wallet - Name: Asha, Charm: 12",
                      "Set 2: Wallet - Name: Ravi, Charm: 5", "Set 3: Wallet - Name: same as Set 1, Charm: same as Set 1"))
        got, f = orders(oid), last_flow(n)
        check(len(got) == 1 and got[0]["product_name"] == "Asha | Ravi | Asha" and [x.split(" ")[0] for x in got[0]["charm"].split(" | ")] == ["12", "5", "12"]
              and got[0]["quantity"] == "3" and not got[0]["extra_charms"], "3 sets of one item: saved set by set, nothing extra", got)
        data = f["action"]["parameters"]["flow_action_payload"]["data"]
        check("Set 2: Ravi, charm 5" in f["body"]["text"], "the customer sees every set", f["body"]["text"])
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000000571", form(oid, "Quantity: 2", "Wallet - Name: Asha, Charm: 12",
                      "Set 2: Wallet - Name: Meena, Charm: 99"))
        got = orders(oid)
        check(len(got) == 1 and got[0]["product_name"] == "Asha | Meena" and got[0]["quantity"] == "2" and "Check charm: Set 2 - 99" in got[0]["notes"],
              "edited to 2 sets; a charm off the chart is noted, not saved", got)
        check("1 to 55" in last_flow(n)["body"]["text"], "and the customer is asked for another charm", last_flow(n)["body"]["text"])
        oid = "357900001111222266"
        c.portal.call(server.handle_bot_message, CFG, "919000000572", form(oid, "Quantity: 2", "Wallet - Name: Asha, Charm: 12",
                      "Pen - Name: Dev", "Set 2: Wallet - Name: Ravi, Charm: 5", "Set 2: Pen - Name: Om"))
        got = {("Pen" if "pen" in r["notes"].lower() else "Wallet"): r for r in orders(oid)}
        check(len(orders(oid)) == 2 and got["Wallet"]["product_name"] == "Asha | Ravi" and got["Pen"]["product_name"] == "Dev | Om"
              and got["Wallet"]["charm"].startswith("12") and not got["Pen"]["charm"], "a combo: one row per item, each with its sets", orders(oid))

        print("Extras, colours and combos exactly as the form was filled (owner, 23 Dec 2026)")
        real_qr, qrs = server.send_gift_qr, []

        async def fake_qr(cfg, customer, caption):
            qrs.append((customer, caption))
            return True
        server.send_gift_qr = fake_qr
        full = lambda oid: [server.row_dict(r) for r in c.portal.call(server.db().fetch,  # noqa: E731
                            f"SELECT {server.ORDER_SELECT} FROM orders WHERE order_id=$1 ORDER BY created_at, notes", oid)]
        fill = lambda phone, oid, **a: c.portal.call(server.handle_bot_message, CFG, phone, server.order_form.reply_text(  # noqa: E731
            json.dumps({"order_id": oid, "qty": "1", "mode": "single", **a}), server.BOT_RULE["categories"]))
        box = lambda oid, title: " / ".join(str(x) for x in server.product_stamp(full(oid), title, 1, None)[1])  # noqa: E731
        oid, who = "357900001111222277", "919000000581"
        n = len(sent)
        fill(who, oid, a_item="Wallet", a_name="Asha", a_charm="12", a_xname="Ravi", a_xcharm="5", a_colour="Black")
        got = full(oid)
        check(len(got) == 1 and got[0]["product_name"] == "Asha | Ravi" and got[0]["extra_names"] == "Ravi" and got[0]["charm"].startswith("12")
              and got[0]["extra_charms"].startswith("5") and got[0]["colour"] == "Black", "extra name and charm wait on the order", got)
        check(len(qrs) == 1 and qrs[0][0] == who and "\u20b940" in qrs[0][1] and "Ravi" in qrs[0][1] and "payment screenshot" in qrs[0][1],
              "the QR goes once: Rs 40 for both, asking for the payment screenshot", qrs)
        data = last_flow(n)["action"]["parameters"]["flow_action_payload"]["data"]
        check(data["qty"] == "1" and data["a_name"] == "Asha", "Edit details still says 1 set (the extra is not a second set)", data)
        b = box(oid, "Wallet for men")
        check("Name - Asha, Ravi (extra)" in b and "(extra)" in b.split("Charm - ")[1] and "Colour - Black" in b, "label: extras marked, colour shown", b)
        fill(who, oid, a_item="Wallet", a_name="Asha", a_charm="12", a_colour="Brown")
        got = full(oid)
        check(got[0]["extra_names"] == "Ravi" and got[0]["product_name"] == "Asha | Ravi" and got[0]["colour"] == "Brown" and len(qrs) == 1,
              "the form again without extras: they stay, no second QR", (got, qrs))
        r = c.post(f"/api/inbox/staff-inquiries/{SHOP}/{who}/payment", headers=H, json={"confirm": True})
        b = box(oid, "Wallet for men")
        check(r.status_code == 200 and "Ravi (paid for extra)" in b and "(extra)" not in b, "Payment received: paid on the label", (r.text, b))
        oid, who = "357900001111222278", "919000000584"
        fill(who, oid, a_item="Wallet", a_name="Asha", a_charm="12", a_xname="Ravi")
        c.post(f"/api/inbox/staff-inquiries/{SHOP}/{who}/payment", headers=H, json={"confirm": False})
        check(len(qrs) == 2 and "\u20b920" in qrs[1][1] and full(oid)[0]["product_name"] == "Asha", "Not paid: the extra name is dropped", full(oid))
        oid, who = "357900001111222288", "919000000582"
        fill(who, oid, mode="combo2", a_item="Wallet", a_name="Asha", a_charm="12", a_colour="Black", b_item="Diary", b_name="Ravi", b_colour="Red")
        got = {("Diary" if "Diary" in r["notes"] else "Wallet"): r for r in full(oid)}
        check(len(full(oid)) == 2 and got["Wallet"]["product_name"] == "Asha" and got["Diary"]["product_name"] == "Ravi"
              and got["Wallet"]["colour"] == "Black" and got["Diary"]["colour"] == "Red" and not got["Diary"]["charm"],
              "combo: every item keeps its own name, charm and colour", full(oid))
        b = box(oid, "[set: wallet, diary] Combo")
        check("Name - Ravi" in b and "Colour - Black" in b and b.count("Colour - ") == 2, "combo label: a colour on each item", b)
        n = len(sent)
        fill(who, oid, mode="combo2", a_item="Wallet", a_name="Asha", a_charm="12", a_colour="Black", b_item="Diary", b_name="Meena")
        got = {("Diary" if "Diary" in r["notes"] else "Wallet"): r for r in full(oid)}
        check(got["Wallet"]["product_name"] == "Asha" and got["Diary"]["product_name"] == "Meena" and got["Diary"]["colour"] == "Red" and len(full(oid)) == 2,
              "combo edited in the form: only the item changed changes", full(oid))
        check(len(qrs) == 2, "no extras filled: no QR", qrs)
        server.send_gift_qr = real_qr

        print("Follow buttons once the order is saved (owner, 18 Dec 2026)")
        n = len(sent)
        got = c.portal.call(server.send_follow_buttons, CFG, "919000000556", "357900001111222277", "")
        cta = [x["interactive"] for x in sent[n:]]
        both = ["https://www.instagram.com/celedhub/", "https://www.facebook.com/celedhub"]
        links = lambda msgs: [x["interactive"]["action"]["parameters"].get("url") for x in msgs if (x.get("interactive") or {}).get("type") == "cta_url"]  # noqa: E731
        check(got == 2 and links(sent[n:]) == both
              and [x["action"]["parameters"]["display_text"] for x in cta] == ["Follow on Instagram", "Follow on Facebook"],
              "a Meesho number: both Follow buttons (owner, 25 Dec 2026)", cta)
        n = len(sent)
        flip = {**CFG, "logical_id": "Test Shop Flipkart", "label": "Test Shop Flipkart"}
        check(c.portal.call(server.send_follow_buttons, flip, "919000000558", "357900001111222255", "") == 2 and links(sent[n:]) == both,
              "a Flipkart number: both Follow buttons", sent[n:])
        server.BOT_RULE["follow_meesho"] = "facebook"
        check(c.portal.call(server.send_follow_buttons, CFG, "919000000561", "357900001111222244", "") == 1
              and links(sent[-1:]) == both[1:], "one page chosen in Bot setting: only that one", sent[-1:])
        server.BOT_RULE["follow_meesho"] = "both"
        check(c.portal.call(server.send_follow_buttons, CFG, "919000000556", "357900001111222299", "") == 0,
              "once per customer: not again for their next order")
        blank = lambda who, oid, **more: c.portal.call(server.insert_order, {  # noqa: E731
            "order_id": oid, "channel": SHOP, "customer_phone": who, "source": "whatsapp", **more})
        blank("919000000592", "357900001111222237")  # already in the list, no name yet
        n = len(sent)
        fill("919000000592", "357900001111222237", a_item="Wallet", a_name="Asha", a_charm="12", a_colour="Black")
        check(full("357900001111222237")[0]["product_name"] == "Asha" and links(sent[n:]) == both,
              "the form completes an order already in the list: both buttons", sent[n:])
        n = len(sent)
        fill("919000000592", "357900001111222237", a_item="Wallet", a_name="Meena", a_charm="12", a_colour="Black")
        check(len(sent) > n and not links(sent[n:]), "the form again: changed, but no second pair of buttons", sent[n:])
        # any way of saving, also one added later: the details are saved and the buttons follow
        real_turn = server._handle_bot_message
        for who, oid, name, want in (("919000000593", "357900001111222234", "Ravi", both), ("919000000594", "357900001111222235", "", [])):
            blank(who, oid)

            async def some_way(cfg, customer, text, name=name, oid=oid):
                await server.db().execute("UPDATE orders SET product_name=$1 WHERE order_id=$2", name, oid)
            server._handle_bot_message = some_way
            n = len(sent)
            c.portal.call(server.handle_bot_message, CFG, who, "hello")
            check(links(sent[n:]) == want, "saved in any way: both buttons" if want else "nothing saved: no button", sent[n:])
        server._handle_bot_message = real_turn
        server.BOT_RULE["follow_on"] = False
        check(c.portal.call(server.send_follow_buttons, CFG, "919000000557", "357900001111222277", "") == 0, "off in Bot setting: none")
        server.BOT_RULE["follow_on"] = True
        r = c.put("/api/settings/bot-rule", headers=H, json={"rule": {**server.BOT_RULE, "instagram_url": "instagram.com/x"}})
        check(r.status_code == 400 and "https://" in r.text, "a link must start with https://", r.text)

        print("Returning customers: Previous order (the form) or New order")
        c.post("/api/orders", headers=H, json={"order_id": "357900001111222266", "product_name": "Asha",
                                               "channel": SHOP, "customer_phone": "919000000888"})
        c.portal.call(lambda: server.db().execute("UPDATE orders SET channel=$1, customer_phone=$2, source='bot', charm='14' "
                                                  "WHERE order_id='357900001111222266'", SHOP, "919000000888"))
        c.portal.call(server.handle_bot_message, CFG, "919000000888", "Hello")
        rows = titles_of(sent[-1])
        check(rows[:2] == ["Previous order", "New order"] and "Share Order ID" not in rows
              and sent[-1]["interactive"]["body"]["text"].startswith("Welcome back"), "returning customer: Previous order and New order", rows)
        c.portal.call(server.handle_bot_message, CFG, "919000000888", "Previous order")
        p = sent[-1]["interactive"]
        data = p["action"]["parameters"]["flow_action_payload"]["data"]
        check(p["type"] == "flow" and data["order_id"] == "357900001111222266" and data["a_name"] == "Asha" and data["a_charm"] == "14",
              "Previous order: the form with the saved order filled in", data)
        c.portal.call(server.handle_bot_message, CFG, "919000000888", "New order")
        check(sent[-1]["interactive"]["action"]["parameters"]["flow_action_payload"]["data"]["order_id"] == "", "New order: a blank Order ID")
        c.portal.call(lambda: server.db().execute(
            "INSERT INTO label_customers (order_key, order_id) VALUES ('357900001111222266', '357900001111222266')"))
        c.portal.call(server.handle_bot_message, CFG, "919000000888", "Previous order")
        check(sent[-1]["type"] == "interactive" and sent[-1]["interactive"]["type"] == "list"
              and "can't be changed" in sent[-1]["interactive"]["body"]["text"], "after the label is made: the query list instead", sent[-1])
        server.ORDER_FORMS.clear()

        print("Menu off: the old greeting text")
        c.put("/api/settings/bot-rule", headers=H, json={"rule": {**saved, "menu_on": False}})
        c.portal.call(lambda: server.db().execute("DELETE FROM wa_messages"))
        c.portal.call(server.handle_bot_message, CFG, "919000000999", "Hi")
        check(sent[-1]["type"] == "text" and "Order ID" in sent[-1]["text"]["body"], "the greeting is sent as text", sent[-1])
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
