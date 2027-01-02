"""Order IDs match on their first 8 digits: search (Orders, Chats, Customer Data) and Label Studio.

Runs the real app against a throwaway Postgres schema in the database from backend/.env. Made-up data only.

    cd backend
    .venv/Scripts/python.exe tests/test_id_prefix.py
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

SCHEMA = "charm_test_prefix_" + secrets.token_hex(4)
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "BOT_REPLY_WAIT_SECONDS": "0", "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "",
                   "AI_PROVIDER": "anthropic"})


async def sql(query, *args):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        if query.startswith("DROP"):
            return await conn.execute(query)
        await conn.execute(f'SET search_path TO "{SCHEMA}"')
        return await conn.execute(query, *args)
    finally:
        await conn.close()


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


try:
    print("Saved IDs are cleaned")
    b = server.build_order
    check(b({"order_id": "Order#347600000000000304"})["order_id"] == "347600000000000304", "'Order#' removed")
    check(b({"order_id": "order id: 3476 0000 0000 0003 04"})["order_id"] == "347600000000000304", "'order id:' and spaces removed")
    check(b({"order_id": "OD123400000000000100"})["order_id"] == "123400000000000100", "other numbers: saved without OD")
    check(b({"order_id": "123400000000000100", "channel": "Meestuffs Flipkart"})["order_id"] == "OD123400000000000100", "Flipkart numbers: saved with OD")

    print("Label Studio matching")
    M, S, P = server.match_orders, server.label_status, server.partial_digits
    orders = [{"order_id": "357111112222333344"}, {"order_id": "Order#357999990000111122"},
              {"order_id": "358222220000000000"}, {"order_id": "358222229999999999"},
              {"order_id": "3581446382401"}, {"order_id": "35814463"}, {"order_id": "359000011"}]
    m = M(["357111112222333344_1"], orders)
    check(len(m) == 1 and S(["357111112222333344_1"], m) == "matched" and P(["357111112222333344_1"], m) == 0, "_1 ending: full match, no note")
    m = M(["357999990000111122_1"], orders)
    check(len(m) == 1 and P(["357999990000111122_1"], m) == 0, "'Order#' saved ID: full match, no note", m)
    m = M(["357111119999999999_1"], orders)
    check(m == [] and S(["357111119999999999_1"], m) == "not_found", "two different complete IDs never match, though 8 digits are shared", m)
    check(M(["357111112222333345_1"], orders) == [], "not even when only the last digit differs")
    m = M(["358144638240177777_1"], orders)
    check([o["order_id"] for o in m] == ["3581446382401"] and S(["358144638240177777_1"], m) == "matched"
          and P(["358144638240177777_1"], m) == 13, "a cut-off saved ID matches the label that starts with it, with a note (longest wins)", m)
    m = M(["359000011234567890_1"], orders + [{"order_id": "359000011"}])
    check(len(m) == 2, "two entries tied on the same cut-off ID come back together", m)
    check(M(["3571111"], orders) == [], "fewer than 8 digits: not found")

    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers=H(tok), json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        mk = lambda **kw: c.post("/api/orders", headers=H(tok), json=kw).json()  # noqa: E731
        mk(order_id="357444445555666677", product_name="AARAV", customer_phone="919000000401", channel="Shop")
        mk(order_id="OD440000111122223333", product_name="MEERA", customer_phone="919000000402", channel="Shop")
        ids = lambda r: sorted(o["order_id"] for o in r.json())  # noqa: E731

        print("Orders search")
        check(ids(c.get("/api/orders", headers=H(tok), params={"q": "357444449999999999"})) == ["357444445555666677"],
              "search: the first 8 digits find it (rest differs)")
        check(ids(c.get("/api/orders", headers=H(tok), params={"order_id": "357444449999999999_1"})) == ["357444445555666677"],
              "order ID filter: first 8 digits")
        check(ids(c.get("/api/orders", headers=H(tok), params={"q": "357444"})) == ["357444445555666677"], "short search still works")
        check(ids(c.get("/api/orders", headers=H(tok), params={"q": "357440000000000000"})) == [], "7 shared digits: no match")
        check(ids(c.get("/api/orders", headers=H(tok), params={"q": "OD440000119999999999"})) == ["440000111122223333"], "Flipkart: first 8 digits after OD")

        print("Chats search")
        c.portal.call(server.record_message, "Shop", "919000000403", "in", "text", "my order 3576 1234 5555 6666", None, "received", "customer")
        c.portal.call(server.record_message, "Shop", "919000000401", "in", "text", "hello", None, "received", "customer")
        chats = lambda q: [x["customer_phone"] for x in c.get("/api/inbox/conversations", headers=H(tok), params={"q": q}).json()]  # noqa: E731
        check("919000000403" in chats("357612349999999999"), "an ID typed with spaces in a message is found by its first 8 digits")
        check("919000000401" in chats("357444449999999999"), "a chat is found by its saved order's first 8 digits")
        check("919000000403" not in chats("357612000000000000"), "7 shared digits: not found")
        c.portal.call(server.record_message, "Shop", "919000000404", "in", "text", "12 pens for 3581, then 4463 more, xq", None, "received", "customer")
        check("919000000404" not in chats("35814463"), "numbers that only make the ID when put together: not found")
        check("919000000404" in chats("pens") and "919000000404" in chats("xq") and "919000000401" in chats("AA"),
              "words in messages; two letters: the newest message and the names on orders")
        c.portal.call(server.record_message, "Shop", "919000000404", "in", "text", "thanks", None, "received", "customer")
        check("919000000404" in chats("pens") and "919000000404" not in chats("xq"), "older messages are searched from three letters on")
        found = [r["indexname"] for r in c.portal.call(server.db().fetch, "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()")]
        check("wa_messages_created_idx" in found and ("wa_messages_digits_trgm" in found) == ("wa_messages_body_trgm" in found), "the search indexes are there", found)

        print("Customer Data search")
        cd = c.get("/api/customer-data", headers=H(tok), params={"order_id": "357444449999999999"}).json()
        rows = cd["rows"] if isinstance(cd, dict) and "rows" in cd else cd.get("records", cd) if isinstance(cd, dict) else cd
        check("357444445555666677" in str(cd), "Customer Data: first 8 digits find the order", str(cd)[:300])

    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
    print(f"(dropped test schema {SCHEMA})")
