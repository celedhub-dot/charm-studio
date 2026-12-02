"""Bulk orders: one Order ID, several pieces, each with its own name and charm (7 diaries for 7 people).

Runs the real app against a throwaway Postgres schema ("charm_test_bulk"). The AI and WhatsApp are faked.

    cd backend
    .venv/Scripts/python.exe tests/test_bulk_pieces.py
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

SCHEMA = "charm_test_bulk"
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

import pymupdf  # noqa: E402
import server  # noqa: E402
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


SENT, TURNS = [], []


async def fake_send(cfg, customer, text, *a, **k):
    SENT.append(text)


async def fake_turn(*a, **k):
    return TURNS.pop(0)


async def same(text, language):
    return text


server.send_wa, server.ai_bot_turn, server.localize_reply = fake_send, fake_turn, same
P = server.piece_charms
NAMES = "Neeraja | Vrushali | Aishwarya | Prem | Sailee | Rehan | Christophoni"
IN_ORDER = "11 (Camera) | 44 (Bow) | 3 (Crown) | 14 (Pirate skull) | 16 (Horse) | 29 (Compass) | 37 (Guitar)"

print("Charms follow the names")
check(P(NAMES, "Prem: 14 | rehan: 29 | Christophoni: 37 | Neeraja: 11 | Aishwarya: 3 | Vrushalo: 44 | Sailee: 16") == IN_ORDER,
      "sent in another order, with a typo: each charm goes to its own name")
check(P(NAMES, IN_ORDER) == IN_ORDER, "already in order: unchanged")
check(P("Asha | Ravi", "11, 44") == "11 (Camera) | 44 (Bow)" and P("Asha | Ravi", "Ravi: 44") == "- | 44 (Bow)", "a plain list; a piece without a charm yet")
check(P("Asha | Ravi", "Ravi: 3", "11 (Camera) | 44 (Bow)") == "11 (Camera) | 3 (Crown)", "changing one person's charm keeps the others")
check(P("Asha | Ravi", "11") == "11" and P("Asha | Ravi", "11 | 44 | 3") == "11 | 44 | 3" and P("Asha | Ravi", "Ravi: 5 | Zed: 6") == "Ravi: 5 | Zed: 6",
      "one charm for all, or a list that doesn't add up: never guessed")
check(P("Wallet: A | Keychain: B", "Wallet: 11 | Keychain: 4") == "Wallet: 11 | Keychain: 4" and P("Riya", "11, 44") == "11, 44", "combos and single orders are left alone")
f = {"product_name": "", "charm": "Prem: 14 | Asha: 11"}
server.apply_charm(f)
f["product_name"] = "Asha | Prem"
server.apply_charm(f)
check(f["charm"] == "11 (Camera) | 14 (Pirate skull)", "charms sent before the names", f)
q = server.missing_questions({"order_id": "357000000000000201", "product_name": "Asha | Ravi", "_product": "Diary"})
check(server.PIECE_CHARM_QUESTION in q and "Asha -\nRavi -" in q, "the bot asks for a charm per name", q)
old = {"order_id": "357000000000000201", "product_name": NAMES, "charm": "Neeraja: 11 | Vrushali: 44 | Aishwarya: 3 | Prem: 14 | Sailee: 16 | Rehan: 29 | Christophoni: 37", "quantity": "7"}
lab = server.label_order(old, ["357000000000000201_4"], 4, 7, 1)
check(lab["product_name"] == "Prem" and lab["charm"] == "14 (Pirate skull)", "label 4 prints Prem and only Prem's charm, also for orders saved before", lab)

try:
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers=H(tok), json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        o = c.post("/api/orders", headers=H(tok), json={"order_id": "357000000000000201", "product_name": NAMES, "quantity": "7", "notes": "Item: Diary",
                                                         "channel": "Shop", "customer_phone": "919000000011", "source": "whatsapp"}).json()

        def says(charm):
            row = asyncio.run(sql("SELECT * FROM orders WHERE id=$1", o["id"]))[0]
            TURNS.append(({"charm": charm}, "collect", ""))
            c.portal.call(server.follow_up, {"logical_id": "Shop"}, "919000000011", row, "my charms", [], "English")
            return asyncio.run(sql("SELECT charm FROM orders WHERE id=$1", o["id"]))[0]["charm"]

        print("The customer sends charms after the order is saved")
        check(says("Prem: 14 | Rehan: 29 | Christophoni: 37 | Neeraja: 11 | Aishwarya: 3 | Vrushalo: 44 | Sailee: 16") == IN_ORDER, "saved in the order of the names")
        check("Prem: 14 (Pirate skull)" in SENT[-1] and "Neeraja: 11 (Camera)" in SENT[-1], "the reply says whose charm is which", SENT[-1])
        check(says("Vrushali: 5") == IN_ORDER.replace("44 (Bow)", "5 (Infinity love)"), "'Vrushali 5' changes only hers")

        print("Staff edit in the chat")
        r = c.patch(f"/api/orders/{o['id']}", headers=H(tok), json={"product_name": "Asha | Ravi", "charm": "11 | 44"}).json()
        check(r["charm"] == "11 (Camera) | 44 (Bow)", "typed numbers get the chart's names", r["charm"])
        r = c.patch(f"/api/orders/{o['id']}", headers=H(tok), json={"product_name": "Asha | Ravi", "charm": "- | 44"}).json()
        check(r["charm"] == "- | 44 (Bow)", "a piece can be left without a charm", r["charm"])
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
