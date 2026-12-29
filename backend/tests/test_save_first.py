"""Details are saved before a chat goes to staff, each detail as it comes, and on the right order. Made-up data.

    cd backend
    .venv/Scripts/python.exe tests/test_save_first.py
"""
import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

import asyncpg
import httpx
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_save_first"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "BOT_REPLY_WAIT_SECONDS": "0", "READ_DEBOUNCE_SECONDS": "9999", "RESET_PASSWORD": "", "WA_NUMBERS": "",
                   "ANTHROPIC_API_KEY": "", "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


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

passed, SENT = 0, []
AI = {"reason": "none", "turn": {"action": "silent"}, "read": []}


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


async def fake_wa_post(cfg, path, payload):
    SENT.append(payload)
    return httpx.Response(200, json={"messages": [{"id": "wamid." + secrets.token_hex(8)}]}, request=httpx.Request("POST", "https://x.test"))


async def fake_ai(system, prompt, **_):
    if system == server.INQUIRY_PROMPT:
        return json.dumps({"reason": AI["reason"], "question": AI.get("question", "")})
    if system == server.BOT_TURN_SYSTEM:
        return json.dumps(AI["turn"])
    if system == server.CHAT_EXTRACT_SYSTEM:
        if isinstance(AI["read"], Exception):
            raise AI["read"]
        return json.dumps(AI["read"])
    return "{}"


async def fake_upload(*_a, **_k):
    return "media-1"


async def same(text, language, *a, **k):
    return text


server.wa_post, server.claude_text, server.ai_ready, server.localize_reply = fake_wa_post, fake_ai, lambda: True, same
server.wa_upload = fake_upload
N = [0]


def texts():
    return [p["text"]["body"] if p.get("type") == "text" else p.get("image", {}).get("caption", "") for p in SENT]


