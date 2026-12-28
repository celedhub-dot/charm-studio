"""Shop product names (MK Wallet, 3 Fold Clutch...), the label box that prints each product with its own name and charm,
and the label download order (courier, A-Z / numbers / misc / blank, single then combos). Made-up data; no database.

    cd backend
    .venv/Scripts/python.exe tests/test_product_names.py
"""
import os
import secrets
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
os.environ.update({"DB_SCHEMA": "charm_test_product_names", "AUTH_SECRET": secrets.token_urlsafe(48),
                   "ADMIN_PASSWORD": "legacy-pass-123", "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": ""})

import catalogue as cat  # noqa: E402
from whole_app import server  # noqa: E402

failures, passed = [], []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))
    (passed if ok else failures).append(name)


T = cat.product_table()
print("Product names")
p, u = cat.parse_products("Leher Wallet, Metal Keychain & Gliter Pen", T)
check("combo with spellings", cat.products_text(p) == "Changer Wallet, Metal Keychain, Glitter Pen" and not u, (p, u))
p, u = cat.parse_products("2 MK passport cover", T)
check("count in front", p == [("MK Passport Cover", 2)] and cat.items_from_products(p, T) == "2 passport cover", p)
p, u = cat.parse_products("3 Fold Clutch & Rose & Card", T)
check("3 Fold Clutch is one clutch, not 3", p[0] == ("3 Fold Clutch", 1) and len(p) == 3, p)
p, u = cat.parse_products("2 nos Metal keychain", T)
check("'2 nos'", p == [("Metal Keychain", 2)], p)
for a, b in [("Premium Wallet", "Imported Wallet"), ("Grain wallet", "Imported Wallet"), ("Imported keychain", "Leather Keychain"),
             ("Lkey", "Leather Keychain"), ("Mkey", "Metal Keychain"), ("Pen", "ST Pen"), ("Name chain", "Necklace Chain"),
             ("Lehar wallet", "Changer Wallet"), ("Doctor keychain", "CA Keychain")]:
    p, _ = cat.parse_products(a, T)
    check(f"slash name {a} -> {b}", p == [(b, 1)], p)
check("MK Keychain is the leather keychain", T["mk keychain"][1] == "leather keychain")
p, u = cat.parse_products("Spaceship Wallet", T)
check("unknown name reported", not p and u == ["Spaceship Wallet"], (p, u))
T2 = cat.product_table([("Royal Wallet", "wallet")])
check("staff-added name", cat.parse_products("royal wallet", T2)[0] == [("Royal Wallet", 1)])

print("Label box")
box = lambda rows, items, qty, fixed: server.product_stamp(rows, cat.product_text({"title": "x", "items_fixed": items}), qty,  # noqa: E731
                                                          {"products_fixed": fixed})
st = box([{"product_name": "Abhishek", "charm": "22"}], "wallet", 1, "MK Wallet")
check("single: product, name and charm on one line", st[1] == [server.PANEL_NOTE, "MK Wallet  Name - Abhishek  Charm - 22"], st)
st = box([{"product_name": "Wallet: Asha | Keychain: Ravi", "charm": "33"}], "wallet, metal keychain", 2, "Imported Wallet, Metal Keychain")
lines = list(st[1])
check("combo qty 2: Set 1 then Set 2 with the same names",
      lines[1] == "Set 1" and lines[4] == "Set 2" and lines[2] == lines[5] and lines[2].startswith("Imported Wallet  Name - Asha")
      and lines[3] == "Metal Keychain  Name - Ravi", lines)
check("no charm on a metal keychain", "Charm" not in lines[3], lines)
st = box([{"product_name": "Asha | Ravi", "charm": "5 | 7", "quantity": "2"}], "wallet", 2, "MK Wallet")
check("2 wallets, 2 names: one per set", list(st[1])[1:] == ["Quantity 1", "MK Wallet  Name - Asha  Charm - 5", "Quantity 2",
                                                            "MK Wallet  Name - Ravi  Charm - 7"], st[1])
st = box([{"product_name": "Neha", "charm": "1"}], "wallet, card, heart box", 1, "Changer Wallet, Heart Box, Card")
check("gifts listed without a name", "Card" in st[1] and "Heart Box" in st[1], st[1])
st = server.product_stamp([{"product_name": "Neha", "charm": "1"}], "Customised wallet", 1, None)
check("no product names saved: item name used", st[1][1] == "Wallet  Name - Neha  Charm - 1", st)
st = box([{"product_name": "Asha | Ravi", "charm": "4 | 19", "colour": "Asha: black | Ravi: dark chocolate"}], "2 passport cover", 1, "2 MK Passport Cover")
check("each piece its own colour (by name); MK Passport Cover has no dark chocolate: Check Colour",
      st[1][1].endswith("Colour - Black") and st[1][2].endswith("Colour - Check Colour (dark chocolate)"), st[1])
