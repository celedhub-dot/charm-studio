"""Combo / "Pack of" listings: the shop's checked contents, the "which set?" question for a cut-off screenshot title,
and the items the screenshot reader sees in the product picture. Made-up listings only; no database, nothing billed.

    cd backend
    .venv/Scripts/python.exe tests/test_combo_sets.py
"""
import os
import secrets
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
os.environ.update({"DB_SCHEMA": "charm_test_combo_sets", "AUTH_SECRET": secrets.token_urlsafe(48),
                   "ADMIN_PASSWORD": "legacy-pass-123", "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": ""})

import catalogue as cat  # noqa: E402
import label_text  # noqa: E402
from whole_app import server  # noqa: E402

failures = []
passed = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))
    (passed if ok else failures).append(name)


TITLE2 = "testshop Men Casual, Trendy Black Genuine Leather Wallet (4 Card Slots, Pack of 2)"
TITLE3 = "testshop Men Casual, Trendy Black Genuine Leather Wallet (4 Card Slots, Pack of 3)"
SINGLE = "testshop Men Casual, Trendy Black Genuine Leather Wallet (4 Card Slots)"
LISTINGS = [
    {"shop": "Test", "marketplace": "flipkart", "product_id": "L1", "sku": "T-BLK-LW-STP", "title": TITLE2,
     "items_fixed": "wallet,pen"},
    {"shop": "Test", "marketplace": "flipkart", "product_id": "L2", "sku": "T-BLK-LW-STP-MK", "title": TITLE3,
     "items_fixed": "wallet,metal keychain,pen"},
    {"shop": "Test", "marketplace": "flipkart", "product_id": "L3", "sku": "T-BLK-LW", "title": SINGLE, "items_fixed": ""},
    {"shop": "Test", "marketplace": "flipkart", "product_id": "L4", "sku": "T-PEN2", "title": "testshop Ball Pen (Pack of 2)",
     "items_fixed": ""},
]
CUT = "testshop Men Casual, Trendy..."

# --- checked contents ------------------------------------------------------------------------------------------
check("checked contents lead the listing text", cat.product_text(LISTINGS[1]).startswith("[set: wallet, metal keychain, pen] "))
check("a listing with no checked contents is just its title", cat.product_text(LISTINGS[2]) == SINGLE)
check("checked contents win over the title's words", cat.items_in(cat.product_text(LISTINGS[1])) == ["wallet", "metal keychain", "pen"],
      cat.items_in(cat.product_text(LISTINGS[1])))
check("unknown words in checked contents are dropped",
      cat.product_text({"title": "X Wallet", "items_fixed": "wallet,spaceship"}) == "[set: wallet] X Wallet")
check("needs for a checked set ask a name per item",
      cat.needs_for(cat.product_text(LISTINGS[1]))["items"] == ["wallet", "metal keychain", "pen"])
check("a full title still matches its own listing", cat.best_match(TITLE3, LISTINGS) is LISTINGS[1])
check("SKU on a label gives the checked set",
      cat.items_in(cat.product_text(cat.sku_match("T-BLK-LW-STP-MK", LISTINGS, "flipkart"))) == ["wallet", "metal keychain", "pen"])
_, title, qty = label_text.label_listing("1 T-BLK-LW-STP-MK | testshop Men Casual Wallet", LISTINGS)
check("label page reads the combo from the SKU", cat.items_in(title) == ["wallet", "metal keychain", "pen"], title)

# --- cut-off title: which set? ---------------------------------------------------------------------------------
sets = cat.set_choices(CUT, LISTINGS)
check("cut-off title offers each different set", sets == [["wallet", "pen"], ["wallet", "metal keychain", "pen"], ["wallet"]], sets)
check("no single match for a cut-off title that fits several sets", cat.best_match(CUT, LISTINGS) is None)
check("a full title asks nothing", cat.set_choices(TITLE2, LISTINGS) == [])
check("a title matching nothing asks nothing", cat.set_choices("Another brand Kada for men", LISTINGS) == [])
TWINS = LISTINGS + [{"shop": "Test", "marketplace": "flipkart", "product_id": "L5", "sku": "T-BLK-LW-LK-STP", "title": TITLE3,
                     "items_fixed": "wallet,leather keychain,pen"}]
check("one full title used for two different sets: no single match", cat.best_match(TITLE3, TWINS) is None)
check("one full title used for two different sets: the bot asks",
      cat.set_choices(TITLE3, TWINS) == [["wallet", "metal keychain", "pen"], ["wallet", "leather keychain", "pen"]],
      cat.set_choices(TITLE3, TWINS))
check("the same title twice with the same set still matches",
      cat.best_match(TITLE2, LISTINGS + [{**LISTINGS[0], "product_id": "L6"}]) is not None)

server.CATALOGUE[:] = LISTINGS
fields = {"order_id": "OD339000000000000100"}
server.apply_product(fields, CUT)
check("the bot never asks which set: no choices kept", "_set_choices" not in fields and "_set_staff" not in fields, fields)
check("the product stays the screenshot title (the label tells the set)", fields.get("_product") == CUT, fields)
check("one name completes the order", server.step_filled({**fields, "product_name": "Aarav"}, "product_name"))
q = server.missing_questions(fields)
check("no set question, just the name and charm", "set" not in q.lower() and "charm" in q.lower(), q)
check("an old chat still holding set choices is not asked either",
      "Which set" not in server.missing_questions({**fields, "_set_choices": "wallet,pen|wallet"}))
fields["_set_choices"] = "wallet,pen|wallet,metal keychain,pen|wallet"