try:
    with TestClient(server.app) as c:
        server.WA_ALL[:] = [{"logical_id": "Shop Meesho", "token": "x", "active": True, "bot_mode": "ask", "staff_inquiries": True}]
        cfg, run = server.WA_ALL[0], c.portal.call

        def say(phone, text, note="", reason="none", turn=None, read=(), question=""):
            AI.update(reason=reason, turn=turn or {"action": "silent"}, read=read if isinstance(read, Exception) else list(read), question=question)
            SENT.clear()
            N[0] += 1

            async def go():
                kind = "image" if note else "text"
                await server.record_message("Shop Meesho", phone, "in", kind, text, f"in{N[0]}", "received", "customer")
                if note:
                    await server.db().execute("UPDATE wa_messages SET ai_note=$1 WHERE wa_message_id=$2", note, f"in{N[0]}")
                await server.handle_bot_message(cfg, phone, "\n".join(x for x in (text, note) if x))
            run(go)
            return "\n".join(texts())

        def shot(phone, oid):
            run(server.save_extracted_order, "Shop Meesho", phone, {"order_id": oid, "source": "screenshot"})

        def orders(phone):
            return {r["order_id"]: dict(r) for r in asyncio.run(sql("SELECT * FROM orders WHERE customer_phone=$1 ORDER BY created_at", phone))}

        print("Saved first, then handed over")
        p, oid = "919000000701", "360000000000000701"
        names = " | ".join(f"Name{i}" for i in range(1, 21))
        crm = " | ".join(str(i) for i in range(1, 21))
        out = say(p, f"20 diaries, order {oid}, names ... brown", reason="custom_order",
                  read=[{"order_id": oid, "product_name": names, "charm": crm, "colour": "Brown", "quantity": "20"}])
        o = orders(p)[oid]
        check(o["product_name"].count("|") == 19 and o["colour"] == "Brown" and o["source"] == "whatsapp", "a 20-name order is saved at the handover", o)
        check("details are saved" in out and "Name20" in out and "shared this with our team" in out and [x["type"] for x in SENT] == ["text", "interactive", "interactive"],
              "one reply: what was saved, and that staff will answer; then the two Follow buttons", SENT)
        out = say(p, "and quantity 21", reason="custom_order", read=[{"order_id": oid, "product_name": names}])
        check(out == "", "nothing new after the handover: no repeated message", out)
        p2, oid2 = "919000000702", "360000000000000702"
        shot(p2, oid2)
        out = say(p2, "can you do a special font", reason="custom_order", read=[{"order_id": oid2}])
        check(out == "I’ve shared this with our team. Someone will reply here.", "no details yet: only the handover", out)
        out = say(p2, "Name Asha", reason="custom_order", read=[{"order_id": oid2, "product_name": "Asha"}])
        check(orders(p2)[oid2]["product_name"] == "Asha" and "Name: Asha" in out, "details sent after the handover are saved and confirmed", out)
        p3, oid3 = "919000000703", "360000000000000703"
        shot(p3, oid3)
        out = say(p3, "custom thing", reason="custom_order", read=RuntimeError("AI down"))
        check("shared this with our team" in out, "the reading fails: staff still get the chat", out)
        p4, oid4 = "919000000704", "360000000000000704"
        out = say(p4, f"order {oid4} name Ravi what about font", reason="clarify", question="Which font do you mean?",
                  read=[{"order_id": oid4, "product_name": "Ravi"}])
        check(orders(p4)[oid4]["product_name"] == "Ravi" and "Which font" in out, "a question back also saves first", out)

        print("Each detail as it comes")
        p5, oid5 = "919000000705", "360000000000000705"
        say(p5, "Name Ravi", turn={"action": "collect", "product_name": "Ravi"})
        shot(p5, oid5)
        out = say(p5, "", note=f"{server.SCREENSHOT_NOTE}: Order ID {oid5} | Product: Customized Wallet for Men")
        o = orders(p5)[oid5]
        check(o["product_name"] == "Ravi" and o["source"] in server.PARTIAL_SOURCES, "the name is on the order while the charm is still missing", o)
        say(p5, "charm 5", turn={"action": "collect", "charm": "5"})
        o = orders(p5)
        check(len(o) == 1 and o[oid5]["charm"].startswith("5 ") and o[oid5]["source"] == "whatsapp", "the charm completes the same order", o)
        p6, oid6 = "919000000706", "360000000000000706"
        shot(p6, oid6)  # its screenshot was read, but the bot answered something else and kept no draft
        out = say(p6, "Kiran", turn={"action": "collect", "product_name": "Kiran"})
        check(orders(p6)[oid6]["product_name"] == "Kiran" and "screenshot of your" not in out, "a name sent later goes on the order already seen", out)
        say(p6, "sorry Kirana", turn={"action": "collect", "product_name": "Kirana"})
        check(orders(p6)[oid6]["product_name"] == "Kirana", "a correction before the order is complete replaces the draft")

        print("Two orders from one customer")
        p7, a, b = "919000000707", "360000000000000707", "361234500000000777"
        say(p7, f"{a} wallet, name Asha, charm 5", turn={"action": "collect", "order_id": a, "product_name": "Asha", "charm": "5"})
        check(orders(p7)[a]["product_name"] == "Asha", "first order saved")
        shot(p7, b)
        out = say(p7, "Name: Ravi, charm 7", turn={"action": "collect", "product_name": "Ravi", "charm": "7"})
        o = orders(p7)
        check(o[a]["product_name"] == "Asha" and o[b]["product_name"] == "Ravi", "the second order gets its own name", o)
        p8, a, b = "919000000708", "360000000000000708", "361234500000000888"
        say(p8, f"{a} wallet, name Asha, charm 5", turn={"action": "collect", "order_id": a, "product_name": "Asha", "charm": "5"})
        shot(p8, b)
        out = say(p8, "change name to Anu", turn={"action": "collect", "product_name": "Anu"})
        o = orders(p8)
        check(a in out and b in out and o[a]["product_name"] == "Asha" and not o[b]["product_name"], "unclear change: asks which order", out)
        out = say(p8, a, turn={"action": "collect", "product_name": "Anu"})
        o = orders(p8)
        check(o[a]["product_name"] == "Anu" and not o[b]["product_name"], "their answer (the Order ID) changes that order only", (out, o))
        out = say(p8, "name for old order is Anita", turn={"action": "collect", "product_name": "Anita"})
        check(orders(p8)[a]["product_name"] == "Anita", "'old order' changes the saved one", out)
        p9, a, b = "919000000709", "360000000000000709", "361234500000000999"
        say(p9, f"{a} name Asha", turn={"action": "collect", "order_id": a, "product_name": "Asha"})
        say(p9, f"{b} name Ravi", turn={"action": "collect", "order_id": b, "product_name": "Ravi"})
        o = orders(p9)
        check(o[a]["product_name"] == "Asha" and o[b]["product_name"] == "Ravi", "another ID before the first is finished: both are kept", o)

        print("Misread and mistyped IDs")
        p10, shot_id, typed = "919000000710", "431122334455667700", "431122394455667800"
        shot(p10, shot_id)
        say(p10, f"{typed} name Asha", turn={"action": "collect", "order_id": typed, "product_name": "Asha"})
        o = orders(p10)
        check(list(o) == [typed] and o[typed]["product_name"] == "Asha", "the typed ID corrects the screenshot's: one order", o)
        p11, good, bad = "919000000711", "361212121212120011", "3612121212121200011"
        shot(p11, good)
        say(p11, f"{bad} wallet, name Jay, charm 31", turn={"action": "collect", "order_id": bad, "product_name": "Jay", "charm": "31"})
        o = orders(p11)
        check(list(o) == [good] and o[good]["product_name"] == "Jay", "a typed ID with one digit too many uses the screenshot's", o)
        shot("919000000712", "360000000000000712")
        say("919000000713", "360000000000000713 name Zoya", turn={"action": "collect", "order_id": "360000000000000713", "product_name": "Zoya"})
        check("360000000000000712" in orders("919000000712") and "360000000000000713" in orders("919000000713"), "another customer's near-identical ID is never touched")
        p14, x, y = "919000000714", "360000000000000714", "360000000000000715"
        say(p14, f"{x} wallet, name Asha, charm 5", turn={"action": "collect", "order_id": x, "product_name": "Asha", "charm": "5"})
        say(p14, f"{y} name Ravi", turn={"action": "collect", "order_id": y, "product_name": "Ravi"})
        o = orders(p14)
        check(o[x]["product_name"] == "Asha" and o[y]["product_name"] == "Ravi", "an order that has details never merges, even one digit apart", o)
        out = say("919000000716", "35012345678901234567890 name Anu", turn={"action": "collect", "order_id": "35012345678901234567890", "product_name": "Anu"})
        check(not orders("919000000716") and "Order ID" in out, "23 digits is never saved as an Order ID: the bot asks", out)
        check(server.misread_pair("360000000000000716_1", "360000000000000716_2") is False, "_1 and _2 are different sub-orders, not a misreading")
    print(f"\n{passed} checks passed")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
