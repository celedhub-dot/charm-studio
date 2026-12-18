"""Settings > Bot setting: the BOT Rule is read, checked, saved and used (start menu on Hi, menu replies, the edit
option only while the label isn't made). Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_bot_setting.py
"""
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
import server  # noqa: E402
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
        check([x["title"] for x in got["rule"]["categories"]][:3] == ["Wallet", "Passport cover", "Pen"] and len(got["rule"]["categories"]) == 14,
              "the sheet's 14 categories, in its order")
        check(len(got["rule"]["rule_text"]) == 5 and "Delivery time" in [m["title"] for m in got["rule"]["menu"]],
              "the rule text and the start menu are there")
        check(set(got["extras"]) == {"paid", "none", "sides", "caption"} and "numbers" in got["form"], "extras choices and the form's state")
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
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Hi")
        menu = sent[-1].get("interactive") or {}
        titles = [r["title"] for r in menu.get("action", {}).get("sections", [{}])[0].get("rows", [])]
        check(menu.get("type") == "list" and titles == ["Share Order ID", "Item question", "Bulk order", "Delivery time", "Gift wrap"],
              "a new customer's menu (no edit, no New query)", sent[-1])
        check("Meesho" in menu["body"]["text"] and "{platform}" not in menu["body"]["text"], "the number's marketplace is named", menu["body"])
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Hi")
        check(len(sent) == n, "never the same menu twice in a row")
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Delivery time")
        check(sent[-1]["type"] == "text" and "Meesho app" in sent[-1]["text"]["body"], "Delivery time: track in the Meesho app", sent[-1])
        c.portal.call(server.handle_bot_message, CFG, "919000000777", "Gift wrap")
        check(sent[-1]["text"]["body"] == "Gift wrap is Rs 30.", "a new option's own reply")

        print("Returning customers: New query, and Edit my details only while the label isn't made")
        c.post("/api/orders", headers=H, json={"order_id": "357900001111222266", "product_name": "Asha",
                                               "channel": SHOP, "customer_phone": "919000000888"})
        c.portal.call(lambda: server.db().execute("UPDATE orders SET channel=$1, customer_phone=$2, source='bot'",
                                                  SHOP, "919000000888"))
        server.ORDER_FORMS[SHOP] = {"live_id": "2222"}
        c.portal.call(server.handle_bot_message, CFG, "919000000888", "Hello")
        rows = [r["title"] for r in sent[-1]["interactive"]["action"]["sections"][0]["rows"]]
        check("Edit my details" in rows and "New query" in rows and sent[-1]["interactive"]["body"]["text"].startswith("Welcome back"),
              "returning customer: welcome back, edit and New query", rows)
        c.portal.call(server.handle_bot_message, CFG, "919000000888", "Edit my details")
        p = sent[-1]["interactive"]
        check(p["type"] == "flow" and p["action"]["parameters"]["flow_action_payload"]["data"]["order_id"] == "357900001111222266",
              "Edit my details sends the form with the saved Order ID", p)
        c.portal.call(lambda: server.db().execute(
            "INSERT INTO label_customers (order_key, order_id) VALUES ('357900001111222266', '357900001111222266')"))
        c.portal.call(server.handle_bot_message, CFG, "919000000888", "Edit my details")
        check(sent[-1]["type"] == "text" and "can't be changed" in sent[-1]["text"]["body"], "after the label is made: no edit form")
        sent.clear()
        c.portal.call(lambda: server.db().execute("DELETE FROM wa_messages"))
        c.portal.call(server.handle_bot_message, CFG, "919000000888", "Hi")
        rows = [r["title"] for r in sent[-1]["interactive"]["action"]["sections"][0]["rows"]]
        check("Edit my details" not in rows, "and the menu no longer offers it", rows)

        print("Menu off: the old greeting text")
        c.put("/api/settings/bot-rule", headers=H, json={"rule": {**saved, "menu_on": False}})
        c.portal.call(lambda: server.db().execute("DELETE FROM wa_messages"))
        c.portal.call(server.handle_bot_message, CFG, "919000000999", "Hi")
        check(sent[-1]["type"] == "text" and "Order ID" in sent[-1]["text"]["body"], "the greeting is sent as text", sent[-1])
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