check("'2' picks the second set", server.pick_set("2", fields) == ["wallet", "metal keychain", "pen"])
check("'option 1' picks the first set", server.pick_set("option 1", fields) == ["wallet", "pen"])
check("'5' picks nothing", server.pick_set("5", fields) is None)
check("items in words pick the set", server.pick_set("wallet keychain and pen", fields) == ["wallet", "metal keychain", "pen"])
check("'wallet and pen' picks that set", server.pick_set("wallet and pen", fields) == ["wallet", "pen"])
check("a name is not a choice", server.pick_set("Aarav", fields) is None)
check("a whole-message choice is recognised", bool(server.SET_ONLY_RE.fullmatch("2")) and not server.SET_ONLY_RE.fullmatch("22"))

server.choose_set(fields, ["wallet", "metal keychain", "pen"])
check("choosing clears the choices", "_set_choices" not in fields and "_set_title" not in fields, fields)
check("the chosen set becomes the product", fields.get("_items") == "wallet,metal keychain,pen", fields)
check("the product keeps the screenshot title", fields.get("_product", "").endswith(CUT), fields.get("_product"))
q = server.missing_questions(fields)
check("then a name per item is asked", "Wallet -" in q and "Keychain -" in q and "Pen -" in q, q)

single = {"order_id": "OD339000000000000100", "_set_choices": "wallet,pen|wallet"}
server.choose_set(single, ["wallet"])
check("a single wallet asks one name", not single.get("_items") and single.get("_product", "").startswith("[set: wallet]"), single)

# --- the product picture on the screenshot ---------------------------------------------------------------------
check("items seen are kept as known words", server.items_seen(["Wallet", "pen", "keychain"]) == "wallet, pen, keychain")
check("one item seen says nothing", server.items_seen(["wallet"]) == "")
check("unknown things seen are dropped", server.items_seen(["wallet", "box", "pen"]) == "wallet, pen")
check("not a list: nothing", server.items_seen("wallet, pen") == "")
note = server.screenshot_note({"order_page": "yes", "order_id": "OD339000000000000100", "product": CUT,
                               "items_seen": "wallet, keychain, pen"})
check("the note shows the items in the picture", "| In picture: wallet, keychain, pen" in note, note)
m = server.PRODUCT_NOTE_RE.search(note)
check("the note gives the title and the picture items", m and m.group(1).strip() == CUT and m.group(2) == "wallet, keychain, pen",
      m and m.groups())
seen = {"order_id": "OD339000000000000100"}
server.apply_product(seen, m.group(1).strip(), seen=m.group(2))
check("the picture picks the set without asking", seen.get("_items") == "wallet,metal keychain,pen"
      and "_set_choices" not in seen, seen)
plain = server.PRODUCT_NOTE_RE.search("Read from screenshot: Order ID 1 | Product: Kada | Quantity: 1")
check("a note without picture items still reads", plain.group(1).strip() == "Kada" and plain.group(2) is None)
unsure = {"order_id": "OD339000000000000100"}
server.apply_product(unsure, CUT, seen="wallet, belt")
check("picture items that fit no set: still no set question", not unsure.get("_set_choices") and not unsure.get("_set_staff")
      and "set" not in server.missing_questions(unsure).lower(), unsure)

# --- a message choosing a charm is not a request to see the charm chart ------------------------------------------
for text in ("Charm design 20\nName- Aarav", "charm no 5", "12 charm", "Charm: 7"):
    check(f"{text!r} chooses a charm", server.charm_given(text) and bool(server.CHARM_HELP_RE.search(text) or True))
for text in ("charm design kya hai?", "show charm options", "which charm list", "charm 99 design"):
    check(f"{text!r} still asks to see the chart", not server.charm_given(text) and bool(server.CHARM_HELP_RE.search(text)),
          (server.charm_given(text), bool(server.CHARM_HELP_RE.search(text))))

# --- a set with 2 of an item: labels print one name per piece ------------------------------------------------------
import label_fit
pair = cat.product_text({"title": "Travel Document Holder (Pack of 2)", "items_fixed": "2 passport cover"})
check("the count is kept in the set", pair.startswith("[set: 2 passport cover]") and cat.items_in(pair) == ["passport cover"]
      and cat.set_counts(pair) == {"passport cover": 2}, pair)
check("'passport cover x2' reads the same", cat.set_entry("passport cover x2") == ("passport cover", 2))
two = label_fit.label_pieces([{"product_name": "Asha | Ravi", "notes": "", "quantity": ""}], pair, 1)
check("two names on a pair: one piece each", [(i, n, c) for i, _, n, c in two] == [("passport cover", "Asha", 1), ("passport cover", "Ravi", 1)], two)
one = label_fit.label_pieces([{"product_name": "Asha", "notes": "", "quantity": ""}], pair, 1)
check("one name on a pair: 2 pieces with that name", [(n, c) for _, _, n, c in one] == [("Asha", 2)], one)
check("2 sets of a pair: 4 pieces", [c for *_, c in label_fit.label_pieces([{"product_name": "Asha", "notes": "", "quantity": ""}], pair, 2)] == [4])
duo = cat.product_text({"title": "x", "items_fixed": "2 wallet, pen"})
got = label_fit.label_pieces([{"product_name": "Wallet: Asha | Wallet: Ravi | Pen: Dev", "notes": "", "quantity": ""}], duo, 1)
check("a combo with 2 wallets: each wallet its own name", [(i, n, c) for i, _, n, c in got] == [("wallet", "Asha", 1), ("wallet", "Ravi", 1), ("pen", "Dev", 1)], got)
trio = cat.product_text({"title": "x", "items_fixed": "wallet, metal keychain, pen"})
check("a plain combo is unchanged", [c for *_, c in label_fit.label_pieces([{"product_name": "Asha", "notes": "", "quantity": ""}], trio, 2)] == [2, 2, 2])

print()
print(f"ALL {len(passed)} CHECKS PASSED" if not failures else f"{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
