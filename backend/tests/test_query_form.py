"""The Query form (owner, 19 Dec 2026; docs/QUERY_FORM_DESIGN.md): its 8 topics, how the bot routes a filled form,
the typed delivery and photo questions, gift wrap with the payment QR, open queries, the red label notes and the
Team Inquiry Chat (dates, topics, Clear). Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_query_form.py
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

SCHEMA = "charm_test_query_form"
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

import query_form  # noqa: E402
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
    is_success = True

    def json(self):
        return {"messages": [{"id": f"wamid.Q{len(sent)}"}]}


async def fake_post(cfg, path, body):
    sent.append(body)
    return Resp()


async def fake_upload(cfg, data, mime, filename):
    return "media-qr-1"


server.wa_post = fake_post
server.wa_upload = fake_upload
FLIP = "Test Shop Flipkart"
CFG = {"logical_id": FLIP, "label": FLIP, "provider": "meta", "phone_id": "1", "token": "x", "active": True}


def texts(since):
    out = []
    for x in sent[since:]:
        if x["type"] == "text":
            out.append(x["text"]["body"])
        elif x["type"] == "interactive":
            out.append(x["interactive"]["body"]["text"])
        elif x["type"] == "image":
            out.append(x["image"]["caption"])
    return out


def form_answer(**kw):
    return query_form.reply_text({"topic": "other", "option": "", "order_id": "", "need_by": "", "details": "", "photos": [], **kw})


try:
    print("The form: 8 topics, each with its own options")
    flow = query_form.flow_json()
    topics = flow["screens"][0]["layout"]["children"][0]["list-items"]
    check([t["main-content"]["title"] for t in topics] == ["Change my order", "Delivery", "Photo before dispatch", "Gift",
                                                         "Problem with item", "Cancel or return", "Bulk / logo / custom",
                                                         "Something else"], "the 8 topics in order")
    check(all(len(t["main-content"]["description"]) <= 20 and len(t["main-content"]["title"]) <= 30 for t in topics),
          "titles and descriptions within Meta's limits")
    check({t["on-click-action"]["next"]["name"] for t in topics} == {"DETAILS"}, "one route out of the topic screen")
    photo_on = {t["id"]: t["on-click-action"]["payload"]["show_photo"] for t in topics}
    check(photo_on == {"change": False, "delivery": False, "photo": False, "gift": False, "problem": True, "cancel": False,
                       "bulk": True, "other": False}, "a photo box only for Problem and Bulk", photo_on)
    q = query_form.parse(json.dumps({"flow_token": "query-form", "topic": "problem", "option": "damaged", "order_id": " OD1 ",
                                     "details": "torn  cover", "photos": [{"id": "m1", "file_name": "a.jpg", "mime_type": "image/jpeg"}]}))
    check(q and q["option"] == "damaged" and q["order_id"] == "OD1" and q["details"] == "torn cover" and q["photos"][0]["id"] == "m1",
          "the answer is read, with its photos", q)
    check(query_form.parse(json.dumps({"a_name": "Asha", "order_id": "1"})) is None, "an order form answer isn't a query")
    text = query_form.reply_text(q)
    check(text.splitlines()[:2] == ["Query form", "Topic: Problem with item - Damaged item"] and "Photos: 1" in text, "Chats shows it", text)
    back = query_form.read_text("[photo]\n" + text)
    check(back["topic"] == "problem" and back["option"] == "damaged" and back["photos"] == 1, "the bot reads it back", back)
    check(query_form.label_alerts("photo", "", "", False, "") == ["SEND PHOTO BEFORE DISPATCH"]
          and query_form.label_alerts("delivery", "needby", "24 Dec", False, "") == ["NEEDED BY 24 DEC"]
          and query_form.label_alerts("cancel", "cancel", "", False, "") == ["CANCEL ASKED, DON'T MAKE"]
          and query_form.label_alerts("delivery", "where", "", False, "") == []
          and query_form.label_alerts("problem", "damaged", "", True, "torn")[-1] == "PHOTOS IN CHAT, CHECK THE CHAT",
          "the red label notes")

    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                     json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        H = {"Authorization": f"Bearer {tok}"}
        server.ORDER_FORMS[FLIP] = {"live_id": "1111", "draft_id": "1111"}
        server.QUERY_FORMS[FLIP] = {"live_id": "3333", "draft_id": "3333"}

        def contact(phone):
            c.portal.call(server.record_message, FLIP, phone, "in", "text", "hello", None, "received", "customer")
            c.portal.call(server.record_message, FLIP, phone, "out", "text", "Thank you!", None, "sent", "bot")  # not a new chat

        def order(oid, phone, label=False):
            c.portal.call(lambda: server.db().execute(
                "INSERT INTO orders (id, order_id, product_name, charm, channel, customer_phone, source) "
                "VALUES ($1,$2,'Wallet: Asha','12',$3,$4,'bot')", oid + "-row", oid, FLIP, phone))
            if label:
                c.portal.call(lambda: server.db().execute(
                    "INSERT INTO label_customers (order_key, order_id) VALUES ($1, $1)", oid))

        def inquiry(phone):
            return c.portal.call(server.db().fetchrow, "SELECT * FROM wa_contacts WHERE customer_phone=$1", phone)

        print("Other queries opens the Query form")
        contact("919000001001")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001001", "Other queries")
        p = sent[-1]["interactive"]
        check(p["type"] == "flow" and p["action"]["parameters"]["flow_id"] == "3333"
              and p["action"]["parameters"]["flow_cta"] == "Raise a query"
              and p["action"]["parameters"]["flow_action_payload"] == {"screen": "TOPIC", "data": {"order_id": ""}},
              "the Query form, on the topic screen", p)

        print("Change my order: the order form to edit, or 'already being made'")
        contact("919000001002")
        order("357900002222000011", "919000001002")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001002", form_answer(topic="change", option="name"))
        p = sent[-1]["interactive"]
        check(p["type"] == "flow" and p["action"]["parameters"]["flow_cta"] == "Edit details"
              and p["action"]["parameters"]["flow_action_payload"]["data"]["order_id"] == "357900002222000011",
              "label not downloaded: the order form with Edit details", p)
        check(inquiry("919000001002")["inquiry_status"] is None, "no team query for a change the bot settles")
        contact("919000001003")
        order("357900002222000022", "919000001003", label=True)
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001003", form_answer(topic="change", option="name"))
        check(texts(n) and "already being made" in texts(n)[-1] and inquiry("919000001003")["inquiry_status"] is None,
              "label downloaded: the bot says no, no team query", texts(n))

        print("Typed change: 'order me name change karwana hai' gets the form to edit, never the charm question")
        contact("919000002009")
        c.portal.call(lambda: server.db().execute(  # waiting for its charm (pending): its label isn't made
            "INSERT INTO orders (id, order_id, product_name, charm, channel, customer_phone, source) "
            "VALUES ('p9','OD357900002222000099','Wallet: Asha','',$1,'919000002009','pending')", FLIP))
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000002009", "Order me name change karwana hai")
        p = sent[-1].get("interactive") or {}
        check(p.get("type") == "flow" and p["action"]["parameters"]["flow_cta"] == "Edit details"
              and p["action"]["parameters"]["flow_action_payload"]["data"]["order_id"] == "OD357900002222000099"
              and not any("charm" in t.lower() for t in texts(n)), "pending order: the order form with Edit details", texts(n))
        c.portal.call(server.handle_bot_message, CFG, "919000002009", form_answer(topic="change", option="name"))
        check((sent[-1].get("interactive") or {}).get("action", {}).get("parameters", {}).get("flow_cta") == "Edit details",
              "the Query form's Change my order too (not 'already being made')")
        contact("919000002010")
        order("357900002222000100", "919000002010", label=True)
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000002010", "mujhe naam badalna hai")
        check(texts(n) and "already being made" in texts(n)[-1], "label downloaded: already being made", texts(n))
        kinds = {m: server.edit_asked(m) for m in (
            "spelling galat hai", "Change 19 to 5 charm", "Colour change ho skta hai kya", "Replace the name with Deepa",
            "Can I add one more charm", "31 bhi add krna hai charm", "add prefix Adv.", "usme camera wala logo bhi add krna hai",
            "Do pen pe alag name likh na hai", "Means two different names in two different pens",
            "any update on my name keychain?", "Kab aayega", "No extra charms needed", "Extra nahi chahiye charm",
            "Hame name Asha likhana hai", "Will it charge extra?")}
        check(list(kinds.values()) == ["change"] * 4 + ["extra"] * 4 + ["names"] * 2 + [""] * 6, "the keywords", kinds)
        contact("919000002012")
        order("357900002222000120", "919000002012")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000002012", "Can I add one more charm, no 7")
        check("Rs 20" in texts(n)[-1] and sent[-1]["interactive"]["action"]["parameters"]["flow_cta"] == "Edit details" and inquiry("919000002012")["inquiry_status"] == "open",
              "an extra charm: Rs 20, the form, and the team is told", texts(n))
        contact("919000002013")
        order("357900002222000130", "919000002013")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000002013", "Do pen pe alag alag name likhna hai")
        check("name for each item" in texts(n)[-1] and sent[-1]["interactive"]["action"]["parameters"]["flow_cta"] == "Edit details", "different names: Combo in the form", texts(n))

        print("'Query thi kuch' gets the Query form")
        check([server.query_asked(m) for m in ("Query thi kuch", "mujhe kuch puchna hai", "Mujhe kuch batana hai", "ek sawal hai",
                                               "name batana hai", "Kab aayega", "charm 5")] == [True] * 4 + [False] * 3,
              "what counts as 'I have a query'")
        contact("919000002014")
        order("357900002222000140", "919000002014")
        c.portal.call(server.handle_bot_message, CFG, "919000002014", "Query thi kuch")
        p = sent[-1].get("interactive") or {}
        check(p.get("type") == "flow" and p["action"]["parameters"]["flow_cta"] == "Raise a query"
              and p["action"]["parameters"]["flow_action_payload"]["data"]["order_id"] == "357900002222000140", "the Query form", p)

        print("The same question is never asked a 3rd time: the chat goes to the team")
        contact("919000002011")
        q = "Which charm would you like?"
        for _ in range(2):
            c.portal.call(server.record_message, FLIP, "919000002011", "in", "text", "kuch aur", None, "received", "customer")
            c.portal.call(server.record_message, FLIP, "919000002011", "out", "text", q, None, "sent", "bot")
        c.portal.call(server.record_message, FLIP, "919000002011", "in", "text", "kuch aur", None, "received", "customer")
        n = len(sent)
        c.portal.call(server.asked_twice, CFG, "919000002011", q, {"order_id": "357900002222000111"}, "")
        check(texts(n) == [server.TEAM_HANDOFF] and inquiry("919000002011")["inquiry_status"] == "open",
              "handed to the team once", texts(n))
        n = len(sent)
        check(c.portal.call(server.asked_twice, CFG, "919000002011", q, {}, "") and texts(n) == [], "then quiet, waiting for the team")
        check(not c.portal.call(server.asked_twice, CFG, "919000001002", q, {}, ""), "asked once: asked again as usual")

        print("Extra charm from the order form: asked on its own with the payment QR, then confirmed by the team")
        contact("919000002017")
        c.portal.call(lambda: server.db().execute(
            "INSERT INTO orders (id, order_id, product_name, charm, extra_charms, channel, customer_phone, source) "
            "VALUES ('x-2017','OD357900002222000099','Sachin','31','43',$1,'919000002017','whatsapp')", FLIP))
        n = len(sent)
        check(c.portal.call(server.ask_extra_payment, CFG, "919000002017", "OD357900002222000099", "English"), "asked")
        got_msgs = [str(m) for m in sent[n:]]
        ask = next((t for t in got_msgs if "Extra charm: 43" in t), "")
        check("₹20" in ask and "screenshot" in ask, "the extra charm, its price and the screenshot ask", got_msgs)
        row = inquiry("919000002017")
        check(row["inquiry_status"] == "open" and row["inquiry_topic"] == "payment"
              and row["inquiry_order_id"] == "OD357900002222000099", "waiting under Payment in Team Inquiry Chat", dict(row))
        check(server.query_form.label_alerts("payment", "extra", "", False, "") == ["EXTRA PAYMENT PENDING, CHECK THE CHAT"],
              "the label tells the packer the payment is pending")
        n = len(sent)
        c.portal.call(server.ask_extra_payment, CFG, "919000002017", "OD357900002222000099", "English")
        check(len(sent) == n, "the same extras are not asked twice")
        c.portal.call(server.payment_proof, CFG, "919000002017", "wamid.PROOF1", True)
        c.portal.call(server.payment_proof, CFG, "919000002017", "wamid.PROOF2", True)
        row = inquiry("919000002017")
        thanks = [m for m in sent[n:] if "payment screenshot" in str(m)]
        check(row["inquiry_photos"] and row["inquiry_proof"] == "wamid.PROOF2" and len(thanks) == 1,
              "the screenshot goes with the query; thanked once", (dict(row), len(thanks)))
        got = c.get("/api/inbox/staff-inquiries", headers=H, params={"status": "open", "topic": "payment"}).json()
        check(any(g["customer_phone"] == "919000002017" and g["inquiry_proof"] == "wamid.PROOF2" for g in got),
              "the Payment confirmation button lists it with the screenshot")
        old_active = server.active_numbers
        server.active_numbers = lambda *a, **k: [CFG]
        n = len(sent)
        r = c.post(f"/api/inbox/staff-inquiries/{FLIP}/919000002017/payment", headers=H, json={"confirm": True})
        server.active_numbers = old_active
        charm = c.portal.call(server.db().fetchval, "SELECT string_agg(charm, ',') FROM orders WHERE customer_phone='919000002017'")
        check(r.status_code == 200 and "43 (paid for extra)" in (charm or "") and inquiry("919000002017")["inquiry_status"] == "resolved"
              and any("Payment received" in str(m) for m in sent[n:]), "Payment received: on the label, resolved, customer told",
              (r.status_code, r.text, charm))
        r = c.post(f"/api/inbox/staff-inquiries/{FLIP}/919000002017/payment", headers=H, json={"confirm": True})
        check(r.status_code == 409, "no payment waiting: refused")

        print("Side popup: unread messages on Important chats and about bulk orders")
        def say(phone, text):
            c.portal.call(server.record_message, FLIP, phone, "in", "text", text, None, "received", "customer")
        def popup(phone):
            return next((a for a in c.get("/api/inbox/alerts", headers=H).json() if a["customer_phone"] == phone), None)
        def mark(phone, **kw):
            r = c.patch(f"/api/inbox/conversations/{FLIP}/{phone}", headers=H, json=kw)
            check(r.status_code == 200, f"chat updated {kw}", r.text)
        say("919000002021", "Hello")
        check(popup("919000002021") is None, "an ordinary message gives no popup")
        say("919000002021", "We need 100 pcs in bulk")
        first = popup("919000002021")
        say("919000002021", "ok")
        check(first and first["bulk"] and "100 pcs" in first["text"] and popup("919000002021")["id"] == first["id"],
              "a bulk message gives one popup, kept after a later ok", first)
        mark("919000002021", muted=True)
        check(popup("919000002021") is None, "a muted chat gives none")
        mark("919000002021", muted=False, unread=False)
        check(popup("919000002021") is None, "reading the chat ends it")
        say("919000002021", "thanks")
        check(popup("919000002021") is None, "a bulk message already read doesn't come back")
        say("919000002022", "Hello")
        mark("919000002022", important=True)
        one = popup("919000002022")
        say("919000002022", "Any update")
        two = popup("919000002022")
        check(one and one["important"] and not one["bulk"] and two["text"] == "Any update" and two["id"] != one["id"],
              "an Important chat: each new message is a new popup", (one, two))

        print("A query with bulk words sits under Bulk")
        check([server.inquiry_topic("human_request", m) for m in (
            "We are interested in your customized product in bulk quantities", "wholesale rate?", "100 pcs chahiye",
            "thok me chahiye", "where is my parcel")] == ["bulk"] * 4 + ["other"], "the bulk words")
        contact("919000002015")
        c.portal.call(server.flag_staff_inquiry, FLIP, "919000002015", "human_request",
                      "Hello, we are interested in your customized product in bulk quantities.")
        row = inquiry("919000002015")
        check(row["inquiry_topic"] == "bulk" and row["inquiry_reason"] == "custom_order", "flagged under Bulk", dict(row))
        got = c.get("/api/inbox/staff-inquiries", headers=H, params={"status": "open", "topic": "bulk"}).json()
        check("919000002015" in {g["customer_phone"] for g in got}, "the Bulk button shows it")
        contact("919000002016")
        c.portal.call(server.flag_staff_inquiry, FLIP, "919000002016", "human_request", "please call me")
        c.portal.call(server.chase_open_query, CFG, "919000002016", "we need 200 pieces in bulk", "")
        check(inquiry("919000002016")["inquiry_topic"] == "bulk", "a later bulk message moves it under Bulk")
        c.portal.call(lambda: server.db().execute(
            "UPDATE wa_contacts SET inquiry_status='resolved' WHERE customer_phone IN ('919000002015','919000002016')"))

        print("Delivery: the app's date; a needed-by date goes to the team and the label")
        contact("919000001004")
        order("357900002222000033", "919000001004")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001004", "Mera order kab aayega")
        check(texts(n) == ["Please check your delivery date in the Flipkart app: open My Orders and tap your order."],
              "typed 'kab aayega' on a Flipkart number: check the Flipkart app", texts(n))
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001004",
                      form_answer(topic="delivery", option="needby", need_by="24 Dec", details="birthday"))
        row = inquiry("919000001004")
        check(row["inquiry_status"] == "open" and row["inquiry_topic"] == "delivery" and row["inquiry_need_by"] == "24 Dec"
              and row["inquiry_order_id"] == "357900002222000033", "the team gets it, with the date and the order", dict(row))
        alerts = c.portal.call(server.query_alerts, [{"order_id": "357900002222000033", "channel": FLIP, "customer_phone": "919000001004"}])
        check(alerts == ["NEEDED BY 24 DEC"], "the label says NEEDED BY", alerts)

        print("Photo before dispatch: we will try to share it, and the label note")
        contact("919000001005")
        order("357900002222000044", "919000001005")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001005", "Please send me photo before dispatch")
        check(texts(n) == ["We will try to share the photo with you."] and inquiry("919000001005")["inquiry_topic"] == "photo", "typed: We will try", texts(n))
        stamp = server.add_alerts(server.order_stamp({"order_id": "357900002222000044", "product_name": "Asha"}),
                                  c.portal.call(server.query_alerts, [{"order_id": "357900002222000044"}]))
        check(isinstance(stamp[1][1], server.Alert) and stamp[1][1] == "SEND PHOTO BEFORE DISPATCH", "printed in red on the label", stamp[1][:3])

        print("An open query: the customer chases once, then quiet")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001005", "Any update?")
        c.portal.call(server.handle_bot_message, CFG, "919000001005", "any update??")
        check(texts(n) == ["Your query is with our team. Someone will reply here soon."], "reassured once", texts(n))
        check("any update??" in inquiry("919000001005")["inquiry_message"], "the messages are added to the query")

        print("Cancel: the app, the team and the label")
        contact("919000001006")
        order("357900002222000055", "919000001006")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001006", form_answer(topic="cancel", option="cancel"))
        check("Flipkart app" in texts(n)[-1] and inquiry("919000001006")["inquiry_topic"] == "cancel", "cancel in the app, team told", texts(n))
        check(c.portal.call(server.query_alerts, [{"order_id": "357900002222000055"}]) == ["CANCEL ASKED, DON'T MAKE"], "the CANCEL note")

        print("Gift wrap: Rs 40, the QR, the label asks to check the payment")
        r = c.post("/api/settings/gift-qr", headers=H, files={"file": ("qr.jpg", b"\xff\xd8fake-jpeg", "image/jpeg")})
        check(r.status_code == 200 and c.get("/api/settings/gift-qr", headers=H).content == b"\xff\xd8fake-jpeg", "the QR is uploaded", r.text)
        check(c.post("/api/settings/gift-qr", headers=H, files={"file": ("a.txt", b"x", "text/plain")}).status_code == 400, "only pictures")
        contact("919000001007")
        order("357900002222000066", "919000001007")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001007", form_answer(topic="gift", option="wrap"))
        b = sent[-1]["interactive"]
        check(b["type"] == "button" and "Rs 40" in b["body"]["text"]
              and [x["reply"]["title"] for x in b["action"]["buttons"]] == ["Yes, add gift wrap", "No, thanks"], "asks with Yes / No", b)
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001007", "Yes, add gift wrap")
        check(sent[-1]["type"] == "image" and sent[-1]["image"]["id"] == "media-qr-1" and "screenshot" in sent[-1]["image"]["caption"],
              "Yes: the QR, asking for the screenshot", sent[n:])
        notes = c.portal.call(server.db().fetchval, "SELECT notes FROM orders WHERE order_id='357900002222000066'")
        check(server.GIFT_NOTE in notes, "the order's notes", notes)
        check(c.portal.call(server.query_alerts, [{"order_id": "357900002222000066", "notes": notes}]) == [server.GIFT_NOTE],
              "the label: GIFT WRAP Rs 40 - check payment")

        print("Problem with item without photos: asked to share them in the chat")
        contact("919000001008")
        n = len(sent)
        c.portal.call(server.handle_bot_message, CFG, "919000001008", form_answer(topic="problem", option="missing", order_id="OD3579000000001"))
        check("share photos" in texts(n)[-1] and inquiry("919000001008")["inquiry_order_id"] == "OD3579000000001", "asks for photos", texts(n))

        print("Photos from the form show in the chat")
        value = {"messages": [{"id": "wamid.QF1", "from": "919000001009", "timestamp": "1766100000", "type": "interactive",
                               "interactive": {"type": "nfm_reply", "nfm_reply": {"response_json": json.dumps({
                                   "flow_token": "query-form", "topic": "bulk", "details": "50 keychains",
                                   "photos": [{"id": "mp1", "file_name": "logo.png", "mime_type": "image/png"}]})}}}]}
        server.WA_ALL.append({**CFG, "bot_mode": "off"})
        c.portal.call(server.process_value, {**CFG, "bot_mode": "off"}, value)
        rows = c.portal.call(server.db().fetch, "SELECT kind, body, media_id FROM wa_messages WHERE customer_phone='919000001009' ORDER BY created_at, kind DESC")
        check([r["kind"] for r in rows] == ["text", "image"] and rows[0]["body"].startswith("Query form\nTopic: Bulk / logo / custom")
              and rows[1]["media_id"] == "mp1", "the answer and its photo", [dict(r) for r in rows])

        print("The order form's optional photo: in the chat and on the label, not read as a screenshot")
        item = server.BOT_RULE["categories"][0]["title"]
        def filled(mid, phone, oid, **more):
            c.portal.call(server.process_value, {**CFG, "bot_mode": "off"}, {"messages": [{
                "id": mid, "from": phone, "timestamp": "1766100000", "type": "interactive", "interactive": {
                    "type": "nfm_reply", "nfm_reply": {"response_json": json.dumps({
                        "flow_token": "order-form", "order_id": oid, "mode": "single", "a_item": item, "a_name": "Asha", **more})}}}]})
        filled("wamid.OF1", "919000002031", "OD357900002222000131", photos=[{"id": "op1", "file_name": "logo.jpg", "mime_type": "image/jpeg"}])
        filled("wamid.OF2", "919000002032", "OD357900002222000132", photos=[])
        rows = c.portal.call(server.db().fetch, "SELECT kind, body, media_id, ai_note FROM wa_messages WHERE customer_phone='919000002031' ORDER BY kind DESC")
        check([r["kind"] for r in rows] == ["text", "image"] and rows[0]["body"].endswith("Photos: 1") and rows[1]["media_id"] == "op1",
              "the answer and its photo", [dict(r) for r in rows])
        from datetime import datetime, timezone
        reads = []
        async def no_read(cfg, media_id):
            reads.append(media_id)
        old_read, server.read_screenshot = server.read_screenshot, no_read
        said = c.portal.call(server.bot_input, CFG, FLIP, "919000002031", datetime(2020, 1, 1, tzinfo=timezone.utc))
        server.read_screenshot = old_read
        check("Asha" in said and "hoto" not in said and not reads, "the bot reads the details, not the photo", (said, reads))
        lab = lambda phone, oid: c.portal.call(server.query_alerts, [{"order_id": oid, "channel": FLIP, "customer_phone": phone, "notes": ""}])  # noqa: E731
        check(lab("919000002031", "357900002222000131") == ["CUSTOMER PHOTO IN CHAT, CHECK THE CHAT"], "the label tells the packer")
        check(lab("919000002032", "357900002222000132") == [] and lab("919000002031", "357900002222000999") == [],
              "no photo, or another order: nothing on the label")

        print("Team Inquiry Chat: dates, topics, Clear")
        got = c.get("/api/inbox/staff-inquiries", headers=H, params={"status": "open"}).json()
        check(len(got) >= 5 and {"delivery", "photo", "cancel", "gift", "problem"} <= {g["inquiry_topic"] for g in got}, "the topics", got)
        got = c.get("/api/inbox/staff-inquiries", headers=H, params={"status": "open", "topic": "photo"}).json()
        check([g["customer_phone"] for g in got] == ["919000001005"], "a topic button shows only that topic", got)
        got = c.get("/api/inbox/staff-inquiries", headers=H, params={"status": "open", "date_from": "2020-01-01", "date_to": "2020-01-03"}).json()
        check(got == [], "other dates: none")
        check(c.get("/api/inbox/staff-inquiries", headers=H, params={"date_from": "19-12"}).status_code == 400, "a bad date is refused")
        c.portal.call(lambda: server.db().execute(
            "UPDATE wa_contacts SET inquiry_status='open', inquiry_reason='urgent_delivery', inquiry_topic='', "
            "inquiry_updated_at=now() WHERE customer_phone='919000001001'"))
        got = c.get("/api/inbox/staff-inquiries", headers=H, params={"status": "open", "topic": "delivery"}).json()
        check({g["customer_phone"] for g in got} == {"919000001001", "919000001004"}, "a query the AI found in chat sits under its topic", got)
        r = c.post("/api/inbox/staff-inquiries/clear", headers=H, json={"chats": [
            {"number_label": FLIP, "customer_phone": "919000001005"}, {"number_label": FLIP, "customer_phone": "919000001006"}]})
        check(r.json() == {"cleared": 2} and inquiry("919000001005")["inquiry_status"] == "resolved", "Clear: both resolved", r.text)
        check(c.portal.call(server.query_alerts, [{"order_id": "357900002222000044"}]) == [], "and their label notes are gone")
    print(f"\n{passed} checks passed")
finally:
    asyncio.run(drop())
