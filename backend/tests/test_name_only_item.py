"""An item of the team's own that takes a name and no charm (Pencil Y1; owner, 31 Dec 2026): its details, the order form, the bot
and the label show only the name. Made-up chats, faked WhatsApp and AI.

    cd backend
    .venv/Scripts/python.exe tests/test_name_only_item.py
"""
from made_up_shop import Shop

shop = Shop("name_only_item")
s, check = shop.server, shop.check
cat, F = s.cat, s.order_form
NOTE = s.SCREENSHOT_NOTE


def P(n):  # a customer
    return f"9190000008{n:02}"


def A(n):  # their order
    return f"3600000000000008{n:02}"


with shop as c:
    head = {"Authorization": f"Bearer {shop.owner()}"}
    with shop.part("Before the item is added"):
        check(cat.items_in("Customized Name Pencils 10 pcs") == [] and cat.needs_for("Customized Name Pencils 10 pcs")["charm"], "an unknown product: name and charm")

    with shop.part("Its details"):
        made = c.post("/api/catalogue/categories", headers=head, json={"title": "Pencil", "names": 1, "charms": 0, "extras": "paid", "colour": False})
        got = {x["title"]: x for x in made.json()["categories"]}
        check(got["Pencil"]["extras"] == "name" and got["Wallet"]["extras"] == "paid", "without a charm there is no extra charm either", got.get("Pencil"))
        made = c.post("/api/catalogue/items", headers=head, json={"name": "Pencil Y1", "name_required": True, "charms": 0, "engraving": "direct", "category": "Pencil", "colours": []})
        check(made.status_code == 200 and made.json()["charms"] == 0, "the item", made.text)
        rule = next(x for x in s.BOT_RULE["categories"] if x["title"] == "Pencil")
        told = next(x for x in s.bot_rule.ai_text(s.BOT_RULE).splitlines() if x.startswith("- Pencil"))
        check("no extra charm" in told and "Extra name and charm" not in told, "what the bot is told", told)

    with shop.part("The order form"):
        view = F.item_view(rule)
        check({k for k, v in view.items() if v is True} == {"show_name", "show_many", "show_note"} and "charm" not in view["note"], "only the name (and more names in the box)", view)
        wallet = F.item_view(next(x for x in s.BOT_RULE["categories"] if x["title"] == "Wallet"))
        check(wallet["show_charm"] and wallet["show_xcharm"], "a wallet: as before", wallet)

    with shop.part("The product's name in an order screenshot"):
        for title in ("Customized Name Pencils 10 pcs in 1 pac...", "Personalized Name Pencils", "10 pencil Personalised Name Pen...", "3 Pencil box"):
            check(cat.items_in(title) == ["pencil y1"] and not cat.needs_for(title)["charm"] and cat.needs_for(title)["name"], title, cat.items_in(title))
        for title, item in (("Metal Pen with Name", "metal pen"), ("Customised Pen...", "pen"), ("Pen and pencil set", "pen"), ("Wallet with pencil print", "wallet")):
            check(cat.items_in(title) == [item], f"{title}: as before", cat.items_in(title))

    with shop.part("The chat"):
        shop.say(P(1), "", note=f"{NOTE}: Order ID {A(1)} | Product: Customized Name Pencils 10 pcs in 1 pac...")
        out = shop.say(P(1), "Name Diksha", turn={"action": "collect", "product_name": "Diksha"})
        rows = shop.orders(P(1))
        check("charm" not in out.lower() and "saved" in out and [r["product_name"] for r in rows] == ["Diksha"] and rows[0]["charm"] in ("", "-"),
              "the name is enough: no charm chart, no charm question", (out, rows))

    # Owner (31 Dec 2026): 10 pencils and 1 name in a box; a different name on some of them is Rs 20, with its number of pencils
    TITLE = "Customized Name Pencils 10 pcs in 1 pac..."
    A3, R4, D3 = "Asha (3 pencils)", "Ravi (4 pencils)", "Dev (3 pencils)"

    def form(n, **boxes):
        import json
        return F.reply_text(json.dumps({"order_id": A(n), "mode": "single", "qty": "1", "a_item": "Pencil", **{f"a_{k}": v for k, v in boxes.items()}}),
                            s.BOT_RULE["categories"])

    def saved(n):
        return shop.db("fetchrow", "SELECT id, product_name, extra_names, extra_paid, quantity FROM orders WHERE customer_phone=$1 AND order_id=$2", P(n), A(n))

    def label(n):
        rows = [dict(r) for r in shop.db("fetch", "SELECT * FROM orders WHERE customer_phone=$1", P(n))]
        return [str(x) for x in s.product_stamp(rows, "Customized Name Pencils 10 pcs", 1, None)[1]]

    def query(n):
        return shop.db("fetchrow", "SELECT inquiry_topic, inquiry_status, inquiry_details FROM wa_contacts WHERE customer_phone=$1", P(n))

    three = dict(name="Asha", many="3", box_two="Ravi", box_two_n="4", box_three="Dev", box_three_n="3")
    read = {"action": "collect", "product_name": f"{A3} | {R4} | {D3}", "order_id": ""}
    with shop.part("The form with three names in one box"):
        shop.say(P(2), "", note=f"{NOTE}: Order ID {A(2)} | Product: {TITLE}")
        out = shop.say(P(2), form(2, **three), turn=read)
        r = saved(2)
        check((r["product_name"], r["extra_names"], r["extra_paid"]) == (f"{A3} | {R4} | {D3}", f"{R4} | {D3}", False), "saved, two names to pay for", dict(r))
        check("Asha - 3 pencils" in out and "Ravi - 4 pencils (extra)" in out, "the customer reads every name with its pencils", out)
        check("Total: \u20b940" in out and query(2)["inquiry_topic"] == "payment", "Rs 40 is asked for", out)
        lines = label(2)
        check("Ravi - 4 pencils (extra)" in lines and any("ONLY AFTER PAYMENT" in x for x in lines), "the label before the payment", lines)

    with shop.part("Payment received"):
        r = c.post(f"/api/orders/{saved(2)['id']}/extra-charms", headers=head, json={"confirm": True}).json()
        check(r["extra_names"] == "" and r["extra_paid"] and "Ravi - 4 pencils (paid for extra)" in label(2), "paid for extra", (r, label(2)))
        out = shop.say(P(2), form(2, **{**three, "box_two": "Kabir"}), turn=read)
        r = saved(2)
        check(r["product_name"] == f"{A3} | Kabir (4 pencils) | {D3}" and r["extra_paid"] and not r["extra_names"] and "Total:" not in out,
              "a paid name changed: nothing more to pay", (dict(r), out))
        out = shop.say(P(2), form(2, **{**three, "box_two": "Kabir", "box_three_n": "2", "many": "4", "box_four": "Neha", "box_four_n": "1"}), turn=read)
        r = saved(2)
        check(r["extra_names"] == "Neha (1 pencil)" and "Total: \u20b920" in out and "Kabir - 4 pencils (paid for extra)" in label(2)
              and "Neha - 1 pencil (extra)" in label(2), "one more name: only Rs 20 for that one", (dict(r), out, label(2)))
        c.post(f"/api/orders/{r['id']}/extra-charms", headers=head, json={"confirm": False})
        r = saved(2)
        check(r["product_name"] == "Asha | Kabir (4 pencils, paid) | Dev (2 pencils, paid)" and r["extra_paid"], "not paid: Asha is on that pencil, the paid names stay", dict(r))
        check("Asha - 4 pencils" in label(2), "the label then", label(2))

    with shop.part("Not paid, and names taken out again"):
        shop.say(P(3), "", note=f"{NOTE}: Order ID {A(3)} | Product: {TITLE}")
        shop.say(P(3), form(3, **three), turn=read)
        c.post(f"/api/orders/{saved(3)['id']}/extra-charms", headers=head, json={"confirm": False})
        check(saved(3)["product_name"] == "Asha" and "Pencil Y1  Name - Asha (all 10 pencils)" in label(3), "not paid: Asha on all 10", (dict(saved(3)), label(3)))
        shop.say(P(3), form(3, **three), turn=read)
        out = shop.say(P(3), form(3, name="Asha", many="1"), turn={"action": "collect", "product_name": "Asha"})
        r = saved(3)
        check((r["product_name"], r["extra_names"]) == ("Asha", "") and "Total:" not in out and "nothing to pay" in (query(3)["inquiry_details"] or "").lower(),
              "back to one name: nothing to pay", (dict(r), out, dict(query(3))))
        out = shop.say(P(3), form(3, name="Asha", many="3", box_two="Ravi", box_two_n="6", box_three="Dev", box_three_n="6"), turn=read)
        check("add up to 10" in out, "numbers that don't make 10: the customer is asked", out)
        check(saved(3)["product_name"] == "Asha | Ravi (6 pencils) | Dev (6 pencils)" and any("Check pencils" in x for x in label(3)),
              "saved as the form says, and the label says it", (dict(saved(3)), label(3)))

    with shop.part("The same in the chat"):
        shop.say(P(4), "", note=f"{NOTE}: Order ID {A(4)} | Product: {TITLE}")
        out = shop.say(P(4), "Asha 5 pencil, Ravi 5 pencil", turn={"action": "collect", "product_name": "Asha 5 pencil | Ravi 5 pencil"})
        r = saved(4)
        check((r["product_name"], r["extra_names"]) == ("Asha (5 pencils) | Ravi (5 pencils)", "Ravi (5 pencils)") and "Total: \u20b920" in out, "two names", (dict(r), out))
        out = shop.say(P(4), "Ravi ki jagah Kabir", turn={"action": "collect", "product_name": "Kabir"})
        r = saved(4)
        check((r["product_name"], r["extra_names"]) == ("Asha (5 pencils) | Kabir (5 pencils)", "Kabir (5 pencils)"), "another name on the same pencils", (dict(r), out))
        out = shop.say(P(1), "4 pencil pe Ravi likh do", turn={"action": "collect", "product_name": "Ravi (4 pencils)"})
        r = saved(1)
        check((r["product_name"], r["extra_names"]) == ("Diksha (6 pencils) | Ravi (4 pencils)", "Ravi (4 pencils)") and "Total: \u20b920" in out,
              "a second name after the order was saved", (dict(r), out))

    with shop.part("Two boxes"):
        shop.say(P(5), "", note=f"{NOTE}: Order ID {A(5)} | Product: {TITLE}")
        two = F.reply_text(__import__("json").dumps({"order_id": A(5), "mode": "single", "qty": "2", "a_item": "Pencil", "a_name": "Asha", "a_s2_name": "Ravi"}),
                           s.BOT_RULE["categories"])
        out = shop.say(P(5), two, turn={"action": "collect", "product_name": "Asha | Ravi", "quantity": "2"})
        r = saved(5)
        check((r["product_name"], r["extra_names"], r["quantity"]) == ("Asha | Ravi", "", "2") and "Total:" not in out, "a name for each box is free", (dict(r), out))

    with shop.part("A name still missing when the label is made"):
        shop.say(P(6), "Hi")
        shop.save(P(6), A(6), product_name="")
        rows = [dict(r) for r in shop.db("fetch", "SELECT * FROM orders WHERE customer_phone=$1", P(6))]
        missing = s.label_missing(rows, "Customized Name Pencils 10 pcs", 1, None)
        n = shop.run(s.send_detail_asks, [{"order_id": A(6), "channel": "Shop Meesho", "phone": P(6), "entries": missing}])
        out = shop.say(P(6), "Asha - 5 pencils\nRavi - 5 pencils")
        r = saved(6)
        check(n == 1 and (r["product_name"], r["extra_names"]) == ("Asha (5 pencils) | Ravi (5 pencils)", "Ravi (5 pencils)") and "Total: \u20b920" in out,
              "two names as the answer", (n, dict(r), out))
