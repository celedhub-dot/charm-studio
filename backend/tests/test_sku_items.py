"""Only the items of the order's SKU: from the screenshot (a listing already known is never matched again, words on the
screen are not a product) and on the label / .txt / questions (details saved for another item are left out).
Run from backend/: python tests/test_sku_items.py. Made-up data; no database, no messages."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DATABASE_URL", "postgresql://none")
os.environ.setdefault("AUTH_SECRET", "x" * 40)
import engraving  # noqa: E402
import label_fit  # noqa: E402
from whole_app import server  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    assert cond, f"FAILED: {label} {extra}"
    passed += 1
    print("  ok ", label)


def row(i, name, charm="", notes="", oid="360000000000000901", **kw):
    return {"id": str(i), "order_id": oid, "product_name": name, "charm": charm, "notes": notes, "quantity": "", "colour": "", **kw}


DIARY = "Personalized Name Leather Diary | Premium Customized Notebook with Name Plate | A5 Size Office & Gift Journal"
PENSET = "Personalized Name Leather Diary with Premium Metal Pen | Customized Notebook Gift Set for Office, Journal & Gifting"
STEPS = "Wallet Key Chain Combo STEP 1:-Place Your Order On Meesho. STEP 2:-Share the below details Order ID Number. Name Charm Design Number."


def listing(shop, sku, title, items):
    return {"shop": shop, "marketplace": "meesho", "product_id": sku, "sku": sku, "title": title, "items": items,
            "items_fixed": items, "products_fixed": ""}


server.CATALOGUE[:] = [listing("Meestuffs", "STEP", STEPS, "wallet, metal keychain"), listing("CELED HUB", "D", DIARY, "diary"),
                       listing("CELED HUB", "DP", PENSET, "pen, diary")]
server.chat_platform.set("Meesho")
server.chat_catalogue_shop.set("celed hub")

print("The product on the screenshot")
text = f"ORDER DETAILS\nOrder ID: 360000000000000901\nShare order details\n{DIARY}\nSupplier: CELED HUB\nOrder placed on 12 Dec"
for products in (None, server.listings_for("CELED HUB Meesho")):
    got = server.ocr_order(text, products)
    check(got["product"] == f"[set: diary] {DIARY}", "the diary's title, not the words 'Order ID' on the screen", got)
check(server.ocr_order("Order ID: 360000000000000901\nShare order details")["product"] == "", "no product on the picture: none is made up")
check({p["sku"] for p in server.listings_for("CELED HUB Meesho")} == {"D", "DP"}, "only this shop's listings")
note = server.screenshot_note(got)
m = server.PRODUCT_NOTE_RE.search(note)
check(m.group(1) == f"[set: diary] {DIARY}", "the whole title is read back from the note", m.groups())
f = {}
server.apply_product(f, m.group(1), seen=m.group(2) or "")
check("_items" not in f and server.cat.items_in(f["_product"]) == ["diary"], "a diary order stays a diary: no pen added", f)
m = server.PRODUCT_NOTE_RE.search("x Product: Leather Diary | A5 | Quantity: 1 | In picture: diary, pen | read by free OCR\nnext")
check((m.group(1), m.group(2).strip()) == ("Leather Diary | A5", "diary, pen"), "title and picture items are read apart", m.groups())
check(server.PRODUCT_NOTE_RE.search("Product: Leather Diary").group(1) == "Leather Diary", "a title alone")

print("Only the title is taken from the screen")
O = "Order ID: 360000000000000901\n"
for line, want in (("Gu) «= Personalized Name Leather Diary | Premium Cust...", f"[set: diary] {DIARY}"),
                   ("ms Pe > Personalized Name Leather Diary | Premium Cust...", f"[set: diary] {DIARY}"),
                   ("we Personalized Name Leather Diary | Premium Cust...", f"[set: diary] {DIARY}"),
                   ("® Estimated Delivery by Thursday, 17th... TRACK ORDER >", ""), ("g, Order Placed", ""), ("Supplier : CELED HUB", ""),
                   ("Mr Asha Kumar Verma", ""), ("; Handmade Passport Cover Rs.199", "Handmade Passport Cover")):
    got = server.ocr_order(O + line, server.listings_for("CELED HUB Meesho"))
    check(got["product"] == want, f"{line[:45]!r} -> {want[:30] or 'nothing'!r}", got)
got = server.ocr_order(O + "Wallet Key Chain Combo STEP 1:-Place Your Ord...", server.listings_for("Meestuffs Meesho"))
check(got["product"] == "[set: wallet, metal keychain] Wallet Key Chain Combo", "ordering steps in a listing's title are left out", got)
for raw, want in (("CELED Men Formal Wallet (Color: Grey)", "CELED Men Formal Wallet"), ("Keychain (Free Size)", "Keychain"),
                  ("CELED Travel Wallet... Color: Yellow,Red", "CELED Travel Wallet..."), ("Leather Diary, Size: A5, Qty: 1", "Leather Diary"),
                  (DIARY, DIARY), ("Wallet \u20b9499", "Wallet")):
    check(server.product_title(raw) == want, f"{raw[:40]!r} -> {want[:30]!r}", server.product_title(raw))

print("The label: only the SKU's items")
D, W = f"[set: diary] {DIARY}", "[set: wallet, metal keychain] Wallet Keychain Combo"


def items(rows, title, qty=1):
    return [(i, str(n), k) for i, _, n, k in label_fit.label_pieces(rows, title, qty)]


def box(rows, title, qty=1):
    return "\n".join(str(x) for x in server.product_stamp(rows, title, qty, None)[1])


both = [row(1, "Asha", "", "Item: Pen"), row(2, "Asha", "31 (Mr)", "Item: Diary")]
check(items(both, D) == [("diary", "Asha", 1)], "a pen saved on a diary order is not printed", items(both, D))
check("Pen" not in box(both, D) and "Charm - 31 (Mr)" in box(both, D), "the box: the diary with its name and charm", box(both, D))
check(server.label_missing(both, D, 1, None) == [], "nothing to ask the customer")
check(not any("PEN" in h for h, _, _ in engraving.grouped(engraving.entries_for_page(1, both, D, 1, ""))), "no pen in the engraving list")
one = [row(1, "Asha", "lucky charm", "Item: Wallet"), row(2, "Asha", "36 (Fairy)", "Item: Keychain")]
check(items(one, D) == [("diary", "Asha", 1)] and "Charm - 36 (Fairy)" in box(one, D), "saved for the wrong items, one name: used for the diary", box(one, D))
two = [row(1, "Asha", "5", "Item: Wallet"), row(2, "Ravi", "", "Item: Keychain")]
b = box(two, D)
check(server.MISSING_NOTE in b and "Name -" not in b and "Check: saved for wallet - Asha, keychain - Ravi" in b,
      "different names: not guessed, the team is told to check", b)
miss = server.label_missing(two, D, 1, None)
check([(e["item"], e["need"], e["mode"]) for e in miss] == [("diary", ["name", "charm"], "new")], "the bot asks; saved rows aren't overwritten", miss)
od = [row(1, "Asha", "5", "Item: Wallet", oid="OD400000000000000901")]
check(items(od, D) == [("diary", "", 1)], "Flipkart: a name for another SKU of the order is never moved", items(od, D))
lab = [row(1, "Diary: Asha | Wallet: Ravi")]
check(items(lab, D) == [("diary", "Asha", 1)], "names written with their item", items(lab, D))

P3 = "[set: 3 keychain] Name Keychain Pack of 3"
check(items([row(1, "Asha | Ravi")], P3) == [("keychain", "Asha", 1), ("keychain", "Ravi", 1), ("keychain", "", 1)], "a pack of 3 with 2 names: the third is asked for",
      items([row(1, "Asha | Ravi")], P3))
check(items([row(1, "Asha")], P3) == [("keychain", "Asha", 3)], "one name for the pack goes on all three")

print("Items with nothing to fill (sold plain, belt, rose, card, heart box): names saved for them never stop the label")
for item in [i for i in server.cat.ITEM_ORDER if not server.cat.NEEDS[i][0]]:
    T = f"[set: {item}] Plain Ladies Wallet"
    for rows, qty in (([row(1, "Asha", "5"), row(2, "Ravi", "7")], 1), ([row(1, "Asha | Ravi", "5 | 7")], 1), ([row(1, "Asha"), row(2, "Asha")], 1),
                      ([row(1, "Asha"), row(2, "Ravi"), row(3, "Dev")], 2)):
        got, b, miss = items(rows, T, qty), box(rows, T, qty), server.label_missing(rows, T, qty, None)
        check(sum(k for *_, k in got) == qty and {i for i, *_ in got} == {item}, f"{item}, {len(rows)} saved rows on a label for {qty}: {qty} on the label", got)
        check("Name -" not in b and server.EXTRA_NOTE not in b and server.MISSING_NOTE not in b, "the box: only the product, no extra name to pay for", b)
        check(miss == [], "nothing to ask the customer", miss)
        check(engraving.txt_blocks_for_page(rows, T, qty, "") == [], "nothing to engrave", engraving.txt_blocks_for_page(rows, T, qty, ""))
W1 = "[set: wallet] MK Wallet"
check("Name - Asha, Ravi (extra)" in box([row(1, "Asha", "5"), row(2, "Ravi", "7")], W1), "a wallet takes a name: the second one is still extra")

print("Combo sets: the label's quantity is the number of sets, names are shared out set by set")
S = "[set: diary, pen] Diary Pen Set"


def sets(names, charm="9", qty="", pen=None):
    return [row(1, pen or names, "", "Item: Pen", quantity=qty), row(2, names, charm, "Item: Diary", quantity=qty)]


b = box(sets("Asha | Ravi | Neha"), S, 3)
check(b.splitlines()[1:] == ["Set 1", "ST Pen  Name - Asha", "Diary  Name - Asha  Charm - 9", "Set 2", "ST Pen  Name - Ravi", "Diary  Name - Ravi  Charm - 9",
                             "Set 3", "ST Pen  Name - Neha", "Diary  Name - Neha  Charm - 9"], "3 names, 3 sets: one name per set", b)
check(server.label_missing(sets("Asha | Ravi | Neha"), S, 3, None) == [], "nothing to ask")
txt = engraving.txt_blocks_for_page(sets("Asha | Ravi | Neha"), S, 3, "")
check([x[1][0] for x in txt if x[0] == "diary"] == ["Asha", "Ravi", "Neha"] and len(txt) == 6, "the .txt: one name per piece, in set order", txt)
six = sets("Asha | Ravi | Neha | Tina | Veer | Zoya", qty="6")
b = box(six, S, 3)
check(b.count("Diary") == 3 and b.count("ST Pen") == 3 and "Set 3\nST Pen  Name - Neha\nDiary  Name - Neha, Tina, Veer, Zoya (extra)" in b and server.EXTRA_NOTE in b,
      "6 names and 'qty 6' on a label for 3: 3 sets, the rest extra (on the diary: a pen takes no extra name)", b)
check("Check: order saved as Qty 6, label is Qty 3" in b, "the team is told the two quantities differ", b)
check(box(sets("Dr. Asha / Asha Rao"), S, 2).count("Dr. Asha / Asha Rao") == 4, "a choice of spellings isn't two names")
msg = server.details_ask_text("360000000000000901", server.label_missing(six, S, 3, None))
check("- Diary: extra name Tina" in msg and "Pen" not in msg.split("more than your set")[1] and "total \u20b960" in msg,
      "extra names go on the diary only (a pen takes no extra name), charged once each", msg)
two = sets("Asha | Ravi")
b, miss = box(two, S, 3), server.label_missing(two, S, 3, None)
check(b.endswith("Set 3\nST Pen\nDiary") and server.MISSING_NOTE in b, "2 names for 3 sets: the third set is blank, red note", b)
check([(e["label"], e["need"], e["mode"]) for e in miss if e["need"]] == [("ST Pen (Set 3)", ["name"], "add"), ("Diary (Set 3)", ["name"], "add")],
      "only set 3's names are asked for", miss)
check({miss[k]["label"]: v for k, v in server.parse_detail_reply("Diary - Neha\nPen - Neha", miss).items()} ==
      {"Diary (Set 3)": {"name": "Neha"}, "ST Pen (Set 3)": {"name": "Neha"}}, "the answer goes to set 3")
check(server.add_piece("Asha | Ravi", "9", "", "Neha", "") == ("Asha | Ravi | Neha", "9"), "saved after the others, none is replaced")
check(server.add_piece("Asha | Ravi", "9", "", "Neha", "5") == ("Asha | Ravi | Neha", "9 | 9 | 5"), "with its own charm")
check(server.add_piece("Asha | Ravi", "4 | 5", "Ravi", "Ravi K", "") == ("Asha | Ravi K", "4 | 5"), "a corrected name stays in its place")
b = box(sets("Asha | Ravi", charm="4 | 5"), S, 2)
check("Diary  Name - Asha  Charm - 4" in b and "Diary  Name - Ravi  Charm - 5" in b, "each set its own charm", b)
b = box(sets("Asha", charm="4, 5", qty="2"), S, 2)
check(b.count("Name - Asha") == 4 and "Charm - 4\n" in b and b.endswith("Charm - 5"), "one name for all sets, 2 charms: one per set", b)
b = box(sets("Asha | Ravi", pen="Tina | Veer"), S, 2)
check("Set 2\nST Pen  Name - Veer\nDiary  Name - Ravi" in b, "different names for pens and diaries", b)
own = [row(1, "Asha", "4", "Item: Diary"), row(2, "Ravi", "5", "Item: Diary"), row(3, "Asha | Ravi", "", "Item: Pen")]
b = box(own, S, 2)
check(b.count("Diary") == 2 and "Set 2\nST Pen  Name - Ravi\nDiary  Name - Ravi  Charm - 5" in b, "a row per set: one diary each", b)
b = box([row(1, "Diary: Asha | Diary: Ravi | Pen: Tina | Pen: Veer", "9")], S, 2)
check("Set 1\nST Pen  Name - Tina\nDiary  Name - Asha" in b, "names written with their item are shared out too", b)
combo = [{**r, "id": str(k), "order_id": "360000000000000901"} for k, r in enumerate(sets("Asha | Ravi"))]
plan = server.plan_labels([(["360000000000000901_1"], 1), (["360000000000000901_2"], 1)], combo)
got = [[server.label_order(o, [f"360000000000000901_{p['piece']}"], p["piece"], p["pieces"], 1)["product_name"] for o in p["matches"]] for p in plan]
check(got == [["Asha", "Asha"], ["Ravi", "Ravi"]], "a label for each set: each shows its own name", (plan, got))
m3 = server.label_missing([row(1, "Asha | Ravi")], P3, 1, None)
check([e["mode"] for e in m3 if e["need"]] == ["add"], "a pack's third name is added, not written over the others", m3)

print("Unchanged")
ok = [row(1, "Asha", "5", "Item: Wallet"), row(2, "Ravi", "", "Item: Keychain")]
check(items(ok, W) == [("wallet", "Asha", 1), ("keychain", "Ravi", 1)], "a real combo keeps both items", items(ok, W))
check(items(ok[:1], W)[1][1] == "", "a missing item is still printed blank and asked for")
check(len(items(both, "Personalised Diary")) == 2,
      "a SKU whose contents aren't checked: nothing is left out")
check(items([row(1, "Asha | Ravi")], "[set: 2 passport cover] Passport Duo") == [("passport cover", "Asha", 1), ("passport cover", "Ravi", 1)], "a couple set keeps both names")
print(f"\nALL {passed} CHECKS PASSED")
