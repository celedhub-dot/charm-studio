"""A staff login can do the team's part of the chats, and nothing that is the owner's.

Runs the real app against a throwaway Postgres schema ("charm_test_staff_access") in the database from backend/.env,
with WhatsApp sends faked (nothing reaches Meta). All customers here are made up.

    cd backend
    .venv/Scripts/python.exe tests/test_staff_access.py
"""
import asyncio
import os
import secrets
import sys
import time
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_staff_access"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "", "AI_PROVIDER": "anthropic"})


async def sql(*queries):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        return [await conn.fetch(q) for q in queries]
    finally:
        await conn.close()


asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))

import employees  # noqa: E402
import security  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

# What a staff login can never do. Every new action of the app must be put either in employees.ENDPOINTS (staff may use
# it, with that permission) or here: before this list, the team was shown buttons that the server then refused.
NOT_FOR_STAFF = {
    "get_account", "update_profile", "logout_other_devices", "recent_logins", "system_status", "brand_refresh",
    "employee_access", "change_employee_access", "issue_employee_password", "set_employee_password", "reset_employee_code",
    "delete_order", "delete_all_orders", "inbox_clear_chat", "inbox_delete_chat", "inbox_delete_chats", "inbox_delete_messages",
    "inbox_edit_pending", "inbox_drop_pending", "save_ai_settings",
    "bot_learning_list", "bot_learning_update", "bot_learning_scan", "get_gift_qr", "upload_gift_qr", "delete_gift_qr",
    "connect_business_os", "share_from_business_os", "photos_from_business_os", "look_at_business_os",
}

sent = []


class FakeResp:
    status_code, text = 200, "{}"

    def json(self):
        return {"messages": [{"id": "wamid." + secrets.token_hex(6)}]}


async def fake_wa_post(cfg, path, payload):
    sent.append(payload)
    return FakeResp()


server.wa_post = fake_wa_post
passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def H(t):
    return {"Authorization": f"Bearer {t}"}


ASHA, RAVI, MEENA, KIRAN = (f"91900000000{i}" for i in range(1, 5))
CHAT = "/api/inbox/conversations/Shop/"
INQUIRY = "/api/inbox/staff-inquiries"
S = f'"{SCHEMA}".'

