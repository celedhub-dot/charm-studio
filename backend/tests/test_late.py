"""A message that arrives long after the customer sent it, because our server was off (31 Dec 2026): the bot doesn't answer the same
order again, an old message changes nothing newer, and what is new in it goes to the team. Made-up chats, faked WhatsApp and AI.

    cd backend
    .venv/Scripts/python.exe tests/test_late.py
"""
import time
from datetime import timedelta

from made_up_shop import LABEL, Shop

shop = Shop("late")
s, check = shop.server, shop.check
HOUR = 3600
PICTURES = {}  # what the reader finds in a photo: media id -> its answer


def P(n):  # a customer
    return f"9190000007{n:02}"


def A(n):  # their order
    return f"3600000000000007{n:02}"


async def read(cfg, media_id):
    return PICTURES.get(media_id, {"order_page": False})


def arrives(phone, words="", ago=0, photo=None, turn=None):
    """One message that reaches us now and was sent `ago` seconds ago; returns all the bot said back."""
    shop.n += 1
    mid = f"media-{shop.n}"
    if photo is not None:
        PICTURES[mid] = photo
    body = {"body": words} if photo is None else {"id": mid, "mime_type": "image/jpeg", **({"caption": words} if words else {})}
    kind = "text" if photo is None else "image"
    shop.turn = turn or {"action": "silent"}
    shop.sent.clear()
    shop.run(s.process_message, shop.cfg, {}, {"id": f"wamid.L{shop.n}", "from": phone, "type": kind,
                                               "timestamp": str(int(time.time()) - ago), kind: body})
    return shop.said()


def ours(phone, words, ago=0, media=None):
    """A message we sent `ago` seconds ago."""
    shop.n += 1
    shop.run(s.record_message, LABEL, phone, "out", "image" if media else "text", words, f"out-{shop.n}", "sent", "bot", "", "",
             s.now_utc() - timedelta(seconds=ago), media)


def saved(n, **more):
    """An order saved an hour ago, and the customer was told."""
    arrives(P(n), "hello", 3 * HOUR)
    shop.save(P(n), A(n), **{"product_name": "Asha", "charm": "5 (Infinite love)", "colour": "Red", **more})
    ours(P(n), f"Your order {A(n)} is saved.", HOUR)
    shop.db("execute", "UPDATE wa_contacts SET unanswered='' WHERE customer_phone=$1", P(n))


def note(phone):
    return shop.db("fetchval", "SELECT unanswered FROM wa_contacts WHERE customer_phone=$1", phone) or ""


def order(n):
    o = shop.order(P(n), A(n))
    return o["product_name"], o["charm"], o["colour"]


SAME = ("Asha", "5 (Infinite love)", "Red")