st = box([{"product_name": "Asha | Ravi", "charm": "1 | 2", "colour": "Black | Red"}], "2 passport cover", 1, "2 MK Passport Cover")
check("each piece its own colour (by place)", st[1][1].endswith("Colour - Black") and st[1][2].endswith("Colour - Red"), st[1])
st = box([{"product_name": "Asha | Ravi", "charm": "1 | 2", "colour": "Black"}], "2 passport cover", 1, "2 MK Passport Cover")
check("one colour for both", st[1][1].endswith("Colour - Black") and st[1][2].endswith("Colour - Black"), st[1])
st = box([{"product_name": "Mehtab / Ayesha"}], "2 passport cover", 1, "2 MK Passport Cover")
check("'A / B' on 2 covers: one name each", st[1][1:] == ["MK Passport Cover  Name - Mehtab", "MK Passport Cover  Name - Ayesha"], st[1])
st = box([{"product_name": "Mehtab / Ayesha"}], "passport cover", 1, "MK Passport Cover")
check("'A / B' on 1 cover stays whole", st[1][1:] == ["MK Passport Cover  Name - Mehtab / Ayesha"], st[1])
st = server.product_stamp([{"product_name": "Dr Sam", "quantity": "2"}], "Doctor Symbol Name Engraved Key Chain | doctor keychain", 1, None)
check("saved Qty 2 on a Qty 1 label: printed once, with a check line",
      sum("Name - Dr Sam" in l for l in st[1]) == 1 and any(l.startswith("Check: order saved as Qty 2") for l in st[1]), st[1])
st = server.product_stamp([{"product_name": "Dr Sam", "quantity": "4"}], "Name Pen Pack of 4", 1, None)
check("pack of 4 with one name keeps 4", sum("Name - Dr Sam" in l for l in st[1]) == 4, st[1])
for item, title, want in [("pen", "Customised Ball Pen", "ST Pen"), ("metal keychain", "Metal Keyring", "Metal Keychain"),
                         ("passport cover", "Imported passport cover", "Imported Passport Cover"), ("chain", "Name chain", "Chain Pendant"),
                         ("wallet", "Genuine Leather Wallet", "Wallet")]:
    check(f"no product names saved: {item} -> {want}", cat.default_product_name(item, title, T) == want, cat.default_product_name(item, title, T))
check("instruction on the older boxes too", server.order_stamp({"product_name": "Riya"})[1][0] == server.PANEL_NOTE)

print("Label order")
cfg = server.DEFAULT_SETTINGS["label_order"]
check("courier read from the label", server.label_courier("Ship via E-Kart Logistics", cfg["couriers"]) == 4
      and server.label_courier("XPRESS BEES", cfg["couriers"]) == 0 and server.label_courier("Bluedart", cfg["couriers"]) == 5)
W = cat.product_text({"title": "x", "items_fixed": "wallet"})
C2 = cat.product_text({"title": "x", "items_fixed": "wallet, metal keychain"})
labels = [  # (text, rows, title)
    ("Ekart", [{"product_name": "Aman"}], W),
    ("Valmo", [{"product_name": "Zoya"}], W),
    ("Valmo", [{"product_name": "Bina"}], C2),
    ("Valmo", [{"product_name": "Arjun"}], W),
    ("Valmo", [{"product_name": "7 Star"}], W),
    ("Valmo", [{"product_name": "Raj", "charm": "logo photo"}], W),
    ("Valmo", [], W),
    ("Xpressbees", [{"product_name": "Yash"}], W),
]
order = sorted(range(len(labels)), key=lambda i: server.label_sort_key(i, *labels[i], cfg))
got = [(labels[i][0], (labels[i][1] or [{}])[0].get("product_name", "-")) for i in order]
want = [("Xpressbees", "Yash"), ("Valmo", "Arjun"), ("Valmo", "Zoya"), ("Valmo", "Bina"), ("Valmo", "7 Star"),
        ("Valmo", "Raj"), ("Valmo", "-"), ("Ekart", "Aman")]
check("courier, then singles A-Z, combo 2, numbers, misc, blank", got == want, got)
cfg2 = {**cfg, "sizes": {**cfg["sizes"], "az": [2, 1, 3, 4, 5, 6, 7, 8, 9, 10]}}
order = sorted([1, 2, 3], key=lambda i: server.label_sort_key(i, *labels[i], cfg2))
check("combo 2 first when set", [labels[i][1][0]["product_name"] for i in order] == ["Bina", "Arjun", "Zoya"], order)

print()
if failures:
    raise AssertionError("FAILED: " + "; ".join(failures))
print(f"ALL {len(passed)} CHECKS PASSED")
