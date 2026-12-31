"""Whole chats: names that come in several messages, a correction of one of many names, a combo's own rows, details read
later and details sent while staff are in the chat. No saved name is lost. Made-up chats, faked WhatsApp and AI.

    cd backend
    .venv/Scripts/python.exe tests/test_keep_names_chat.py
"""
from made_up_shop import LABEL, Shop

shop = Shop("keep_names_chat")
s, say, check, order = shop.server, shop.say, shop.check, shop.order
TEN = "Asha | Ravi | Meena | Kabir | Zoya | Tarun | Neha | Veer | Tina | Omkar"
SIX = "Asha | Ravi | Meena | Kabir | Zoya | Tarun"


def P(n):
    return f"9190000008{n:02}"


def A(n):
    return f"3600000000000008{n:02}"


def gives(**details):
    return {"action": "collect", **details}


def staff_write(phone, text="We are checking, one minute"):
    shop.run(s.record_message, LABEL, phone, "out", "text", text, None, "sent", "staff")


def bare(charms):
    return " | ".join(c.split(" (")[0] for c in (charms or "").split(" | "))


with shop as c:
    with shop.part("A saved order with many names"):
        shop.save(P(1), A(1), product_name=SIX, charm="1 | 2 | 3 | 4 | 5 | 6", quantity="10")
        out = say(P(1), "Neha Veer Tina Omkar", turn=gives(product_name="Neha | Veer | Tina | Omkar"))
        o = order(P(1), A(1))
        check(o["product_name"] == TEN and bare(o["charm"]).startswith("1 | 2 | 3 | 4 | 5 | 6"), "four names sent later join the six", (out, o))
        check("Omkar" in out and "Asha" in out, "and the customer sees all ten", out)
        out = say(P(1), "Ravi ko Rohan kar do", turn=gives(product_name="Rohan"))
        check(order(P(1), A(1))["product_name"] == TEN.replace("Ravi", "Rohan"), "one name changes, nine stay", (out, order(P(1), A(1))))
        out = say(P(1), "3 number charm 12", turn=gives(charm="3: 12"))
        check(bare(order(P(1), A(1))["charm"]).startswith("1 | 2 | 12 | 4"), "one charm changes by its number", (out, order(P(1), A(1))["charm"]))
        before = order(P(1), A(1))["product_name"]
        out = say(P(1), "ek naam change karna hai, Farhan", turn=gives(product_name="Farhan"))
        check(order(P(1), A(1))["product_name"] == before and "Farhan" in out and "1. Asha" in out, "which one isn't said: asked with the numbered list", (out, order(P(1), A(1))))
        charms = order(P(1), A(1))["charm"]
        out = say(P(1), "Farhan, charm 20", turn=gives(product_name="Farhan", charm="20"))
        o = order(P(1), A(1))
        check(o["product_name"] == before and o["charm"] == charms and "Farhan, charm 20" in out, "a name and a charm that aren't clear: neither is written, one question", (out, o))
        out = say(P(1), "10 - Farhan", turn=gives(product_name="10: Farhan"))
        check(order(P(1), A(1))["product_name"] == before.replace("Omkar", "Farhan"), "their number is the answer", (out, order(P(1), A(1))))
        shop.save(P(2), A(2), product_name="Front: Sunrise, Back: Asha | Front: Sunrise, Back: Ravi", quantity="2")
        out = say(P(2), "Ravi nahi Rohan", turn=gives(product_name="2: Back: Rohan"))
        check(order(P(2), A(2))["product_name"] == "Front: Sunrise, Back: Asha | Front: Sunrise, Back: Rohan", "a new back name keeps its front", (out, order(P(2), A(2))))

    with shop.part("A combo saved one row per item"):
        for item, name in (("Wallet", "Asha"), ("Pen", "Ravi")):
            shop.save(P(3), A(3), product_name=name, charm="5 (Infinite love)" if item == "Wallet" else "", notes=f"Item: {item}")
        out = say(P(3), "pen par Dev likhna", turn=gives(product_name="Pen: Dev"))
        names = [o["product_name"] for o in shop.orders(P(3))]
        check(names == ["Asha", "Dev"], "only the pen's name changes", (out, names))
        out = say(P(3), "wallet ka naam Meena", turn=gives(product_name="Wallet: Meena"))
        names = [o["product_name"] for o in shop.orders(P(3))]
        check(names == ["Meena", "Dev"] and "Meena" in out, "only the wallet's, though the pen's row is the newest", (out, names))
        out = say(P(3), "charm 7", turn=gives(charm="7"))
        charms = [bare(o["charm"]) for o in shop.orders(P(3))]
        check(charms == ["7", ""], "the charm goes on the wallet, a pen takes none", (out, charms))
        out = say(P(3), "naam Kabir kar do", turn=gives(product_name="Kabir"))
        names = [o["product_name"] for o in shop.orders(P(3))]
        check(names == ["Meena", "Dev"] and "Kabir" in out, "which item isn't said: asked, nothing written over", (out, names))

    with shop.part("While the order is being collected"):
        say(P(4), "", note=f"{s.SCREENSHOT_NOTE}: Order ID {A(4)} | Product: Customized Wallet with Name and Charm")
        say(P(4), "6 wallets: Asha, Ravi, Meena", turn=gives(product_name="Asha | Ravi | Meena", quantity="6"))
        out = say(P(4), "aur Kabir, Zoya, Tarun", turn=gives(product_name="Kabir | Zoya | Tarun"))
        out = say(P(4), "charm 5 for all", turn=gives(charm="5"))
        say(P(4), "no", turn=gives(notes="-"))
        o = order(P(4), A(4))
        check(o and o["product_name"] == SIX, "three names, then three more: all six are saved", (out, o, shop.draft(P(4))))

    with shop.part("Details read from the chat a little later"):
        shop.save(P(5), A(5), product_name=SIX, charm="1 | 2 | 3 | 4 | 5 | 6", quantity="10")
        staff_write(P(5))
        out = say(P(5), "Neha, Veer, Tina, Omkar also")
        check(out == "", "staff are in the chat: the bot says nothing", out)
        shop.read = [{"order_id": A(5), "product_name": TEN, "charm": "1 | 2 | 3 | 4 | 5 | 6 | - | - | - | -"}]
        shop.run(s.read_order_details, LABEL, P(5))
        o = order(P(5), A(5))
        check(o["product_name"] == TEN and bare(o["charm"]).startswith("1 | 2 | 3 | 4 | 5 | 6"), "names given to staff are added to the saved ones", o)
        shop.read = [{"order_id": A(5), "product_name": "Asha | Ravi"}]
        shop.run(s.read_order_details, LABEL, P(5))
        check(order(P(5), A(5))["product_name"] == TEN, "a shorter reading takes nothing away", order(P(5), A(5)))
        shop.shot(P(6), A(6))
        say(P(6), "Asha and Ravi, charm 5 and 7")
        shop.read = [{"order_id": A(6)}, {"order_id": "", "product_name": "Asha | Ravi", "charm": "5 | 7"}]
        shop.run(s.read_order_details, LABEL, P(6))
        check(order(P(6), A(6))["product_name"] == "Asha | Ravi", "details without an Order ID and the one ID without details belong together", order(P(6), A(6)))

    with shop.part("A form with typed words, a waiting order, a bulk talk"):
        both = "Order form\nQuantity: 2\nOrder ID: {}\nWallet - Name: Asha, Charm: 12\nSet 2: Wallet - Name: Ravi, Charm: 13"
        shop.save(P(10), A(10), product_name="Asha", charm="5 (Infinite love)")
        shop.run(s.record_message, LABEL, P(10), "in", "text", both.format(A(10)) + "\nPhotos: 1", "wamid.keep-form", "received", "customer")
        shop.run(s.record_message, LABEL, P(10), "in", "text", "Gift message: Happy Birthday from Meena", "wamid.keep-gift", "received", "customer")
        shop.turn = gives(notes="Gift message: Happy Birthday from Meena")  # the two messages, read together as the live bot does
        shop.sent.clear()
        shop.run(s.handle_bot_message, shop.cfg, P(10), both.format(A(10)) + "\nGift message: Happy Birthday from Meena")
        out = shop.said()
        o = order(P(10), A(10))
        check(o["product_name"] == "Asha | Ravi" and "Happy Birthday from Meena" in o["notes"], "what is typed next to the form is kept too", (out, o))
        shop.save(P(13), A(13), product_name="Omkar | Dev", charm="5 (Infinite love)", notes="gift wrap")
        out = say(P(13), both.format(A(13)), ai=False)
        o = order(P(13), A(13))
        check(o["product_name"] == "Asha | Ravi" and o["notes"] == "gift wrap", "a form gives every name: no check of a name is left in the notes", (out, o))
        shop.save(P(11), A(11), product_name="Asha | Ravi", charm="", notes="gift wrap", source="pending")
        out = say(P(11), f"Order ID {A(11)} Name Asha, Ravi charm 5", turn=gives(order_id=A(11), product_name="Asha | Ravi", charm="5"))
        o = order(P(11), A(11))
        check("gift wrap" in o["notes"] and o["product_name"] == "Asha | Ravi", "completing a waiting order keeps the note on it", (out, o))

        shop.save(P(12), A(12), product_name="Asha | Ravi", charm="", quantity="2", source="pending")
        out = say(P(12), f"Order ID {A(12)} name Omkar", turn=gives(order_id=A(12), product_name="Omkar"))
        o = order(P(12), A(12))
        check(o["product_name"] == "Asha | Ravi | Omkar", "one more name for a waiting order with two: none is wiped", (out, o))
        out = say(P(12), "Ravi hata do, only Asha", turn=gives(product_name="Asha"))
        o = order(P(12), A(12))
        check(o["product_name"] == "Asha", "a name goes when the customer says so", (out, o))

    with shop.part("While staff are in the chat"):
        form = "Order form\nQuantity: 2\nOrder ID: {}\nWallet - Name: Asha, Charm: 12\nSet 2: Wallet - Name: Ravi, Charm: 13"
        shop.save(P(7), A(7), product_name="Asha", charm="5 (Infinite love)")
        staff_write(P(7))
        out = say(P(7), form.format(A(7)))
        o = order(P(7), A(7))
        check(out == "" and o["product_name"] == "Asha | Ravi" and bare(o["charm"]) == "12 | 13", "a filled form is saved, without a message", (out, o))
        shop.save(P(9), A(9), product_name="Asha", charm="5 (Infinite love)")
        staff_write(P(9))
        out = say(P(9), f"Order form\nOrder ID: {A(9)}\nWallet - Name: Asha Rao, Charm: 12")
        o = order(P(9), A(9))
        check(out == "" and o["product_name"] == "Asha Rao" and bare(o["charm"]) == "12", "also a form for one piece", (out, o))
        o = shop.save(P(8), A(8))
        shop.db("execute", "INSERT INTO wa_contacts (number_label, customer_phone, last_message_at) VALUES ($1,$2,now()) ON CONFLICT DO NOTHING", LABEL, P(8))
        shop.db("execute", "UPDATE wa_contacts SET details_ask=$2, details_ask_at=now() WHERE customer_phone=$1", P(8), {"order_id": A(8), "entries": [
            {"item": "wallet", "label": "MK Wallet", "mode": "row", "row": o["id"], "name": "", "charm": "", "need": ["name", "charm"]}]})
        staff_write(P(8))
        out = say(P(8), "MK Wallet - Asha, charm 5")
        o = order(P(8), A(8))
        check(out == "" and o["product_name"] == "Asha" and bare(o["charm"]) == "5", "an answer about missing details too", (out, o))