try:
    with TestClient(server.app) as c:
        own = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        own = c.post("/api/account/setup", headers=H(own), json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        c.post("/api/wa/numbers", headers=H(own), json={"label": "Shop", "phone_id": "1234567890", "token": "EAAtest-token-0123456789", "skip_check": True})
        temporary = c.post("/api/employee/temporary-password", headers=H(own)).json()["password"]
        staff = c.post("/api/auth/login", json={"email": employees.USERNAME, "password": temporary}).json()["token"]
        staff = c.post("/api/account/password", headers=H(staff), json={"current_password": "", "new_password": "employee-test-pass-481"}).json()["token"]
        key = c.post("/api/two-step/start", headers=H(staff), json={}).json()["key"].replace(" ", "")
        staff = c.post("/api/two-step/confirm", headers=H(staff), json={"code": security.totp_code(key, int(time.time() // 30))}).json()["token"]
        chats = ", ".join(f"('Shop','{p}','{n}','hello',1,now(),'{topic and 'open'}','{topic}','{oid}')" for p, n, topic, oid in (
            (ASHA, "Asha", "", ""), (RAVI, "Ravi", "payment", "OD1"), (MEENA, "Meena", "payment", "OD2"), (KIRAN, "Kiran", "other", "")))
        asyncio.run(sql(
            f"INSERT INTO {S}wa_contacts (number_label,customer_phone,name,last_preview,unread,last_inbound_at,inquiry_status,inquiry_topic,inquiry_order_id) VALUES {chats}",
            f"INSERT INTO {S}wa_messages (id,number_label,customer_phone,direction,body) SELECT 'm'||customer_phone,number_label,customer_phone,'in','hello' FROM {S}wa_contacts",
            f"INSERT INTO {S}orders (id,order_id,product_name,charm,source,channel,customer_phone,extra_charms) VALUES "
            f"('o1','OD1','Ravi','12','whatsapp','Shop','{RAVI}','5'), ('o2','OD2','Meena','12','whatsapp','Shop','{MEENA}','5')"))

        def do(m, url, body=None, who=staff):
            return c.request(m, url, headers=H(who), json=body)

        print("The chat's 3-dot menu")
        for state, field, want in (({"important": True, "important_note": "call back"}, "important_note", "call back"), ({"booking": True}, "booking_at", True),
                                   ({"pinned": True}, "pinned_at", True), ({"muted": True}, "muted", True), ({"muted": False}, "muted", False),
                                   ({"archived": True}, "archived", True), ({"archived": False}, "archived", False), ({"unread": False}, "unread", 0),
                                   ({"unread": True}, "unread", 1)):
            r = do("PATCH", CHAT + ASHA, state)
            got = r.json().get(field)
            check(r.status_code == 200 and (bool(got) is want if field.endswith("_at") else got == want), f"staff: {state}", r.text[:300])
        for page in ("important", "booking"):
            rows = do("GET", f"/api/inbox/conversations?{page}=true").json()
            check([x["customer_phone"] for x in rows] == [ASHA], f"the chat is on the team's {page} page", str(rows)[:300])

        print("Side popup")
        r = do("GET", "/api/inbox/alerts")
        check(r.status_code == 200 and [(a["customer_phone"], a["important"]) for a in r.json()] == [(ASHA, True)], "staff get the popup of the Important chat", r.text)

        print("Payment buttons and Clear")
        r = do("POST", f"{INQUIRY}/Shop/{RAVI}/payment", {"confirm": True})
        check(r.status_code == 200 and len(sent) == 1 and sent[0]["to"] == RAVI and "Payment received" in sent[0]["text"]["body"], "Payment received: the customer is told", (r.text, sent))
        r = do("POST", f"{INQUIRY}/Shop/{MEENA}/payment", {"confirm": False})
        check(r.status_code == 200 and len(sent) == 1, "Not paid: no message goes out", (r.text, sent))
        rows = asyncio.run(sql(f"SELECT order_id, charm, extra_charms, extra_paid FROM {S}orders ORDER BY id"))[0]
        check("5" in rows[0]["charm"] and "paid for extra" in rows[0]["charm"], "the paid extra is on the order", rows[0])
        check(rows[1]["charm"] == "12", "the unpaid extra is dropped", rows[1])
        r = do("POST", INQUIRY + "/clear", {"chats": [{"number_label": "Shop", "customer_phone": KIRAN}]})
        check(r.status_code == 200 and r.json() == {"cleared": 1}, "staff clear the selected inquiries", r.text)

        print("Read chat and + New Item")
        asyncio.run(sql(f"INSERT INTO {S}wa_messages (id,number_label,customer_phone,direction,body) VALUES ('k2','Shop','{KIRAN}','in','My order ID is 100000000000000009')"))
        READ, ITEM = CHAT + KIRAN + "/read-orders", {"name": "Royal Test Wallet", "charms": 1, "category": "Wallet", "colours": ["Black", "Tan"]}
        r = do("POST", READ)
        check(r.status_code == 200 and [o["order_id"] for o in r.json()["orders"]] == ["100000000000000009"], "Read chat finds the order in the messages", r.text[:300])
        rows = asyncio.run(sql(f"SELECT order_id FROM {S}orders WHERE customer_phone='{KIRAN}'"))[0]
        check([x["order_id"] for x in rows] == ["100000000000000009"], "and saves it for that customer", rows)
        r = do("POST", "/api/catalogue/items", ITEM)
        check(r.status_code == 200 and r.json()["name"] == "Royal Test Wallet", "+ New Item adds a product", r.text[:300])
        c.portal.call(lambda: server.FORM_SYNC["task"].cancel())  # the order form's draft in Meta: not from a test
        for who, t in (("staff", staff), ("the owner", own)):
            got = next((i for i in do("GET", "/api/catalogue/item-colours", who=t).json()["items"] if i["name"] == "Royal Test Wallet"), None)
            check(got and (got["category"], got["colours"]) == ("Wallet", ["Black", "Tan"]), f"{who} see it in the list with its category and colours", got)
        check(do("POST", "/api/catalogue/items", ITEM).status_code == 409, "the same name again is not added twice")

        print("Charms and colours out of stock")
        SHOP_PAGE = lambda on: do("PATCH", "/api/employee", {"key": "show:set-shop", "enabled": on}, own)  # noqa: E731
        bot = do("GET", "/api/settings", who=own).json()["bot"]
        colours = lambda out, who=staff: do("PUT", "/api/catalogue/colours-out", {"out": out}, who)  # noqa: E731
        seen = do("GET", "/api/settings").json()
        check(set(seen) == {"shop", "labels", "label_order"}, "the page is off: staff don't get the bot's messages", sorted(seen))
        check([do("PUT", "/api/settings/bot", {**bot, "charms_out": "3"}).status_code, colours({"Royal Test Wallet": ["Black"]}).status_code] == [403, 403], "and can't change the stock")
        SHOP_PAGE(True)
        seen = do("GET", "/api/settings").json()
        check(seen["bot"] == bot and len(seen["charm_chart"]) == len(server.charms.CHARMS) and seen["defaults"]["bot"] and "ai" not in seen and "templates" not in seen,
              "the owner switches it on: staff see the charms and the bot's messages, nothing else", sorted(seen))
        r = do("PUT", "/api/settings/bot", {**seen["bot"], "charms_out": "44, 3"})  # what the button "Charms out of stock" sends
        check(r.status_code == 200 and r.json()["bot"] == {**bot, "charms_out": "3, 44"} and server.charms_out() == [3, 44], "staff mark charms out of stock, the messages stay", r.text[:300])
        check(set(r.json()) == set(seen), "the answer holds no more than what staff may see", sorted(r.json()))
        r = colours({"Royal Test Wallet": ["Black"]})
        got = next(i for i in do("GET", "/api/catalogue/item-colours", who=own).json()["items"] if i["name"] == "Royal Test Wallet")
        check(r.status_code == 200 and got["out"] == ["Black"], "staff mark a colour out of stock, the owner sees it", r.text[:300])
        check(do("PUT", "/api/settings/bot", {**seen["bot"], "charms_out": ""}).json()["bot"]["charms_out"] == "" and colours({}).status_code == 200 and server.COLOURS_OUT == {}, "and all back in stock")
        SHOP_PAGE(False)
        check("bot" not in do("GET", "/api/settings").json() and colours({}).status_code == 403, "off again")
        do("PATCH", "/api/employee", {"key": "show:set-templates", "enabled": True}, own)
        r = do("PUT", "/api/settings/templates", {"confirmation": {"name": "order_saved", "language": "en"}})
        check(r.status_code == 200 and r.json()["templates"]["confirmation"]["name"] == "order_saved", "the Templates page gets back what staff saved on it", r.text[:300])
        do("PATCH", "/api/employee", {"key": "show:set-templates", "enabled": False}, own)

        print("What stays with the owner")
        r = do("PATCH", CHAT + ASHA, {"saved": True, "booking": False})
        kept = asyncio.run(sql(f"SELECT booking_at FROM {S}wa_contacts WHERE customer_phone='{ASHA}'", f"SELECT 1 FROM {S}saved_contacts"))
        check(r.status_code == 403 and "Saved contacts" in r.json()["detail"] and kept[0][0]["booking_at"] and not kept[1],
              "no saved contact while that page is off for staff, and nothing else changes", r.text)
        do("PATCH", "/api/employee", {"key": "show:set-saved", "enabled": True}, own)
        check(do("PATCH", CHAT + ASHA, {"saved": True}).json()["saved_contact"] is True, "allowed once the owner switches the page on")
        do("PATCH", "/api/employee", {"key": "show:set-saved", "enabled": False}, own)
        check(do("PATCH", CHAT + ASHA, {"saved": False}).status_code == 403, "and off again")
        check(do("PATCH", CHAT + ASHA, {"saved": False}, own).json()["saved_contact"] is False, "the owner always can")
        for m, url, body in (("POST", CHAT + ASHA + "/clear", None), ("DELETE", CHAT + ASHA, None),
                             ("POST", "/api/inbox/conversations/delete", {"chats": [{"number_label": "Shop", "customer_phone": ASHA}]}),
                             ("POST", "/api/inbox/messages/delete", {"label": "Shop", "phone": ASHA, "ids": ["m" + ASHA]})):
            check(do(m, url, body).status_code == 403, f"staff can't {m} {url.replace(ASHA, '...')}")
        check(len(asyncio.run(sql(f"SELECT 1 FROM {S}wa_messages WHERE customer_phone='{ASHA}'"))[0]) == 1, "the chat and its messages are still there")

        print("The owner's switches")
        # Payment received, Read chat, + New Item. 409 = allowed, but it was already done above
        for off, want in (("text", [403, 200, 409]), ("edit", [403, 403, 409]), ("create", [409, 403, 403])):
            do("PATCH", "/api/employee", {"key": off, "enabled": False}, own)
            got = [do("POST", u, b).status_code for u, b in ((f"{INQUIRY}/Shop/{RAVI}/payment", {"confirm": True}), (READ, None), ("/api/catalogue/items", ITEM))]
            check(got == want, f"payment, Read chat and + New Item without the permission '{off}'", got)
            do("PATCH", "/api/employee", {"key": off, "enabled": True}, own)
        check(do("POST", READ).status_code == 200, "all back on")
        do("PATCH", "/api/employee", {"key": "chats", "enabled": False}, own)
        check({do(m, u, b).status_code for m, u, b in (("PATCH", CHAT + ASHA, {"pinned": True}), ("GET", "/api/inbox/alerts", None),
                                                      ("POST", INQUIRY + "/clear", {"chats": []}), ("POST", READ, None))} == {403}, "none of it without 'Read chats'")
        chat_pages = {"chats", "important", "order-booking", "scan", "staff-inquiries"}
        check(all(employees.refused(a, chat_pages) for a in ("inbox_chat_state", "inbox_alerts", "inbox_read_orders")) and employees.refused("clear_team_inquiries", {"staff-inquiries"})
              and employees.refused("confirm_inquiry_payment", {"staff-inquiries"}) and employees.refused("add_item", {"products", "labels", "dashboard"}), "none of it when the pages are switched off")

        print("Nothing forgotten")
        actions = {r.endpoint.__name__ for r in server.api.routes}
        undecided = actions - set(employees.ENDPOINTS) - server.OWNER_ONLY - NOT_FOR_STAFF
        check(not undecided, "every action is either allowed for staff or listed as not for staff", sorted(undecided))
        check(not NOT_FOR_STAFF & set(employees.ENDPOINTS) and NOT_FOR_STAFF <= actions, "that list has no old or allowed actions",
              sorted((NOT_FOR_STAFF & set(employees.ENDPOINTS)) | (NOT_FOR_STAFF - actions)))
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
    print(f"(dropped test schema {SCHEMA})")
