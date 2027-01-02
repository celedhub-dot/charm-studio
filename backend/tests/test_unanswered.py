"""What the bot can't read or leaves without an answer is marked for the team (owner, 31 Dec 2026): a voice note, a photo that isn't
an order screenshot, a link. The customer gets no message for it. Made-up chats, faked WhatsApp and AI.

    cd backend
    .venv/Scripts/python.exe tests/test_unanswered.py
"""
import time
from datetime import datetime, timezone

from made_up_shop import LABEL, Shop

shop = Shop("unanswered")
s, check = shop.server, shop.check
START = int(time.time()) - 5000
PICTURES = {}  # what the reader finds in a photo: media id -> its answer
SHARED = "Hey, check out this product on Meesho! Get upto 25% OFF https://www.meesho.com/s/p/abc123"


def P(n):  # a customer
    return f"9190000009{n:02}"


def A(n):  # their order
    return f"3600000000000009{n:02}"


async def read(cfg, media_id):
    return PICTURES.get(media_id, {"order_page": False})


async def fails(*_, **__):
    raise RuntimeError("no answer")


def message(phone, kind, words=""):
    """One WhatsApp message as Meta sends it."""
    shop.n += 1
    body = {"body": words} if kind == "text" else {"id": f"media-{shop.n}", "mime_type": "x/y", **({"caption": words} if words else {}),
                                                   **({"filename": "names.pdf"} if kind == "document" else {})}
    return {"id": f"wamid.U{shop.n}", "from": phone, "type": kind, "timestamp": str(START + 20 * shop.n), kind: body}


def sends(phone, *messages, turn=None, reason="none", cfg=None):
    """The customer sends these, one after the other, and the bot looks at each; returns all it said back."""
    shop.turn, shop.reason = turn or {"action": "silent"}, reason
    shop.sent.clear()
    for kind, words in messages:
        shop.run(s.process_message, cfg or shop.cfg, {}, message(phone, kind, words))
    return shop.said()


def team(phone):
    """The chat in Team Inquiry Chat, as the team sees it: (which list, topic, note, Order ID)."""
    for status in ("open", "in_progress", "resolved"):
        for r in shop.run(s.staff_inquiries, status):
            if r["customer_phone"] == phone:
                return r["inquiry_status"], r["inquiry_topic"], r["inquiry_message"], r["inquiry_order_id"]
    return None


def due(phone):
    """The customer has paused: the bot looks at all they sent; returns all it said back."""
    shop.db("execute", "UPDATE wa_contacts SET bot_due_at = now() WHERE customer_phone=$1", phone)
    shop.sent.clear()
    shop.run(s.run_due_bot_replies)
    return shop.said()


def saved(n):
    """A customer whose order is saved and who was answered a while ago."""
    shop.save(P(n), A(n), product_name="Asha", charm="5")
    for way, words in (("in", "hello"), ("out", "Your order details are saved.")):
        shop.run(s.record_message, LABEL, P(n), way, "text", words, f"old-{way}-{n}", "sent", "customer" if way == "in" else "bot",
                 "", "", datetime.fromtimestamp(START - 100, timezone.utc))


