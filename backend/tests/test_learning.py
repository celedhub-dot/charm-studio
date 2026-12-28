"""The bot learns from chats: suggested answers from staff replies, open questions, order corrections; owner approves.

Runs the real app against a throwaway Postgres schema ("charm_test_learning"). The AI and WhatsApp are faked.

    cd backend
    .venv/Scripts/python.exe tests/test_learning.py
"""
import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_learning"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123", "BOT_REPLY_WAIT_SECONDS": "0",
                   "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "test", "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "",
                   "NAME_READ_START_SECONDS": "9999"})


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

import employees  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def H(t):
    return {"Authorization": f"Bearer {t}"}


SEEN = []  # what the fake AI was given
REPLY = {}


async def fake_claude(system, content, **kw):
    SEEN.append((system, content if isinstance(content, str) else json.dumps(content)))
    if system == server.LEARN_SYSTEM:
        return json.dumps(REPLY)
    return json.dumps({"fields": {}, "action": "answer", "reply": "ok"})


server.claude_text = fake_claude

try:
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers=H(tok), json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        check(not any(k.startswith("bot_learning") for k in employees.ENDPOINTS), "only the owner can see or approve")

        print("Order corrections")
        mk = lambda **kw: c.post("/api/orders", headers=H(tok), json={"channel": "Shop", **kw}).json()  # noqa: E731
        bot = mk(order_id="357000000000000501", product_name="Rahul", charm="4 (King)", customer_phone="919000000031", source="whatsapp")
        typed = mk(order_id="357000000000000502", product_name="Asha", customer_phone="919000000032", source="manual")
        c.patch(f"/api/orders/{bot['id']}", headers=H(tok), json={"product_name": "Rahul Kumar", "charm": "4 (King)", "colour": "Black"})
        c.patch(f"/api/orders/{typed['id']}", headers=H(tok), json={"product_name": "Asha K"})
        got = c.get("/api/bot-learning", headers=H(tok)).json()
        check([x["question"] for x in got["corrections"]] == ["Name: the bot saved “Rahul”"], "a changed name the bot saved is listed; same charm and a staff-typed order aren't", got["corrections"])
        check("Rahul Kumar" in got["corrections"][0]["answer"] and "357000000000000501" in got["corrections"][0]["example"], "with the new value and the order")
        c.patch(f"/api/orders/{bot['id']}", headers=H(tok), json={"product_name": "Rahul K"})
        got = c.get("/api/bot-learning", headers=H(tok)).json()["corrections"]
        check(len(got) == 1 and "Rahul K”" in got[0]["answer"], "changed again: still one row, with the latest value", got)
        r = c.patch(f"/api/bot-learning/{got[0]['id']}", headers=H(tok), json={"status": "approved"})
        check(r.status_code == 400, "a correction can't be approved as an answer")
        c.patch(f"/api/bot-learning/{got[0]['id']}", headers=H(tok), json={"status": "done"})
        check(c.get("/api/bot-learning", headers=H(tok)).json()["corrections"] == [], "Seen hides it")

        print("Looking through chats")
        rows = [("l1", "in", "customer", "Kitne din me delivery hogi?", 30), ("l2", "out", "staff", "Dispatch in 24 hours, delivery in 4-6 days.", 29),
                ("l3", "in", "customer", "Can the name be in Hindi letters?", 20), ("l4", "out", "bot", "I've shared this with our team. Someone will reply here.", 19),
                ("l5", "in", "customer", "Thanks", 10), ("l6", "out", "staff", "Ok", 9)]
        for mid, d, src, body, mins in rows:
            asyncio.run(sql("INSERT INTO wa_messages (id, number_label, customer_phone, direction, kind, body, source, created_at) "
                            "VALUES ($1,'Shop','919000000033',$2,'text',$3,$4, now() - make_interval(mins => $5))", mid, d, body, src, mins))
        REPLY.update({"answers": [{"question": "How long does delivery take?", "answer": "Dispatch in 24 hours, delivery in 4-6 days.", "times": 1}],
                      "questions": [{"question": "Can the name be printed in Hindi letters?", "times": 1}]})
        r = c.post("/api/bot-learning/scan", headers=H(tok), params={"days": 7}).json()
        sent = json.loads(SEEN[-1][1])
        check(r == {"answers": 1, "questions": 1, "replies_read": 2}, "suggests answers and open questions", r)
        check(sent["staff_replies"] == [{"customer": "Kitne din me delivery hogi?", "staff": "Dispatch in 24 hours, delivery in 4-6 days."}]
              and sent["handed_to_staff"] == ["Can the name be in Hindi letters?"], "the AI gets each staff reply with the question before it; 'Ok' is skipped", sent)
        got = c.get("/api/bot-learning", headers=H(tok)).json()
        check(len(got["answers"]) == 1 and len(got["questions"]) == 1 and got["approved"] == [], "nothing is approved by itself")
        c.post("/api/bot-learning/scan", headers=H(tok))
        got = c.get("/api/bot-learning", headers=H(tok)).json()
        check(got["answers"][0]["times"] == 2 and len(got["answers"]) == 1, "found again: counted, not doubled", got["answers"])

        print("Approving")
        q = got["questions"][0]
        check(c.patch(f"/api/bot-learning/{q['id']}", headers=H(tok), json={"status": "approved"}).status_code == 400, "an open question needs an answer first")
        c.patch(f"/api/bot-learning/{q['id']}", headers=H(tok), json={"status": "approved", "answer": "We print names in English letters only."})
        a = got["answers"][0]
        c.patch(f"/api/bot-learning/{a['id']}", headers=H(tok), json={"status": "approved", "answer": "Dispatch in 1 day, delivery in 4-6 days."})
        got = c.get("/api/bot-learning", headers=H(tok)).json()
        check(len(got["approved"]) == 2 and not got["answers"] and not got["questions"], "approved ones move to Approved, with your edit")
        SEEN.clear()
        c.portal.call(server.ai_bot_turn, "Delivery kab tak?", None, {}, [], "", "")
        prompt = SEEN[-1][1]
        check("English letters only" in prompt and "Dispatch in 1 day" in prompt and "4-6 days" in prompt, "the bot is given the approved answers", prompt[-400:])
        check("below 500 g Rs 100" in prompt and "500 to 700 g Rs 200" in prompt, "and the direct order shipping charges")
        check("(COD) is not available for direct orders" in prompt and "Only the team confirms a payment" in prompt, "and that direct orders are paid online, confirmed by the team")
        c.patch(f"/api/bot-learning/{got['approved'][0]['id']}", headers=H(tok), json={"status": "ignored"})
        c.post("/api/bot-learning/scan", headers=H(tok))
        got = c.get("/api/bot-learning", headers=H(tok)).json()
        check(len(got["approved"]) == 1 and not got["answers"] and not got["questions"], "a removed or ignored one never comes back", got)
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
