"""Rating message: 10 days after the order date the bot thanks the customer and asks for a rating, once per chat.
Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_review_ask.py
"""
import asyncio
import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg
import httpx
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_review_ask"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "BOT_REPLY_WAIT_SECONDS": "0", "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "",
                   "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


async def sql(query, *args):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        if query.startswith("DROP"):
            return await conn.execute(query)
        await conn.execute(f'SET search_path TO "{SCHEMA}"')
        return await (conn.fetch(query, *args) if query.startswith("SELECT") else conn.execute(query, *args))
    finally:
        await conn.close()


asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))

import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0
SENT = []


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


async def fake_wa_post(cfg, path, payload):
    SENT.append(payload)
    return httpx.Response(200, json={"messages": [{"id": "wamid." + secrets.token_hex(8)}]}, request=httpx.Request("POST", "https://x.test"))


TEMPLATE = {"name": "order_review", "language": "en", "status": "APPROVED", "category": "MARKETING", "header": "",
            "body": "Thank you for ordering from CELED!", "footer": "", "buttons": [], "header_params": [], "body_params": [],
            "named": False, "sendable": True, "problem": ""}
TEMPLATES = [TEMPLATE]


async def fake_templates(cfg, refresh=False):
    return TEMPLATES


server.wa_post = fake_wa_post
server.number_templates = fake_templates
NOW = datetime(2026, 12, 11, 6, 0, tzinfo=timezone.utc)  # 11:30 AM in India
DUE = NOW.astimezone(server.IST).date() - timedelta(days=10)
P = ["9190000006%02d" % i for i in range(10)]

try:
    with TestClient(server.app) as c:
        server.WA_ALL[:] = [{"logical_id": "Shop", "label": "Shop", "token": "x", "active": True, "bot_mode": "ask", "id": "n1"}]
        run = c.portal.call

        def order(phone, oid, day):
            o = run(server.insert_order, {"order_id": oid, "product_name": "Asha", "charm": "5", "channel": "Shop",
                                          "customer_phone": phone, "source": "whatsapp", "quantity": "1"})
            asyncio.run(sql("UPDATE orders SET order_date=$2 WHERE id=$1", o["id"], day))
            return o

        def sent_to(phone):
            return [m for m in SENT if m.get("to") == phone]

        def marked(phone):
            return [r["review_sent_at"] for r in asyncio.run(sql("SELECT review_sent_at FROM orders WHERE customer_phone=$1", phone))]

        print("Who gets it")
        order(P[0], "357000000000000600", DUE)  # 10 days old, chat window closed: the template
        order(P[1], "357000000000000601", DUE)  # 10 days old, chat window open: a normal message
        run(server.record_message, "Shop", P[1], "in", "text", "thanks", "c1", "received", "customer")
        order(P[2], "357000000000000602", DUE + timedelta(days=1))  # only 9 days old: not yet
        order(P[3], "357000000000000603", DUE - timedelta(days=5))  # 15 days old: too late, never
        order(P[4], "357000000000000604", DUE)  # two orders in one chat: one message
        order(P[4], "357000000000000605", DUE - timedelta(days=1))
        g = order("919000000699", "357000000000000606", DUE)  # a group: never
        asyncio.run(sql("UPDATE orders SET customer_phone=$2 WHERE id=$1", g["id"], server.GROUP_PREFIX + "123"))
        order(P[5], "357000000000000607", DUE)  # a complaint in the chat: not asked
        asyncio.run(sql("INSERT INTO wa_contacts (number_label, customer_phone, name, last_message_at, inquiry_reason, inquiry_updated_at) "
                        "VALUES ('Shop', $1, '', now(), 'complaint', now())", P[5]))

        SENT.clear()
        done = run(server.send_reviews, NOW)
        t0 = sent_to(P[0])
        check(len(t0) == 1 and t0[0]["type"] == "template" and t0[0]["template"]["name"] == "order_review",
              "window closed: the approved template goes out", t0)
        t1 = sent_to(P[1])
        check(len(t1) == 1 and t1[0]["type"] == "text" and t1[0]["text"]["body"].startswith("Thank you for ordering from CELED!")
              and "⭐⭐⭐⭐⭐" in t1[0]["text"]["body"], "window open: the message as a normal text", t1)
        check(not sent_to(P[2]) and not any(marked(P[2])), "9 days old: nothing yet")
        check(not sent_to(P[3]) and not any(marked(P[3])), "15 days old: never (no old orders get it all at once)")
        check(len(sent_to(P[4])) == 1 and all(marked(P[4])), "two orders in one chat: one message, both marked")
        check(not sent_to(server.GROUP_PREFIX + "123"), "groups never get it")
        check(not sent_to(P[5]) and all(marked(P[5])), "a chat with a complaint isn't asked to rate")
        check(done == {"sent": 3, "skipped": 2, "failed": 0}, "counts", done)
        rows = asyncio.run(sql("SELECT source, kind FROM wa_messages WHERE customer_phone=$1", P[0]))
        check([(r["source"], r["kind"]) for r in rows] == [("bot", "template")], "shows in Chats as the bot's message", rows)

        SENT.clear()
        run(server.send_reviews, NOW)
        check(not SENT, "sent once: the next round sends nothing")

        print("Once a month per customer")
        SENT.clear()
        order(P[0], "357000000000000608", DUE)  # another order of the same customer comes due
        run(server.send_reviews, NOW + timedelta(days=1))
        check(not sent_to(P[0]) and len(sent_to(P[2])) == 1, "the customer was asked recently: not again (yesterday's 9-day order goes now)")

        print("Template not approved yet")
        SENT.clear()
        TEMPLATES[:] = []
        order(P[6], "357000000000000609", DUE)
        run(server.send_reviews, NOW)
        check(not SENT and not any(marked(P[6])), "nothing sent, the chat waits for the template")
        TEMPLATES[:] = [TEMPLATE]
        run(server.send_reviews, NOW + timedelta(days=1))
        check(len(sent_to(P[6])) == 1, "once approved, it goes out (within the catch-up days)")

        print("Days from Settings")
        SENT.clear()
        server.SETTINGS["review"] = {**server.DEFAULT_SETTINGS["review"], "days": 12}
        order(P[7], "357000000000000610", DUE)
        run(server.send_reviews, NOW)
        check(not SENT, "days set to 12: a 10-day-old order waits")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
    print(f"(dropped test schema {SCHEMA})")
print(f"\nALL {passed} CHECKS PASSED")
