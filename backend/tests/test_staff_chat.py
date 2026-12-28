"""Chats staff are handling: the customer's names and details are still saved, read quietly with the staff's questions
as context, and nobody is messaged. Runs the real app against a throwaway schema; the AI and WhatsApp are faked.
Made-up numbers and names only.

    cd backend
    .venv/Scripts/python.exe tests/test_staff_chat.py
"""
import asyncio
import json
import os
import secrets
import sys
from datetime import timedelta
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_staff_chat"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "BOT_REPLY_WAIT_SECONDS": "30", "READ_DEBOUNCE_SECONDS": "30", "RESET_PASSWORD": "", "WA_NUMBERS": "",
                   "ANTHROPIC_API_KEY": "test", "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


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

from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0
SENT, PROMPTS = [], []


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


async def fake_claude(system, content, **kw):
    PROMPTS.append(content if isinstance(content, str) else json.dumps(content))
    text = PROMPTS[-1]
    if "357000000000000201" in text and "Shop staff said:" in text and "Rahul" in text:
        return json.dumps([{"order_id": "357000000000000201", "product_name": "Rahul", "charm": "22", "colour": "", "quantity": "", "notes": ""}])
    return "[]"


async def fake_wa_post(cfg, path, payload):
    import httpx
    SENT.append(payload)
    return httpx.Response(200, json={"messages": [{"id": "wamid." + secrets.token_hex(8)}]}, request=httpx.Request("POST", "https://x.test"))


server.claude_text, server.wa_post = fake_claude, fake_wa_post
P1, P2, P3 = "919000000401", "919000000402", "919000000403"

try:
    with TestClient(server.app) as c:
        server.WA_ALL[:] = [{"logical_id": "Shop", "token": "x", "active": True, "bot_mode": "ask"}]
        cfg = server.WA_ALL[0]
        run = c.portal.call
        now = server.now_utc()

        print("Staff asked, the customer answered")
        run(server.record_message, "Shop", P1, "out", "text", "Order ID bhejiye, aur naam kya likhna hai? Charm 22 chalega?", "s1", "sent", "staff",
            "", "", now - timedelta(minutes=10))
        run(server.record_message, "Shop", P1, "in", "text", "357000000000000201", "c1", "received", "customer", "", "Test One", now - timedelta(minutes=9))
        run(server.record_message, "Shop", P1, "in", "text", "Rahul", "c2", "received", "customer", "", "", now - timedelta(minutes=8))
        run(server.record_message, "Shop", P1, "in", "text", "haan", "c3", "received", "customer", "", "", now - timedelta(minutes=7))
        check(run(server.staff_handling, "Shop", P1), "a staff reply in the last hours: staff are handling the chat")
        got = run(server.read_order_details, "Shop", P1)
        prompt = PROMPTS[-1]
        check("Shop staff said: Order ID bhejiye" in prompt and prompt.index("Shop staff said") < prompt.index("Rahul"),
              "the reader sees the staff's question before the customer's answer", prompt[-300:])
        orders = run(server.load_all_orders)
        mine = [o for o in orders if o["order_id"].endswith("357000000000000201")]
        check(mine and mine[0]["product_name"] == "Rahul" and mine[0]["charm"].startswith("22"), "name and charm saved from the answers", mine)
        check(not SENT, "nobody is messaged")

        print("Which chats count as staff-handled")
        run(server.record_message, "Shop", P2, "in", "text", "hello", "c4", "received", "customer", "", "", now)
        check(not run(server.staff_handling, "Shop", P2), "no staff reply, not paused: the bot handles it")
        run(server.record_message, "Shop", P3, "out", "text", "Ji batayiye", "s2", "sent", "phone_app", "", "", now - timedelta(hours=8))
        run(server.record_message, "Shop", P3, "in", "text", "hello", "c5", "received", "customer", "", "", now)
        check(not run(server.staff_handling, "Shop", P3), "a staff reply from long ago doesn't count")
        asyncio.run(sql("UPDATE wa_contacts SET bot_paused_at = now() WHERE customer_phone = $1", P3))
        check(run(server.staff_handling, "Shop", P3), "bot paused by staff: staff are handling it")

        print("A new message in a paused chat")
        asyncio.run(sql("UPDATE wa_contacts SET read_due_at = NULL"))
        value = {"contacts": [{"wa_id": P3, "profile": {"name": "Test Three"}}],
                 "messages": [{"id": "c6", "from": P3, "timestamp": str(int(now.timestamp())), "type": "text", "text": {"body": "Naam Priya likhna"}}]}
        run(server.process_value, cfg, value)
        due = asyncio.run(sql("SELECT read_due_at FROM wa_contacts WHERE customer_phone = $1", P3))[0]["read_due_at"]
        check(due is not None, "a quiet read is scheduled")
        check(not SENT, "still nobody messaged")
        value["messages"][0]["id"], value["contacts"][0]["wa_id"], value["messages"][0]["from"] = "c7", P2, P2
        asyncio.run(sql("UPDATE wa_contacts SET read_due_at = NULL"))
        run(server.process_value, cfg, value)
        due = asyncio.run(sql("SELECT read_due_at, bot_due_at FROM wa_contacts WHERE customer_phone = $1", P2))[0]
        check(due["read_due_at"] is None and due["bot_due_at"] is not None, "a chat the bot handles: the bot replies as before, no extra read")

        print("The bot waits after a staff reply")
        P4 = "919000000404"
        SENT.clear()
        run(server.record_message, "Shop", P4, "out", "text", "Ji, bataiye", "s4", "sent", "staff", "", "", server.now_utc() - timedelta(minutes=5))
        run(server.record_message, "Shop", P4, "in", "text", "357000000000000206", "c8", "received", "customer", "", "", server.now_utc())
        run(server.handle_bot_message, cfg, P4, "357000000000000206")
        check(not SENT, "staff replied 5 minutes ago: the bot says nothing")
        asyncio.run(sql("UPDATE wa_messages SET created_at = now() - interval '20 minutes' WHERE customer_phone = $1 AND direction='out'", P4))
        run(server.handle_bot_message, cfg, P4, "357000000000000206")
        check(SENT, "20 minutes later the bot replies again")

        print("The same question is never sent twice in a row")
        P5 = "919000000405"
        SENT.clear()
        run(server.record_message, "Shop", P5, "in", "text", "hi", "c9", "received", "customer", "", "", server.now_utc())
        f = {"order_id": "357000000000000205", "_shot_asked": "yes"}
        run(server.prompt_for_details, cfg, P5, f, server.next_step(f))
        n = len(SENT)
        run(server.prompt_for_details, cfg, P5, f, server.next_step(f))
        check(n == 1 and len(SENT) == 1, "asked once, not repeated", SENT)
        run(server.record_message, "Shop", P5, "in", "text", "?", "c10", "received", "customer", "", "", server.now_utc())
        run(server.prompt_for_details, cfg, P5, f, server.next_step(f))
        check(len(SENT) == 2, "after a new customer message it may ask again")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
    print(f"(dropped test schema {SCHEMA})")
print(f"\nALL {passed} CHECKS PASSED")
