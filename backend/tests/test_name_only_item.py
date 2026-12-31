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
        check({k for k, v in view.items() if v is True} == {"show_name", "show_xname", "show_note"} and "charm" not in view["note"], "only the name (and an extra name)", view)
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