with shop, shop.instead(read_screenshot=read, READ_POLL_S=9999):
    time.sleep(2.5)  # the app's own worker sleeps from here on
    with shop.part("The order is saved: nothing is answered again, nothing is changed"):
        saved(1)
        for words in ("Hi", "ok", "Thank you 🙏", "Name Asha", "Charm 5", "Red colour", A(1)):
            out = arrives(P(1), words, 2 * HOUR)
            check(not out and order(1) == SAME and not note(P(1)), f"{words}: known already", (out, order(1), note(P(1))))
        out = arrives(P(1), "Name Ravi 77, charm 52", 2 * HOUR)
        check(not out and order(1) == SAME, "an older name and charm don't take the place of the saved ones", (out, order(1)))
        check(note(P(1)).startswith("Arrived late (sent ") and note(P(1)).endswith("): Name Ravi 77, charm 52"), "the team sees them", note(P(1)))
        saved(2)
        out = arrives(P(2), "", 2 * HOUR, photo={"order_page": True, "order_id": A(2)})
        check(not out and len(shop.orders(P(2))) == 1 and not note(P(2)), "the screenshot of the saved order", (out, note(P(2))))
        out = arrives(P(2), "", 2 * HOUR, photo={"order_page": False})
        check(not out and note(P(2)).endswith("): photo"), "another photo: for the team", (out, note(P(2))))
        saved(3)
        out = arrives(P(3), f"My second order {A(33)}", 2 * HOUR)
        check(not out and order(3) == SAME and A(33) in note(P(3)), "the Order ID of one more order: for the team", (out, note(P(3))))
        saved(4)
        arrives(P(4), f"Order form\nOrder ID: {A(4)}\nDiary - Name: Asha, Charm: 5", HOUR)
        shop.db("execute", "UPDATE wa_contacts SET unanswered='' WHERE customer_phone=$1", P(4))
        out = arrives(P(4), f"Order form\nOrder ID: {A(4)}\nDiary - Name: Ravi, Charm: 9", 2 * HOUR)
        check(not out and order(4) == SAME and not note(P(4)), "a form they filled again afterwards", (out, order(4), note(P(4))))

    with shop.part("A photo is the payment screenshot only if we had asked for the payment before it was sent"):
        for n, asked, proof in ((10, HOUR, False), (11, 3 * HOUR, True)):
            saved(n)
            shop.run(s.flag_query, LABEL, P(n), {"topic": "payment", "option": "extra", "details": "x"}, A(n), "Extra charm: 43")
            ours(P(n), "Total: ₹20", asked, {"media_id": "qr", "media_mime": "image/jpeg", "media_name": "payment-qr.jpg"})
            out = arrives(P(n), "", 2 * HOUR, photo={"order_page": False})
            got = shop.db("fetchval", "SELECT inquiry_photos FROM wa_contacts WHERE customer_phone=$1", P(n))
            check(bool(got) is proof and ("payment screenshot" in out) is proof, "asked before it" if proof else "asked after it", (got, out))

    with shop.part("No order is saved yet"):
        ours(P(20), "Please share your Order ID.", HOUR)
        check(not arrives(P(20), "Hi", 2 * HOUR), "Hi was answered long ago")
        out = arrives(P(20), A(20), 2 * HOUR - 30)
        check(out, "an Order ID still gets its answer", out)
        again = arrives(P(20), A(20), 2 * HOUR - 60)
        check(out not in again, "and not the same words a second time", (out, again))
        ours(P(22), "Hi! Please share your Order ID.\nWhat name should we print?", HOUR)

        async def bot_says(*texts):
            async with s.no_repeats(LABEL, P(22), s.now_utc() - timedelta(hours=2)):
                for t in texts:
                    await s.send_wa(shop.cfg, P(22), t)
        shop.sent.clear()
        shop.run(bot_says, "What name should we print?", "Which charm would you like?\nWhat name should we print?")
        check(shop.said() == "Which charm would you like?\nWhat name should we print?", "nor a question they had as a part of a longer text", shop.said())
        ours(P(21), "Please share your Order ID.", HOUR)
        answer = {"action": "answer", "reply": "Yes, it is a 2027 diary."}
        out = arrives(P(21), "Is the diary for 2027?", 2 * HOUR, turn=answer)
        check("2027 diary" in out, "a question too", out)
        check("2027 diary" not in arrives(P(21), "Is the diary for 2027 please?", 2 * HOUR, turn=answer), "once")
        out = arrives(P(21), "Is the diary for 2027?", turn=answer)
        check("2027 diary" in out, "a question they write now is answered, also when it is the same", out)

    with shop.part("As before"):
        arrives(P(30), "Is the diary for 2027?", 2 * HOUR, turn={"action": "silent"})
        shop.db("execute", "DELETE FROM wa_messages WHERE customer_phone=$1 AND direction='out'", P(30))
        out = arrives(P(30), "Is the diary for 2027?", 2 * HOUR, turn={"action": "answer", "reply": "Yes."})
        check("Yes." in out, "we had written nothing since: a late message is answered", out)
        saved(31)
        ours(P(31), "Your order is saved, thank you.", 60)
        out = arrives(P(31), "Is it waterproof?", 120, turn={"action": "answer", "reply": "No, it is not."})
        check("No, it is not." in out, "two minutes is not late", out)
        saved(32)
        shop.run(s.send_follow_buttons, shop.cfg, P(32), A(32), "English")
        links = [r["body"] for r in shop.db("fetch", "SELECT body FROM wa_messages WHERE customer_phone=$1 AND direction='out' ORDER BY seq", P(32))][-2:]
        check("instagram.com/" in links[0] and "facebook.com/" in links[1], "Chats shows the links of the follow buttons", links)
