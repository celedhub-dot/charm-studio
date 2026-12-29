"""The bot's rare replies while it takes an order: every path that no other test walks. Made-up chats, faked WhatsApp and AI.

    cd backend
    .venv/Scripts/python.exe tests/test_bot_corners.py
"""
from made_up_shop import LABEL, Shop

shop = Shop("bot_corners")
s, say, check, order, draft = shop.server, shop.say, shop.check, shop.order, shop.draft
NOTE = s.SCREENSHOT_NOTE


def P(n):  # a customer
    return f"9190000008{n:02}"


def A(n):  # their order
    return f"3600000000000008{n:02}"


def B(n):  # and their other order
    return f"3612345000000009{n:02}"


def gives(**details):
    return {"action": "collect", **details}


def takes(n, oid, name="Asha", charm="5", **more):
    return say(P(n), f"{oid} wallet, name {name}, charm {charm}", turn=gives(order_id=oid, product_name=name, charm=charm, **more))


async def no(*_, **__):
    return False


with shop as c:
    with shop.part("Who it never answers, and codes that are not an Order ID"):
        shop.sent.clear()
        shop.run(s._handle_bot_message, shop.cfg, "g-120363000000000001", "hello")
        check(not shop.sent, "a group chat gets no reply")
        with shop.instead(send_order_guide=no):
            out = say(P(1), "S-1234567")
        check("not your Order ID" in out, "an S- code, and the example picture can't go: the words alone", out)
        out = say(P(2), "S-7654321 name Asha", turn=gives(order_id="S-7654321", product_name="Asha"))
        check(draft(P(2)).get("product_name") == "Asha" and "order_id" not in draft(P(2)), "the AI takes an S- code for the Order ID: only the name is kept",
              (out, draft(P(2))))

    with shop.part("A saved order and one more"):
        takes(3, A(3))
        shop.shot(P(3), B(3))
        out = say(P(3), "please change the name to Anu", turn=gives(product_name="Anu"))
        check(A(3) in out and B(3) in out, "a change while a second order is open: which one?", out)
        out = say(P(3), A(3), turn=gives(product_name="Anu"))
        check(order(P(3), A(3))["product_name"] == "Anu" and not order(P(3), B(3))["product_name"], "their Order ID: that order is changed", out)
        takes(4, A(4))
        say(P(4), "restart")
        check(draft(P(4)) is not None, "'restart' starts over")
        out = say(P(4), "please gift wrap it", turn=gives(notes="gift wrap"))
        check(order(P(4), A(4))["notes"] == "gift wrap" and draft(P(4)) is None, "a wish for the saved order: noted there, the empty start is dropped", out)
        shop.shot(P(5), A(5), product_name="Asha", colour="Brown")
        out = say(P(5), "charm 5", turn=gives(charm="5"))
        o = order(P(5), A(5))
        check((o["product_name"], o["charm"][:2], o["colour"]) == ("Asha", "5 ", "Brown") and "saved" in out, "an open order that already has the name: the charm completes it", (o, out))
        say(P(6), f"{A(6)} name Asha", turn=gives(order_id=A(6), product_name="Asha"))
        out = say(P(6), f"{B(6)} name Ravi", turn=gives(order_id=B(6), product_name="Ravi"))
        check((order(P(6), A(6))["product_name"], order(P(6), B(6))["product_name"]) == ("Asha", "Ravi"), "another Order ID before the first is finished: two orders", out)
        shop.shot(P(7), A(7))
        shop.shot(P(7), B(7))
        out = say(P(7), "Kiran", turn=gives(product_name="Kiran"))
        due = shop.db("fetchval", "SELECT read_due_at IS NOT NULL FROM wa_contacts WHERE customer_phone=$1", P(7))
        check(due and draft(P(7))["product_name"] == "Kiran", "two open orders and only a name: the whole chat is read to find which", (out, draft(P(7))))

    with shop.part("Logo photos, sets and notes"):
        say(P(10), "", note=f"{NOTE}: Order ID {A(10)} | Product: Customized Metal Keychain with Logo")
        out = say(P(10), "[photo]")
        check(out == "" and draft(P(10))["charm"].startswith("logo"), "a keychain's logo photo before the name: kept, no reply yet", (out, draft(P(10))))
        out = say(P(10), "Asha", turn=gives(product_name="Asha"))
        check(order(P(10), A(10))["charm"].startswith("logo"), "then the name completes it", out)
        say(P(11), "name Asha", note=f"{NOTE}: Order ID {A(11)} | Product: Customized Metal Keychain with Logo", turn=gives(product_name="Asha"))
        out = say(P(11), "[photo]")
        check(order(P(11), A(11)) is not None, "a photo after the name", (out, order(P(11), A(11))))
        for n, more in ((12, {}), (13, {"product_name": "Asha", "charm": "5 (Infinite love)"})):
            shop.db("execute", s.UPSERT_CONV_SQL, LABEL, P(n), 0, {"order_id": A(n), "_set_choices": "wallet,pen|wallet", "_set_title": "Customized Wallet", **more})
        out = say(P(12), "2")
        check("name" in out.lower() and "_set_choices" not in draft(P(12)), "an older draft with two possible sets: '2' picks one, then the name is asked", (out, draft(P(12))))
        out = say(P(13), "2")
        check(order(P(13), A(13))["product_name"] == "Asha", "the same with name and charm given before: saved at once", out)
        with shop.instead(FEWER_FOLLOWUPS=False):
            for n, words in ((14, "gift wrap please"), (15, "please pack it very nicely for my sister")):
                takes(n, A(n))
                out = say(P(n), words, ai=False)
                check(order(P(n), A(n))["notes"] == words, f"asked for notes: '{words}' is the note", (out, order(P(n), A(n))))

    with shop.part("Without the AI"):
        say(P(16), "start", ai=False)
        out = say(P(16), "AB1234CD5678EF9012\nAsha\n5\nnone\nbye", ai=False)
        check([(o["order_id"], o["product_name"], o["charm"][:2]) for o in shop.orders(P(16))] == [("AB1234CD5678EF9012", "Asha", "5 ")],
              "several lines answer the questions in turn, an unknown kind of ID is kept as typed", (out, shop.orders(P(16)), draft(P(16))))
        say(P(17), "start", ai=False)
        out = say(P(17), "AB9000012345", ai=False)
        check("Order ID" in out and not shop.orders(P(17)), "a phone number is never the Order ID", (out, shop.orders(P(17))))
        for n, turn in ((18, [gives(product_name="Asha", charm="5", order_date="25/12/2026")]), (19, "hello"), (20, RuntimeError("AI down"))):
            out = say(P(n), f"{A(n)} name Asha charm 5", turn=turn)
            check(order(P(n), A(n)) is not None, f"the AI answers with {type(turn).__name__}: the order is kept", (out, shop.orders(P(n))))

    with shop.part("Charms"):
        out = takes(21, A(21), charm="crown")
        check("2" in out and "3" in out and "4" in out and "crown" not in order(P(21), A(21))["charm"], "'crown' fits several: which number?", out)
        out = say(P(21), "3", turn=gives(charm="3"))
        check(order(P(21), A(21))["charm"].startswith("3 "), "'3' picks it", out)
        with shop.out_of_stock("2, 3"):
            out = takes(22, A(22), charm="crown")
            check(order(P(22), A(22))["charm"].startswith("4 "), "only one crown in stock: that one", (out, order(P(22), A(22))))
        for n, charm in ((23, "2721"), (24, "1, 99"), (25, "1, crown")):
            out = takes(n, A(n), charm=charm)
            check(not order(P(n), A(n))["charm"], f"charm '{charm}' is asked again", (out, order(P(n), A(n)), draft(P(n))))
        names = "Asha | Ravi | Dev"
        out = takes(26, A(26), name=names, charm="5 | 9 | 7")
        check("9" in out and draft(P(26)).get("_charm_keep"), "one of three charms is out of stock: the others are kept", (out, draft(P(26))))
        out = say(P(26), "8", turn=gives(charm="8"))
        check([x.split(" ")[0] for x in order(P(26), A(26))["charm"].split(" | ")] == ["5", "8", "7"], "another number fills that place", (out, order(P(26), A(26))))
        for n, name, charm, keeps in ((27, "Anu", "9", ""), (28, "Anu | Ravi", "5 | 9", "5 ")):
            takes(n, A(n), name="Asha" if n == 27 else "Asha | Ravi", charm="7" if n == 27 else "7 | 7")
            takes(n, B(n), name="Zoya", charm="6")
            out = takes(n, A(n), name=name, charm=charm)
            check(order(P(n), A(n))["product_name"] == name and "9" in out, "an older order gets a new name and an out-of-stock charm: the name is saved, another charm is asked",
                  (out, order(P(n), A(n))))

    with shop.part("Extras"):
        out = say(P(30), f"{A(30)} wallet, name Asha, charm 5 and 1 extra pen for Ravi", turn=gives(order_id=A(30), product_name="Asha", charm="5", extra_pens="Ravi"))
        check(order(P(30), A(30))["extra_pens"] == "Ravi" and "₹40" in out, "an extra pen with the order: price told, kept until it is paid", (out, order(P(30), A(30))))
        say(P(31), "", note=f"{NOTE}: Order ID {A(31)} | Product: Customized Passport Cover with Name and Charm | Quantity: 2")
        out = say(P(31), "Asha 1, 2, 3 and Ravi 4, 5", turn=gives(product_name="Asha | Ravi", charm="1, 2, 3 | 4, 5"))
        o = order(P(31), A(31))
        check("Asha: 3" in o["extra_charms"] and "₹20" in out, "a third charm on one of two covers waits for Rs 20", (out, o))

    with shop.part("Several screenshots at once"):
        ids = [A(32), B(32), "362222200000000932"]
        out = say(P(32), "Asha, Ravi, Dev", note="\n".join(f"{NOTE}: Order ID {i} | Product: Doctor Keychain" for i in ids), turn=gives(product_name=names))
        check([o["product_name"] for o in shop.orders(P(32))] == ["Asha", "Ravi", "Dev"], "three orders and three names: one each", (out, shop.orders(P(32))))
        out = say(P(33), "Asha", note="\n".join(f"{NOTE}: Order ID {i} | Product: Doctor Keychain" for i in (A(33), B(33))), turn=gives(product_name="Asha"))
        check(all("Names given for 2 orders" in o["notes"] for o in shop.orders(P(33))), "two orders and one name: noted on both for staff", (out, shop.orders(P(33))))

    with shop.part("The order form"):
        form = "Order form\nQuantity: 2\nOrder ID: {}\nWallet - Name: Asha, Charm: 12\nSet 2: Wallet - Name: Ravi, Charm: {}"
        out = say(P(40), form.format(A(40), 99), turn=gives(order_id=A(40), product_name="Asha", charm="12"))
        o = order(P(40), A(40))
        check(o["quantity"] == "2" and "Ravi" in o["product_name"] and "Check charm" in o["notes"] and "1 to 55" in out, "two sets, one charm not on the chart", (out, o))
        takes(41, A(41))
        takes(41, B(41), name="Zoya", charm="6")
        say(P(41), "restart")
        out = say(P(41), form.format(A(41), 13) + "\n1 extra pen for Dev", turn=gives(order_id=A(41), product_name="Asha", charm="12", extra_pens="Dev"))
        o = order(P(41), A(41))
        check(o["quantity"] == "2" and o["extra_pens"] == "Dev" and draft(P(41)) is None and "Set 2" in out, "a form for an older order: both sets and the extra pen go there", (out, o))
        with shop.live_form():
            out = takes(42, A(42))
            check("[flow Fill details]" in out and order(P(42), A(42)), "typed details are saved, then the form comes to check them", out)
            out = say(P(42), f"Order form\nOrder ID: {A(42)}\nWallet - Name: Asha, Charm: 7", turn=gives(product_name="Asha", charm="7"))
            check("[flow Edit details]" in out and order(P(42), A(42))["charm"].startswith("7 "), "a change in the form is confirmed with Edit details", out)

    with shop.part("The same question again and again"):
        replies = [say(P(43), f"{A(43)} wallet", turn=gives(order_id=A(43)))] + [say(P(43), w) for w in ("ji haan", "acha ji", "haan ji", "bolo")]
        check(replies[0] and not replies[-1], "after asking twice it leaves the chat to the team", replies)