# (the made-up messages are dated an hour back, which doesn't count as late here: that is tests/test_late.py)
with shop, shop.instead(read_screenshot=read, READ_POLL_S=9999, LATE_S=10 ** 9):
    time.sleep(2.5)  # the app's own worker sleeps from here on: the test says when the customer has paused
    with shop.part("Marked, and nothing sent"):
        saved(1)
        out = sends(P(1), ("image", "This colour"))
        check(not out and team(P(1)) == ("open", "other", "Photo in the chat: This colour", ""), "a photo with words after the order", (out, team(P(1))))
        out = sends(P(1), ("image", ""), ("image", ""))
        check(not out and team(P(1))[2] == "Photo in the chat: This colour\nPhoto in the chat", "more photos: one more line, not one each", team(P(1)))
        saved(2)
        out = sends(P(2), ("image", ""))
        check(not out and team(P(2)) == ("open", "other", "Photo in the chat", ""), "a photo alone", (out, team(P(2))))
        saved(3)
        out = sends(P(3), ("audio", ""))
        check(not out and team(P(3)) == ("open", "other", "Voice note in the chat, please listen", ""), "a voice note", (out, team(P(3))))
        saved(4)
        out = sends(P(4), ("text", SHARED))
        check(not out and team(P(4)) == ("open", "other", "Link in the chat", ""), "a product link: without the address or the app's own words", (out, team(P(4))))
        saved(5)
        sends(P(5), ("text", "same as https://www.flipkart.com/x/p/itm1 please"))
        check(team(P(5))[2] == "Link in the chat: same as please", "a link with the customer's words", team(P(5)))
        saved(6)
        sends(P(6), ("video", ""), ("document", ""))  # (a file always has a name: that isn't words)
        check(team(P(6))[2] == "Video in the chat, please look\nFile in the chat, please open", "a video and a file without words", team(P(6)))
        saved(7)
        sends(P(7), ("document", "names.pdf"))
        check(team(P(7))[2] == "File in the chat, please open", "WhatsApp gives the file's name as its words: still a file without words", team(P(7)))
        saved(8)
        sends(P(8), ("audio", ""))
        shop.save(P(8), A(78), product_name="Ravi", charm="6")
        sends(P(8), ("image", "for the second one"))
        check(team(P(8))[2:] == ("Voice note in the chat, please listen\nPhoto in the chat: for the second one", "")
              and all("QUERY" in "".join(shop.run(s.query_alerts, [o])) for o in shop.orders(P(8))), "an order saved later: both labels say it", team(P(8)))
        shop.run(s.process_message, shop.cfg, {}, {"id": "wamid.C1", "from": P(9), "type": "contacts", "contacts": [{"name": {"formatted_name": "Asha"}}]})
        check(team(P(9)) is None, "a shared contact: as before")

    with shop.part("The bot waits for the customer to pause, then looks at all their messages"):
        with shop.instead(BOT_WAIT_S=60.0):
            saved(9)
            sends(P(9), ("image", ""), ("text", "is jaisa chahiye"))
            check(team(P(9)) is None, "nothing is marked while the bot waits", team(P(9)))
            out = due(P(9))
            check(not out and team(P(9)) == ("open", "other", "Photo in the chat: is jaisa chahiye", ""), "a photo and then its words: one note", (out, team(P(9))))
            saved(10)
            sends(P(10), ("image", "This colour"))
            with shop.instead(handle_bot_message=fails):
                due(P(10))
            check(team(P(10)) and team(P(10))[2] == "Photo in the chat: This colour", "the bot's answer failed: the team still sees the photo", team(P(10)))

    with shop.part("Not marked"):
        for n, what, messages in (
                (20, "ok", [("text", "ok")]), (21, "thank you", [("text", "Thank you 🙏")]), (22, "a silent closing text", [("text", "Done bhai")])):
            saved(n)
            sends(P(n), *messages)
            check(team(P(n)) is None, what, team(P(n)))
        saved(23)
        out = sends(P(23), ("image", "Is it like this?"), turn={"action": "answer", "reply": "Yes, it is."})
        check("Yes, it is." in out and team(P(23)) is None, "a photo the bot answered", (out, team(P(23))))
        saved(24)
        PICTURES[f"media-{shop.n + 1}"] = {"order_page": True, "order_id": A(24)}
        sends(P(24), ("image", ""))
        check(team(P(24)) is None, "an order screenshot", team(P(24)))
        saved(25)
        shop.run(s.record_message, LABEL, P(25), "out", "text", "Which colour do you want?", "staff-25", "sent", "staff")
        sends(P(25), ("image", "This colour"), ("audio", ""))
        check(team(P(25)) is None, "a chat staff are writing in", team(P(25)))
        saved(26)
        shop.db("execute", "UPDATE wa_contacts SET bot_paused_at = now() WHERE customer_phone=$1", P(26))
        sends(P(26), ("image", ""), ("audio", ""))
        check(team(P(26)) is None, "a chat where the bot is paused", team(P(26)))
        saved(27)
        shop.db("execute", "INSERT INTO saved_contacts (phone, name) VALUES ($1, 'Friend')", P(27))
        sends(P(27), ("image", ""), ("audio", ""))
        check(team(P(27)) is None, "a saved contact", team(P(27)))
        saved(28)
        sends(P(28), ("audio", ""), ("image", ""), cfg={**shop.cfg, "bot_mode": "read"})
        check(team(P(28)) is None, "a number where the bot only reads", team(P(28)))
        PICTURES[f"media-{shop.n + 1}"] = {"order_page": True, "order_id": A(29), "product": "Customized Metal Keychain with Logo"}
        sends(P(29), ("image", ""))
        out = sends(P(29), ("image", ""))
        check(shop.draft(P(29))["charm"].startswith("logo") and team(P(29)) is None, "a keychain's logo: the bot keeps it", (out, team(P(29))))
        shop.db("execute", "UPDATE wa_conversations SET updated_at = now() - interval '30 seconds' WHERE customer_phone=$1", P(29))
        out = sends(P(29), ("image", ""))
        check(not out and team(P(29)) and team(P(29))[2] == "Photo in the chat", "but one more photo after the logo is for the team", (out, team(P(29))))

    with shop.part("Next to a query of the customer"):
        saved(40)
        shop.run(s.flag_query, LABEL, P(40), {"topic": "payment", "option": "extra", "details": "x"}, A(40), "Extra charm: 43")
        with shop.instead(BOT_WAIT_S=60.0):
            sends(P(40), ("text", "paid now"), ("image", ""))
            due(P(40))
        check(team(P(40))[1] == "payment" and "Photo in the chat" not in team(P(40))[2], "a payment screenshot stays one", team(P(40)))
        saved(41)
        shop.run(s.flag_staff_inquiry, LABEL, P(41), "complaint", "It came broken", A(41))
        sends(P(41), ("audio", ""))
        check(team(P(41)) == ("open", "problem", "It came broken\nVoice note in the chat, please listen", A(41)), "their query shows the note too", team(P(41)))
        check(shop.run(s.query_alerts, shop.orders(P(41))) == ["QUERY: Voice note in the chat, please listen", "QUERY: It came broken"], "and the label both",
              shop.run(s.query_alerts, shop.orders(P(41))))
        head = {"Authorization": f"Bearer {shop.owner()}"}
        shop.client.patch(f"/api/inbox/staff-inquiries/{LABEL}/{P(41)}", headers=head, json={"status": "in_progress"})
        shop.run(s.flag_query, LABEL, P(41), {"topic": "photo"}, A(41), "send photo first")
        check(shop.run(s.query_alerts, shop.orders(P(41))) == ["QUERY: Voice note in the chat, please listen", "SEND PHOTO BEFORE DISPATCH"],
              "Mark in progress, and one more query: the note is still on the label", shop.run(s.query_alerts, shop.orders(P(41))))
        saved(42)
        sends(P(42), ("image", "This colour"))
        shop.run(s.flag_query, LABEL, P(42), {"topic": "photo"}, A(42), "send photo first")
        shop.run(s.flag_query, LABEL, P(42), {"topic": "gift", "option": "wrap"}, A(42), "Gift wrap Rs 40")
        check(team(P(42))[1:3] == ("gift", "Gift wrap Rs 40\nPhoto in the chat: This colour")
              and "QUERY: Photo in the chat: This colour" in shop.run(s.query_alerts, shop.orders(P(42))), "one query after the other: the note is never lost", team(P(42)))
        shop.client.post(f"/api/inbox/staff-inquiries/{LABEL}/{P(42)}/payment", headers=head, json={"confirm": True})
        check(team(P(42)) == ("open", "other", "Photo in the chat: This colour", ""), "the payment is settled: the photo still waits for the team", team(P(42)))

    with shop.part("The mark never changes what the bot answers"):
        saved(50)
        sends(P(50), ("audio", ""))
        out = sends(P(50), ("text", "Is it real leather?"), turn={"action": "answer", "reply": "It is PU leather."})
        check("PU leather" in out and team(P(50))[2] == "Voice note in the chat, please listen", "a question is answered as before; the note stays short", (out, team(P(50))))
        out = sends(P(50), ("text", "I want to talk to a person"), reason="human_request")
        check("shared this with our team" in out, "a real query: the customer is told that the team has it", out)
        check(team(P(50))[:3] == ("open", "other", "I want to talk to a person\nVoice note in the chat, please listen"), "both are there for the team", team(P(50)))
        saved(51)
        shop.question = "Is this about your order?"
        out = sends(P(51), ("text", "same like that"), reason="clarify")
        check("Is this about your order?" in out, "something unclear: the bot asks once", out)
        sends(P(51), ("audio", ""))
        out = sends(P(51), ("text", "same as this"), reason="clarify")
        check("Is this about your order?" not in out, "a voice note in between: it doesn't ask a second time", out)

    with shop.part("On the label and in Team Inquiry Chat"):
        rows = shop.orders(P(1))
        check(shop.run(s.query_alerts, rows) == ["QUERY: Photo in the chat: This colour Photo in the chat"], "the label tells the packer", shop.run(s.query_alerts, rows))
        got = {r["customer_phone"]: r for r in shop.client.get("/api/inbox/staff-inquiries?topic=other", headers=head).json()}
        check(got[P(1)]["inquiry_message"].startswith("Photo in the chat") and P(20) not in got, "under Something else", sorted(got))
        shop.client.post("/api/inbox/staff-inquiries/clear", headers=head, json={"chats": [{"number_label": LABEL, "customer_phone": P(1)}]})
        check(shop.run(s.query_alerts, rows) == [] and team(P(1))[0] == "resolved", "Clear takes it off the label")
        sends(P(1), ("audio", ""))
        check(team(P(1))[:3] == ("open", "other", "Voice note in the chat, please listen"), "and the next one opens it again", team(P(1)))
        for n, status in ((2, "in_progress"), (3, "resolved")):
            before = team(P(n))
            done = shop.client.patch(f"/api/inbox/staff-inquiries/{LABEL}/{P(n)}", headers=head, json={"status": status})
            check(done.status_code == 200 and team(P(n)) == (status, *before[1:]), f"the buttons work for it too: {status}", (done.text, team(P(n))))
            check(shop.run(s.query_alerts, shop.orders(P(n))) == (["QUERY: Photo in the chat"] if status == "in_progress" else []), "and its label", shop.run(s.query_alerts, shop.orders(P(n))))
        check(shop.client.patch(f"/api/inbox/staff-inquiries/{LABEL}/{P(4)}", headers=head, json={"status": "dismissed"}).status_code == 200 and team(P(4)) is None, "Dismiss flag")
        shop.db("execute", "UPDATE wa_contacts SET unread = 1 WHERE customer_phone=$1", P(5))
        check(shop.client.get("/api/inbox/unread", headers=head).json()["staff_unread"] >= 1, "and it counts on the Team Inquiry Chat number")
