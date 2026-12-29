"""Customer database rules with made-up labels, orders and returns. No database needed.

    cd backend
    .venv/Scripts/python.exe tests/test_customers.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import customers as c  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


print("Address from the label")
fk = ("Shipping/Customer address:\nName: Test Kumar,\n12 Sample Road, Test Nagar,\nKolkata - 700001, IN-WB\nNot for resale.\n")
a = c.label_address(fk)
check(a["name"] == "Test Kumar" and a["pincode"] == "700001" and a["state"] == "West Bengal" and a["city"] == "Kolkata", "Flipkart", a)
check(c.region_of(a["state"]) == "East", "West Bengal is East")
fk2 = "Shipping/Customer address:\nName: Test,\nRoad 1,\nNellore - 524000, IN- AP\nNot for resale."
check(c.label_address(fk2)["state"] == "Andhra Pradesh", "\"IN- AP\" with a space")
ms = ("Customer Address \nTest Singh\nHouse 4 Block B \nNear Test Park \nBangalore South, Karnataka, 560000\nIf undelivered, return to: \nCELED HUB\n")
a = c.label_address(ms)
check(a["name"] == "Test Singh" and a["state"] == "Karnataka" and a["city"] == "Bangalore South" and a["pincode"] == "560000", "Meesho", a)
check("9876543210" not in c.label_address(ms.replace("Near Test Park", "Near Test Park 9876543210"))["address"], "a phone number is never kept in the address")


def lab(oid, name="Test Kumar", addr="12 Sample Road, Kolkata - 700001, IN-WB", qty=1, needs=True, batch="b1", state="West Bengal"):
    return {"order_id": oid, "buyer_name": name, "address": addr, "state": state, "qty": qty, "needs_custom": needs,
            "batch": batch, "marketplace": "flipkart"}


print("Normal and Bulk")
people = c.build([lab("OD1001", qty=2)], [], [])
check(people[0]["category"] == "normal" and people[0]["region"] == "East", "an order of 2 is Normal")
check(c.build([lab("OD1001", qty=4)], [], [])[0]["category"] == "normal", "an order of 4 is Normal")
people = c.build([lab("OD1001", qty=5)], [], [])
check(people[0]["category"] == "bulk", "an order of 5 is Bulk (owner, 25 Dec 2026)")
people = c.build([lab("OD1001", qty=3, batch="x"), lab("OD1002", qty=3, batch="x")], [], [])
check(people[0]["category"] == "bulk", "two order IDs of 3 in the same label upload are Bulk")
people = c.build([lab("OD1001", qty=3, batch="x"), lab("OD1002", qty=3, batch="y")], [], [])
check(people[0]["category"] == "bulk", "3 + 3 on different days are Bulk too (owner, 25 Dec 2026)")
blank = lambda oid, batch, **k: {"order_id": oid, "buyer_name": "Test Buyer", "address": "9 Test Road", "batch": batch, "needs_custom": True, **k}  # noqa: E731
two = [blank("100000000000000001_1", "a"), blank("100000000000000002_1", "b")]
check(not c.build([*two, blank("100000000000000001_2", "c", needs_custom=False, made=False), blank("100000000000000003_1", "d", made=False)], [], [])[0]["suspicious"],
      "labels that were only uploaded are no proof")
check(c.build([*two, blank("100000000000000003_1", "d")], [], [])[0]["suspicious"], "three that were made are")
asked = [{"order_id": "1009", "product_name": "Asha", "charm": "", "customer_phone": "910000000009"}]
check(c.build([], asked, [])[0]["category"] == "normal" and c.build([], asked, [], ["910000000009"])[0]["category"] == "bulk",
      "one piece, but the chat is bulk: Bulk")
check(all(c.said_bulk(x) for x in ("I want bulk order", "Mujhe bulk me chiye", "Bulk order", "50 piece", "need 5 pcs", "wholesale rate?", "थोक में चाहिए")),
      "writing about a bulk order")
check(not any(c.said_bulk(x) for x in ("I am a reseller", "Quantity -03 pcs", "2 pieces", "charm no 35", "Name - Asha", "", None)),
      "a reseller, 3 pieces or a charm number are not a bulk order")
people = c.build([lab("1111111111_1", qty=3), lab("1111111111_2", qty=3)], [], [])
check(people[0]["orders"] == 1 and people[0]["category"] == "bulk", "Meesho sub-orders are one order")

print("Suspicious: no customisation details 3 times")
three = [lab("OD1001", batch="a"), lab("OD1002", batch="b"), lab("OD1003", batch="c")]
people = c.build(three, [], [])
check(people[0]["suspicious"] and "No customisation details in 3 separate label uploads" in people[0]["reasons"][0], "3 uploads without details", people[0]["reasons"])
check(c.label_warning(people[0]).startswith("SUSPICIOUS CUSTOMER: "), "the label line")
check(not c.build(three[:2], [], [])[0]["suspicious"], "2 is not enough")
check(not c.build([dict(x, batch="same") for x in three], [], [])[0]["suspicious"], "3 orders in one label upload count once")
with_details = [{"order_id": "1002", "product_name": "Asha", "charm": "", "customer_phone": "910000000001"}]
people = c.build(three, with_details, [])
check(not people[0]["suspicious"] and people[0]["phone"] == "910000000001", "details for one of them: not suspicious; phone from WhatsApp")
check(not c.build([dict(x, needs_custom=False) for x in three], [], [])[0]["suspicious"], "products needing no name/charm never count")
check(not c.build([dict(x, needs_custom=None) for x in three], [], [])[0]["suspicious"], "unknown products are no proof")
check(not c.build([dict(x, address="") for x in three], [], [])[0]["suspicious"], "without an address there is no match: not marked")
mixed = [lab("OD1001"), lab("OD1002", addr="Other Road, Pune - 411001, IN-MH"), lab("OD1003")]
check(not any(p["suspicious"] for p in c.build(mixed, [], [])), "same name, another address: a different customer")
check(c.label_warning(c.match_on_label(c.build(three, [], []), "test  KUMAR", "12 sample road kolkata 700001 in wb")), "spaces, case and commas don't matter")

print("Suspicious: 3 returns / RTO (from the returns report)")
ok = [{"order_id": o, "product_name": "X", "charm": ""} for o in ("1001", "1002", "1003")]
back = [{"order_id": "OD1001", "kind": "return"}, {"order_id": "OD1002", "kind": "rto"}, {"order_id": "OD1003", "kind": "rto"}]
people = c.build(three, ok, back)
check(people[0]["suspicious"] and "1 returns and 2 RTO" in people[0]["reasons"][0], "3 came back", people[0]["reasons"])
check(people[0]["returns"] == 1 and people[0]["rto"] == 2, "counted")
check(not c.build(three, ok, back[:2])[0]["suspicious"], "2 came back: not marked")
check(not c.build(three, ok, [])[0]["suspicious"], "no returns report: not marked")

print("WhatsApp-only customers")
wa = [{"order_id": "5551", "customer_phone": "910000000002", "buyer_name": "Test Wa", "quantity": "8", "channel": "meesho"}]
people = c.build([], wa, [])
check(people[0]["phone"] == "910000000002" and people[0]["address"] == "" and people[0]["category"] == "bulk"
      and not people[0]["suspicious"], "name and phone with no address; never suspicious")

print("Returns report")
rows = [["Order ID", "Return Type", "Return Reason", "Return Requested Date"],
        ["OD100100100", "courier_return", "", "2026-12-01"], ["OD100200200", "customer_return", "Damaged", "2026-12-02"], ["", "", "", ""]]
got = c.parse_returns(rows)
check([g["kind"] for g in got] == ["rto", "return"], "Flipkart courier_return is RTO", got)
got = c.parse_returns([["Sub Order No", "Type"], ["1111111111_1", "RTO"], ["2222222222_1", "Customer Return"]])
check([g["kind"] for g in got] == ["rto", "return"], "Meesho sub orders")
try:
    c.parse_returns([["a", "b"], ["1", "2"]])
    check(False, "no order column")
except ValueError:
    check(True, "a file without an order column is refused")

print(f"\nALL {passed} CHECKS PASSED")
