"""The bot after an order is saved: changes, doubts and extras, replies to the item list, staff questions, the Query form,
and the rarer kinds of WhatsApp messages. Every path no other test walks. Made-up chats, faked WhatsApp and AI.

    cd backend
    .venv/Scripts/python.exe tests/test_bot_followups.py
"""
import hashlib
import hmac

from made_up_shop import LABEL, Shop

SECRET = "made-up-app-secret"
shop = Shop("bot_followups", META_APP_SECRET=SECRET)
s, say, check, order, draft = shop.server, shop.say, shop.check, shop.order, shop.draft
NOTE = s.SCREENSHOT_NOTE


def P(n):
    return f"9190000009{n:02}"


def A(n):
    return f"3600000000000009{n:02}"


def gives(**details):
    return {"action": "collect", **details}


async def no(*_, **__):
    return False


async def fails(*_, **__):
    raise RuntimeError("made-up failure")


def contact(n):
    return dict(shop.db("fetchrow", "SELECT * FROM wa_contacts WHERE customer_phone=$1", P(n)))


with shop as c:
    with shop.part("Changes to a saved order"):
        form = "Order form\nQuantity: {}\nOrder ID: {}\nWallet - Name: Asha, Charm: 12\n{}"
        two = "Set 2: Wallet - Name: Ravi, Charm: 13"
        shop.save(P(1), A(1), product_name="Asha", charm="5 (Infinite love)")
        out = say(P(1), form.format(2, A(1), two))
        o = order(P(1), A(1))
        check(o["quantity"] == "2" and "Ravi" in o["product_name"] and "Set 2: Ravi" in out, "the form again for two sets", (out, o))
        with shop.live_form():
            out = say(P(1), form.format(2, A(1), two.replace("Ravi", "Dev")))
            check("[flow Edit details]" in out and "Dev" in order(P(1), A(1))["product_name"], "and confirmed with Edit details when the form is live", out)
        out = say(P(1), form.format(1, A(1), "").strip(), turn=gives(product_name="Asha", charm="12"))
        o = order(P(1), A(1))
        check(o["quantity"] == "" and o["product_name"] == "Asha", "back to one set: the label's quantity counts", (out, o))
        shop.save(P(2), A(2), product_name="Priya")
        out = say(P(2), "Dr. Priya", turn=gives(product_name="Dr. Priya", charm="9"))
        check(order(P(2), A(2))["product_name"] == "Dr. Priya" and not order(P(2), A(2))["charm"], "'Dr.' on a saved name: the doctor keychain, no charm", (out, order(P(2), A(2))))
        shop.save(P(3), A(3), product_name="Asha", charm="5 (Infinite love)")
        say(P(3), "", note=f"{NOTE}: Order ID {A(3)} | Product: Customized Wallet with Name and Charm")
        out = say(P(3), "add 2 more pens")
        check("₹80" in out and order(P(3), A(3))["extra_pens"] == "- | -", "two more pens: the price, and the names are asked", (out, order(P(3), A(3))))
        out = say(P(3), "pens for Ravi and Dev, and charm 7", turn=gives(extra_pens="Ravi | Dev", charm="7"))
        o = order(P(3), A(3))
        check(o["extra_pens"] == "Ravi | Dev" and o["charm"].startswith("7 "), "their names and a new charm in one message", (out, o))
        out = say(P(3), "Add 2 pens", turn=gives(extra_pens="- | -"))
        check(order(P(3), A(3))["extra_pens"] == "Ravi | Dev" and "₹160" not in out, "the same 2 pens asked again are not 2 more", (out, order(P(3), A(3))))
        shop.run(s.ask_extra_payment, shop.cfg, P(3), A(3), "English")
        query = lambda n: shop.run(s.db().fetchval, "SELECT inquiry_topic || ' ' || inquiry_status FROM wa_contacts WHERE customer_phone=$1", P(n))  # noqa: E731
        check(query(3) == "payment open", "the payment is waited for", query(3))
        out = say(P(3), "ji nahi, extra pen nahi chahiye", turn=gives(extra_pens="Ravi | Dev | -"))
        check(not order(P(3), A(3))["extra_pens"] and "nothing to pay" in out and "₹" not in out and query(3) == "change open",
              "'no extra pen': the pens go, and the team's query says there is nothing to pay", (out, order(P(3), A(3)), query(3)))
        for n, words, turn, names in ((60, "Diary aur pen dono pe naam Asha hi likhna", gives(product_name="Asha", extra_pens="-"), "Asha"),
                                      (61, "2 no name = Ravi", gives(extra_pens="Ravi"), "Asha | Ravi"),
                                      (62, "Diary with pen\nAsha", gives(extra_pens="Asha"), "Asha")):
            shop.save(P(n), A(n), product_name="Asha", charm="5 (Infinite love)")
            out = say(P(n), words, turn=turn)
            check(not order(P(n), A(n))["extra_pens"] and "₹40" not in out and order(P(n), A(n))["product_name"] == names,
                  f"{words!r} is no extra pen, and no name is lost", (out, order(P(n), A(n))))
        out = say(P(63), f"{A(63)} wallet aur pen, name Asha, charm 5", turn=gives(order_id=A(63), product_name="Asha", charm="5", extra_pens="-"))
        check(not order(P(63), A(63))["extra_pens"] and "₹40" not in out, "'wallet aur pen' with the order: nothing extra", (out, order(P(63), A(63))))
        shop.save(P(64), A(64), product_name="Asha", charm="5 (Infinite love)")
        say(P(64), "1 extra pen for Ravi", turn=gives(extra_pens="Ravi"))
        shop.run(s.confirm_extra_charms, order(P(64), A(64))["id"], s.ExtraCharmsIn(confirm=True))
        out = say(P(64), "add one more pen for Dev", turn=gives(extra_pens="Dev"))
        check(order(P(64), A(64))["extra_pens"] == "Ravi (paid for extra) | Dev" and "₹40" in out and "₹80" not in out, "a pen already paid is not charged again",
              (out, order(P(64), A(64))))
        shop.sent.clear()
        shop.run(s.ask_extra_payment, shop.cfg, P(64), A(64), "English")
        check("Extra pen: 1 (₹40 each)" in str(shop.sent) and "Total: ₹40" in str(shop.sent), "the payment request is for the new pen only", shop.sent)
        shop.run(s.confirm_extra_charms, order(P(64), A(64))["id"], s.ExtraCharmsIn(confirm=False))
        o = order(P(64), A(64))
        check(o["extra_pens"] == "Ravi" and o["extra_paid"], "the new pen is dropped, the paid one stays", o)
        say(P(64), "one more pen for Dev", turn=gives(extra_pens="Dev"))
        say(P(64), "extra pen nahi chahiye", turn=gives(extra_pens="-"))
        o = order(P(64), A(64))
        check("Ravi" in o["extra_pens"] and "Dev" not in o["extra_pens"] and o["extra_paid"], "the customer drops the new pen: the paid one stays paid", o)
        say(P(64), f"Order form\nOrder ID: {A(64)}\nWallet - Name: Asha, Charm: 5, Extra charm: 7")
        o = order(P(64), A(64))
        check(o["extra_charms"] and not o["extra_paid"] and o["extra_pens"] == "Ravi (paid for extra)", "an extra charm later: only the charm is to pay", o)
        with shop.live_form():
            shop.save(P(65), A(65), product_name="Asha", charm="5 (Infinite love)")
            for words in ("please add my name Anu", "Name: Anu, Address: 12 Rose Street", "add charm no 5"):
                out = say(P(65), words, turn=gives(product_name="Anu"))
                check("Rs 20" not in out and "₹20" not in out, f"{words!r}: no Rs 20", out)
            out = say(P(65), "add one more charm, no 7")
            check("Rs 20" in out or "₹20" in out, "one more charm is Rs 20", out)
        shop.save(P(4), A(4), product_name="Asha", charm="5 (Infinite love)")
        with shop.instead(send_charm_chart=no):
            out = say(P(4), "I am not sure charm 5 is not wrong?")
        check("number 5 is Infinite love" in out, "a doubt about the charm: what the number is", out)
        out = say(P(4), "change charm to crown", turn=gives(charm="crown"))
        check("2, 3 or 4" in out and order(P(4), A(4))["charm"].startswith("5 "), "'crown' on a saved order: which number?", out)
        with shop.out_of_stock("2, 3"):
            out = say(P(4), "change charm to crown", turn=gives(charm="crown"))
            check(order(P(4), A(4))["charm"].startswith("4 "), "the only crown in stock is taken", (out, order(P(4), A(4))))
        out = say(P(4), "change charm to 9", turn=gives(charm="9"))
        check("9" in out and order(P(4), A(4))["charm"].startswith("4 "), "an out-of-stock charm is not saved: another is asked", out)
        out = say(P(4), "change charm to 88", turn=gives(charm="88"))
        check("1 to 55" in out, "nor one that is not on the chart", out)
        shop.save(P(5), A(5), product_name="Asha | Ravi", charm="5 (Infinite love) | 7 (Star)")
        before = order(P(5), A(5))["charm"]
        out = say(P(5), "make both charms 9", turn=gives(charm="9 | 9"))
        check(order(P(5), A(5))["charm"] == before and "9" in out, "both charms out of stock: nothing changes, others are asked", (out, order(P(5), A(5))))
        shop.save(P(6), A(6), product_name="Ram", charm="5 (Infinite love)", colour="Blue")
        out = say(P(6), "Lavender purse: 7, Aradhana", turn=gives(product_name="Aradhana", charm="7", colour="Lavender"))
        o = order(P(6), A(6))
        check(o["product_name"] == "Ram | Aradhana" and o["quantity"] == "2" and o["colour"] == "Blue | Lavender", "another colour and name: the second piece, not a change", (out, o))
        shop.save(P(7), A(7), product_name="Asha", charm="5 (Infinite love)")
        out = say(P(7), "Passport cover is also there", turn=gives(notes="Item: Passport cover"))
        check("Also: Passport cover" in order(P(7), A(7))["notes"], "another item of the set on a one-row order: noted", (out, order(P(7), A(7))))
        for item in ("Wallet", "Metal Keychain"):
            shop.save(P(8), A(8), product_name="Asha", charm="5 (Infinite love)" if item == "Wallet" else "", notes=f"Item: {item}")
        out = say(P(8), "Passport cover is also there", turn=gives(notes="Item: Passport cover"))
        check(len(shop.orders(P(8))) == 3 and "Passport cover" in out, "on a combo it gets its own row", (out, shop.orders(P(8))))
        out = say(P(8), "make it 3 items", turn=gives(quantity="3"))
        check(all(o["quantity"] != "3" for o in shop.orders(P(8))), "'3 items' counts the combo's items, not how many of one", (out, shop.orders(P(8))))
        out = say(P(7), A(7))
        check("already saved" in out, "the same Order ID again", out)
        out = say(P(7), "thank you so much")
        check(out == "", "thanks: no reply", out)
        shop.save(P(9), A(9), product_name="Asha", charm="5 (Infinite love)", quantity="two")
        out = say(P(9), "27 pieces chahiye, mix colours kar dena", turn=gives(colour="mix"))
        check("bulk" in out and not order(P(9), A(9))["colour"], "talk about a bulk order never changes the saved one", (out, order(P(9), A(9))))
        out = say(P(7), "is it real leather?", turn={"action": "answer", "reply": "Yes, it is."})
        check(out == "Yes, it is.", "a question is answered", out)

    with shop.part("Replies to the item list sent at label download"):

        def ask(n, *entries):
            shop.db("execute", "INSERT INTO wa_contacts (number_label, customer_phone, last_message_at) VALUES ($1,$2,now()) ON CONFLICT DO NOTHING", LABEL, P(n))
            shop.db("execute", "UPDATE wa_contacts SET details_ask=$2, details_ask_at=now() WHERE customer_phone=$1", P(n),
                    {"order_id": A(n), "entries": [{"name": "", "charm": "", "need": [], **e} for e in entries]})

        o = shop.save(P(20), A(20), product_name="Asha", charm="5 (Infinite love)")
        ask(20, {"item": "wallet", "label": "MK Wallet", "mode": "row", "row": o["id"], "name": "Asha", "charm": "5"})
        check(say(P(20), "ok") == "", "nothing missing: the list is over")
        o = shop.save(P(21), A(21))
        both = {"item": "wallet", "label": "MK Wallet", "mode": "row", "row": o["id"], "need": ["name", "charm"]}, \
            {"item": "metal keychain", "label": "Metal Keychain", "mode": "new", "row": o["id"], "need": ["name"]}
        ask(21, *both)
        first = say(P(21), "ok")
        check("MK Wallet" in first and "Metal Keychain" in first, "'ok' is no answer: the list again", first)
        out = say(P(21), "is it real leather?", turn={"action": "answer", "reply": "Yes, it is."})
        check(out == "Yes, it is.", "a question is answered as usual", out)
        out = say(P(21), "MK Wallet - Asha, charm 5")
        check(order(P(21), A(21))["product_name"] == "Asha" and "Item: " in order(P(21), A(21))["notes"] and "Metal Keychain" in out, "one item filled, the other asked again",
              (out, shop.orders(P(21))))
        out = say(P(21), "Metal Keychain - Ravi\nThank you")
        check(sorted(x["product_name"] for x in shop.orders(P(21))) == ["Asha", "Ravi"] and "are saved" in out and contact(21)["details_ask"] is None, "the last one: its own row, and all is confirmed",
              (out, shop.orders(P(21))))
        o = shop.save(P(22), A(22), product_name="Wallet: Asha", charm="5 (Infinite love)")
        ask(22, {"item": "pen", "label": "ST Pen", "mode": "append", "row": o["id"], "need": ["name", "charm"]})
        out = say(P(22), "ST Pen - Ravi, charm 7")
        o = order(P(22), A(22))
        check(o["product_name"].startswith("Wallet: Asha | ") and "Ravi" in o["product_name"] and o["charm"].startswith("Wallet: 5"), "an item kept on the set's one row", (out, o))
        o = shop.save(P(23), A(23), product_name="Asha", charm="5 (Infinite love)", quantity="2")
        ask(23, {"item": "wallet", "label": "MK Wallet", "mode": "add", "row": o["id"], "need": ["name", "charm"]})
        out = say(P(23), "Ravi\ncharm 7")
        check(order(P(23), A(23))["product_name"] == "Asha | Ravi", "the second piece's name goes after the first", (out, order(P(23), A(23))))
        o = shop.save(P(24), A(24))
        ask(24, {"item": "metal keychain", "label": "Metal Keychain", "mode": "row", "row": o["id"], "need": ["name"]})
        out = say(P(24), "[photo]")
        check(order(P(24), A(24))["product_name"].startswith("Photo / logo"), "a photo for the one item still waiting for its design", (out, order(P(24), A(24))))
        check(s.add_piece("Asha", "5", "", "", "7") == ("Asha", "5"), "a charm for a piece without a name has nowhere to go")

    with shop.part("Menu, form and gift buttons"):
        say(P(30), "Hi")
        new = {"id": "new", "title": "Place my order", "reply": "Please enter your Order ID"}
        with shop.instead(form_tap=lambda text: (new, text.partition("\n")[2]) if text.startswith("Place my order") else (None, text)), shop.live_form():
            out = say(P(30), "Place my order\nname Asha and charm keychain", turn=gives(product_name="Asha", charm="keychain"))
            check("[flow Fill details]" in out and draft(P(30))["product_name"] == "Asha" and not draft(P(30)).get("charm"), "a tap with the name in another message: the form has it",
                  (out, draft(P(30))))
            out = say(P(31), "Place my order\nis it real leather?", turn={"action": "answer", "reply": "Yes, it is."})
            check("Yes, it is." in out and "[flow Fill details]" in out, "a tap and a question: the answer, then the form", out)
        out = say(P(32), s.GIFT_NO)
        check("no gift wrap" in out, "no gift wrap", out)
        out = say(P(33), s.GIFT_YES)
        check("Rs 40" in out or "₹40" in out, "gift wrap without a QR code saved: the team shares the payment details", out)
        out = say(P(34), "name change karna hai")
        q = {"topic": "change", "option": "", "details": "x"}
        shop.sent.clear()
        with shop.live_form():
            shop.run(s.answer_query_form, shop.cfg, P(34), q, "change my name please", "")
            check("[flow Fill details]" in shop.said(), "a change with no order here: the form asks the Order ID", shop.said())
        for topic, option, words in (("delivery", "where", "Meesho"), ("photo", "", "try to share the photo"), ("other", "", "team")):
            shop.sent.clear()
            shop.run(s.answer_query_form, shop.cfg, P(34), {"topic": topic, "option": option}, "a question", "")
            check(words in shop.said(), f"Query form, {topic}", shop.said())

    with shop.part("Questions for the team"):
        shop.save(P(40), A(40), product_name="Asha", charm="5 (Infinite love)")
        say(P(40), "what about the font", reason="clarify", question="Which font do you mean?")
        check(contact(40)["inquiry_clarified"], "asked back once")
        say(P(40), "never mind", reason="none")
        check(not contact(40)["inquiry_clarified"], "nothing for the team after all: it may ask back again")
        say(P(40), "special font please", reason="custom_order")
        out = say(P(40), "and the font?", reason="clarify", question="Which font?")
        check("with our team" in out and "Which font" not in out, "already with the team: they are told so, no question back", out)
        shop.reason, shop.question = "clarify", "Which font?"
        shop.sent.clear()
        check(shop.run(s.route_staff_inquiry, shop.cfg, P(40), "and the font?", [], None, "") and "Which font" not in shop.said(), "the same when it comes with a menu tap", shop.said())
        with shop.instead(read_order_details=fails):
            out = say(P(41), f"{A(41)} special box", reason="custom_order")
        check("shared this with our team" in out, "the reading fails before a handover: the team still gets the chat", out)

    with shop.part("Kinds of WhatsApp messages"):
        kinds = [({"type": "button", "button": {"text": "Yes"}}, ("text", "Yes")),
                 ({"type": "interactive", "interactive": {"type": "button_reply", "button_reply": {"title": "Place my order"}}}, ("text", "Place my order")),
                 ({"type": "location", "location": {"name": "Shop", "address": "1 Test Road", "latitude": 12.5, "longitude": 77.5}}, ("location", "Shop 1 Test Road 12.5 77.5")),
                 ({"type": "reaction", "reaction": {"emoji": "👍"}}, ("reaction", "👍")),
                 ({"type": "contacts", "contacts": [{"name": {"formatted_name": "Asha"}}, {}]}, ("contacts", "Asha")),
                 ({"type": "order"}, ("order", ""))]
        for msg, want in kinds:
            check(s.message_content(msg) == want, f"{msg['type']}", s.message_content(msg))
        check(abs((s._msg_time({"timestamp": "x"}) - s.now_utc()).total_seconds()) < 5, "a message without a time counts as now")

        def arrives(*messages, statuses=()):
            shop.sent.clear()
            shop.run(s.process_value, shop.cfg, {"messages": list(messages), "statuses": list(statuses), "contacts": []})

        arrives({"type": "text", "text": {"body": "no id"}, "from": P(50)}, {"id": "wamid.a1", "type": "text", "text": {"body": "no sender"}}, statuses=[{"status": "odd", "id": "x"}, {"status": "read"}])
        check(not shop.db("fetchval", "SELECT count(*) FROM wa_messages WHERE body IN ('no id', 'no sender')"), "a message without an id or a sender is skipped")
        arrives({"id": "wamid.a2", "type": "reaction", "reaction": {"emoji": "👍"}, "from": P(50), "timestamp": "1790000000"})
        check(shop.db("fetchval", "SELECT kind FROM wa_messages WHERE customer_phone=$1", P(50)) == "reaction" and not shop.sent, "a reaction is kept, no reply", shop.said())
        for bad in (b"not json", b"[]"):
            signed = {"X-Hub-Signature-256": "sha256=" + hmac.new(SECRET.encode(), bad, hashlib.sha256).hexdigest()}
            r = c.post("/api/wa/webhook", content=bad, headers=signed)
            check(r.status_code == 400, f"a wrong notification ({bad.decode()}) is refused", (r.status_code, r.text))
        check(c.get("/api/wa/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1"}).status_code == 403, "a wrong verify word")

    with shop.part("What WhatsApp refuses"):
        shop.refuse = (400, {"error": {"message": "Re-engagement message", "code": 131047}})
        say(P(51), f"{A(51)} name Asha", turn=gives(order_id=A(51), product_name="Asha"))
        shop.refuse = None
        row = shop.db("fetchrow", "SELECT status, error FROM wa_messages WHERE customer_phone=$1 AND direction='out' ORDER BY created_at DESC LIMIT 1", P(51))
        check(row["status"] == "failed" and "24-hour" in row["error"] and contact(51)["window_inbound_at"] is None, "the 24-hour window is closed on WhatsApp's side: noted, and believed", dict(row))

    with shop.part("The worker that answers after a short wait"):
        s.ai_ready = lambda: True

        def due(n, **fakes):
            shop.sent.clear()
            shop.run(s.record_message, LABEL, P(n), "in", "text", "Hi", f"due{n}", "received", "customer")
            shop.db("execute", "UPDATE wa_contacts SET bot_due_at=now() - interval '1 second', bot_since=now() - interval '1 minute' WHERE customer_phone=$1", P(n))
            with shop.instead(**fakes):
                shop.run(s.run_due_bot_replies)
            return contact(n)["bot_due_at"], shop.said()

        async def nothing(*_, **__):
            return ""

        check(due(60)[0] is None and shop.sent, "a waiting reply is sent", shop.said())
        check(due(61, bot_input=fails) == (None, ""), "the messages can't be gathered: no reply")
        check(due(62, bot_input=nothing) == (None, ""), "nothing new to answer: no reply")
        due(63, handle_bot_message=fails)
        check(contact(63)["read_due_at"] is not None, "the reply fails: the chat is read, so nothing is lost")
        shop.cfg["bot_mode"] = "read"
        check(due(64) == (None, ""), "a number set to read only never replies")
        shop.cfg["bot_mode"] = "ask"
