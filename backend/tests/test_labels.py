"""Check label reading and the printed layout with made-up labels shaped like real Meesho / Flipkart / courier ones.
(Real labels contain customer details, so they never go in the repository.) No database needed.

    cd backend
    .venv/Scripts/python.exe tests/test_labels.py
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
os.environ.setdefault("AI_PROVIDER", "anthropic")

import label_pdf  # noqa: E402
import pymupdf  # noqa: E402
from whole_app import server  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def barcode(page, x, y, w=120, h=30):
    for i in range(int(w // 3)):
        if i % 2 == 0:
            page.draw_rect(pymupdf.Rect(x + i * 3, y, x + i * 3 + 1.2, y + h), color=None, fill=(0, 0, 0))


def meesho_page(doc, oid, with_invoice=True, date="27.10.2026"):
    p = doc.new_page(width=595, height=842)
    p.draw_rect(pymupdf.Rect(10, 10, 585, 335), color=(0, 0, 0), width=1)
    p.insert_text((20, 30), "Customer Address", fontsize=9)
    p.insert_text((20, 45), "Test Customer, 1 Sample Road, Kanpur 208013", fontsize=9)
    barcode(p, 360, 210)
    p.insert_text((360, 200), "1490843210642520", fontsize=12)  # courier AWB: must not be taken as the order ID
    p.insert_text((20, 300), "Product Details", fontsize=9)
    p.insert_text((20, 315), "SKU      Size     Qty     Color     Order No.", fontsize=9)
    p.insert_text((20, 328), f"0911-10  Free Size  1  Lavendar  {oid}", fontsize=9)
    p.draw_line((10, 335), (585, 335), color=(0, 0, 0), width=1)
    if with_invoice:
        p.insert_text((240, 350), "TAX INVOICE", fontsize=10)
        p.insert_text((20, 370), f"Purchase Order No. {oid.split('_')[0]}   Order Date {date}   Invoice Date 28.10.2026", fontsize=8)
        p.insert_text((20, 400), "Description   HSN   Qty   Total", fontsize=8)
        p.insert_text((20, 520), "Tax is not payable on reverse charge basis.", fontsize=8)
    return p


def flipkart_small(doc, oid):
    p = doc.new_page(width=221, height=360)
    p.insert_text((40, 15), oid + " PREPAID", fontsize=7)
    barcode(p, 10, 30, 60, 120)
    p.insert_text((80, 200), "Shipping/Customer address:", fontsize=6)
    p.insert_text((10, 260), "Sold By: CELED HUB, Kanpur", fontsize=5)
    p.insert_text((10, 300), "1 Black-Diary | CELED 2026 A5 Diary", fontsize=5)
    barcode(p, 10, 320, 150, 18)
    p.insert_text((10, 350), "Not for resale.      Printed at 0926 hrs, 30/10/26", fontsize=5)
    return p


def text_rect(page, needle):
    hits = page.search_for(needle)
    return hits[0] if hits else None


print("Reading order IDs")
check(server.detect_ids("Invoice No:\n904018861570\nOrder No:\n904018861570") == ["904018861570"], "12-digit 'Order No:' from other channels")
doc = pymupdf.open()
check(server.detect_ids(meesho_page(doc, "346592266133259264_1").get_text())[0] == "346592266133259264_1", "Meesho sub-order ID first")
check("1490843210642520" not in server.detect_ids(meesho_page(doc, "346592266133259264_1").get_text()), "courier AWB number ignored when an order number is printed")
check(server.detect_ids("OD438950920364369100 PREPAID AWB No. FMPP4422822995") == ["OD438950920364369100"], "Flipkart OD number")
check(server.detect_ids("Order Id:\nOD439013320948438100\nOrder Date: 29-10-2026") == ["OD439013320948438100"], "Flipkart invoice 'Order Id:'")
check(server.detect_ids("please send my order no. soon") == [], "'order no' followed by words isn't an ID")
check(str(server.detect_label_date("Order Date: 29-10-2026, 06:14 PM\nInvoice Date: 29-10-2026")) == "2026-10-29", "Flipkart date with time")
check(server.detect_label_date("Printed at 0926 hrs, 30/10/26") is None, "'Printed at' isn't an order date")

STAMP = ("CUSTOMISATION", ["Name: AARAV", "Charm: Heart", "Notes: gift wrap"], server.GREEN)

print("Meesho A4: box right below the label, invoice moved down")
src = pymupdf.open()
meesho_page(src, "346592266133259264_1")
meesho_page(src, "343610170472105280_1", with_invoice=False)
out = pymupdf.open(stream=server.build_label_pdf(src, [STAMP, STAMP], "bottom-right", 8), filetype="pdf")
check(out.page_count == 2 and out[0].rect.width == 595, "same number of A4 pages")
pg = out[0]
lab, box, inv = text_rect(pg, "Product Details"), text_rect(pg, "CUSTOMISATION"), text_rect(pg, "TAX INVOICE")
check(box and lab and inv and lab.y1 < box.y0 < inv.y0, "order: label, then box, then invoice", (lab, box, inv))
check(box.y0 - 335 >= label_pdf.BOX_GAP - 1, "gap between label and box")
order_row = text_rect(pg, "343610170472105280_1") or text_rect(pg, "346592266133259264_1")
check(order_row and order_row.y1 < box.y0, "box doesn't cover the label")
check(text_rect(pg, "Tax is not payable") is not None, "invoice still all there")
check(text_rect(out[1], "CUSTOMISATION").y0 > text_rect(out[1], "Product Details").y1, "label-only page: box below the label")

print("Flipkart 4x6: every label on its own page, box under each")
src = pymupdf.open()
for k in range(5):
    flipkart_small(src, f"OD43895092036436910{k}")
stamps = [STAMP] * 5
stamps[1] = ("ORDER NOT FOUND", ["ID: OD438950920364369101", "Check the order in Charm.Studio", ""], server.RED)
out = pymupdf.open(stream=server.build_label_pdf(src, stamps, "bottom-right", 8), filetype="pdf")
check(out.page_count == 5 and all(abs(pg.rect.width - src[0].rect.width) < 1 for pg in out), "5 small labels -> 5 pages, label width kept")
check([pg.get_text().count("CUSTOMISATION") for pg in out] == [1, 0, 1, 1, 1] and out[1].get_text().count("ORDER NOT FOUND") == 1,
      "one box on each page")
check(all(len(pg.search_for("OD43895092036436910")) >= 1 for pg in out), "each page holds its own label")
first_box = text_rect(out[0], "CUSTOMISATION")
printed = text_rect(out[0], "Printed at")
check(printed and first_box and printed.y1 < first_box.y0 and first_box.y0 - printed.y1 < 30, "box sits just below its label (with a gap)")

print("Other layouts")
src = pymupdf.open()
p = src.new_page(width=338, height=562)
p.insert_text((20, 60), "Order No: 904018861570", fontsize=10)
barcode(p, 20, 380, 200, 60)
out = pymupdf.open(stream=server.build_label_pdf(src, [STAMP], "bottom-right", 8), filetype="pdf")
b = text_rect(out[0], "CUSTOMISATION")
check(out[0].rect.height == 562 and b and b.y0 > 440, "bigger courier label: box right under its content, page size kept")
src = pymupdf.open()
src.new_page(width=595, height=842).insert_text((50, 80), "Some other document 123456789012_1", fontsize=10)
out = pymupdf.open(stream=server.build_label_pdf(src, [STAMP], "bottom-right", 8), filetype="pdf")
b = text_rect(out[0], "CUSTOMISATION")
check(b and b.x0 > 300 and b.y0 > 600, "unknown A4 layout falls back to the chosen corner")
out = pymupdf.open(stream=server.build_label_pdf(src, [None], "bottom-right", 8), filetype="pdf")
check("CUSTOMISATION" not in out[0].get_text() and out.page_count == 1, "skipped pages stay, without a box")

print("Matching a label to a saved order")
saved = [{"id": "a", "order_id": "346654813867976704"}, {"id": "b", "order_id": "OD439161640237637100"},
         {"id": "c", "order_id": "346653638624478272_1"}, {"id": "d", "order_id": "346653638624478272"}]
m = server.match_orders(["346654813867976704_1"], saved)
check([o["id"] for o in m] == ["a"] and server.label_status(["346654813867976704_1"], m) == "matched",
      "label _1 matches an order saved without _1 (Meesho customers often leave it off)")
m = server.match_orders(["346653638624478272_1"], saved)
check([o["id"] for o in m] == ["c"], "an exact _1 match wins over the plain number")
m = server.match_orders(["346654813867976705_1"], saved)
check(m == [] and server.label_status(["346654813867976705_1"], m) == "not_found", "one wrong digit matches nobody")
check(server.match_orders(["346600000000000000_1"], saved) == [], "fewer than 8 shared digits: no match")
check(server.match_orders(["346654813867976704_2"], saved)[0]["id"] == "a", "_2 label of the same purchase order finds it too")
m = server.match_orders(["OD439161640237637101"], saved)
check(m == [], "Flipkart OD: one wrong digit matches nobody")

print("Bulk orders: one label per piece (_1, _2 ...), the names saved together")
B = "346654813867976777"
def plan(names, labels, **row):
    rows = [{"id": "x", "order_id": B, "product_name": names, "quantity": "", "charm": "", **row}]
    pages = [([f"{B}_{n}"], 1) for n in labels]
    got = server.plan_labels(pages, rows)
    return got, [server.label_order(p["matches"][0], d, p["piece"], p["pieces"], q) if p["matches"] else None for p, (d, q) in zip(got, pages)]
got, out = plan("Asha | Ravi | Meena", [3, 1, 2], quantity="3", charm="1 | 2 | 3")
check([o["product_name"] for o in out] == ["Meena", "Asha", "Ravi"] and all(p["status"] == "matched" for p in got), "each label gets its own name, in order")
check([o["charm"] for o in out] == ["3 (King)", "1 (Plane)", "2 (Queen)"] and all(o["quantity"] == "1" for o in out), "its own charm too, and one piece per label")
check([o["product_name"] for o in plan("Asha, Ravi", [1, 2])[1]] == ["Asha", "Ravi"], "names with commas")
got, out = plan("Asha | Ravi | Meena", [1, 2], quantity="3")
check(all(o["product_name"] == "Asha | Ravi | Meena" for o in out) and all(p["status"] == "needs_review" and p["check"] for p in got), "counts differ: all names, needs review")
got, out = plan("Asha | Ravi", [2, 3])
check(all(p["check"] for p in got) and out[0]["product_name"] == "Asha | Ravi", "label _1 missing: never guess which name is whose")
got, out = plan("Asha", [1, 2], quantity="2")
check([o["product_name"] for o in out] == ["Asha", "Asha"] and got[0]["status"] == "matched", "one name for all pieces: printed on each label")
got, out = plan("Asha | Ravi", [1], quantity="2")
check(got[0]["check"], "2 pieces saved but one label for one piece: needs review")
check(plan("Wallet: Asha | Keychain: Ravi", [1, 2])[1][0]["product_name"] == "Wallet: Asha | Keychain: Ravi", "a combo's items are never split")
got, out = plan("Asha | Ravi", [1, 2], order_id=B + "_1")
check([o and o["product_name"] for o in out] == ["Asha", "Ravi"], "saved as _1 with a name for every label: shared too")
got, out = plan("Asha", [1, 2], order_id=B + "_1")
check(got[0]["status"] == "matched" and got[1]["status"] == "not_found", "saved as _1 with one name: _2 stays not found")
two = [{"id": "p", "order_id": B + "_1", "product_name": "A, B"}, {"id": "q", "order_id": B + "_2", "product_name": "C"}]
got = server.plan_labels([([B + "_1"], 1), ([B + "_2"], 1)], two)
check([p["matches"][0]["id"] for p in got] == ["p", "q"] and not got[0]["piece"], "each label has its own saved order: unchanged")

print("Names follow the label's quantity: cut-off Order IDs, packs, too many names")
import engraving  # noqa: E402
import label_fit  # noqa: E402
import label_text  # noqa: E402
DIARY = "[set: diary] Personalized Name Leather Diary | Premium Customized Notebook"
DUO = "[set: passport cover] Lavender Engraved Passport Cover Duo | Customized Holder"
ONE = "[set: passport cover] Men & Women Travel Black Leather Wallet (4 Card Slots)"
TEN = [f"Name{i}" for i in range(1, 11)]


def txt(names, labels, title, saved=B, qty=1, **row):
    """The engraved names of each label, as the .txt file lists them."""
    rows = [{"id": "x", "order_id": saved, "product_name": " | ".join(names), "quantity": "", "charm": "", **row}]
    pages = [([f"{B}_{n}"], qty, title) for n in labels]
    out = []
    for p, (d, q, t) in zip(server.plan_labels(pages, rows), pages):
        o = server.label_order(p["matches"][0], d, p["piece"], p["pieces"], q, p["share"])
        out.append([x for _, ln in engraving.txt_blocks_for_page([o], t, q, d[0]) for x in ln if x])
    return out


for saved in (B, B[:12], B[:9], "Order #" + B[:12]):
    check(txt(TEN, range(1, 11), DIARY, saved, quantity="10") == [[x] for x in TEN], f"10 names, 10 labels, saved ID {saved}: one name on each")
lab = server.label_order({"order_id": B[:12], "product_name": "A | B", "charm": "1 | 2"}, [B + "_2"], 2, 2, 1)
check(lab["product_name"] == "B" and lab["charm"].startswith("2") and lab["quantity"] == "1", "a cut-off ID gets its own charm and the label's quantity", lab)
check(server.label_order({"order_id": "346654813999", "product_name": "A | B"}, [B + "_2"], 2, 2, 1)["product_name"] == "A | B", "another order chosen by hand is left alone")
check(txt(TEN[:4], [1, 2], DUO, quantity="1") == [TEN[:2], TEN[2:4]], "4 names, 2 labels of a pack of 2: two names each")
check(txt(TEN[:2], [1], DUO, quantity="2") == [TEN[:2]], "2 names, one pack of 2: both are used")
check(txt(TEN[:6], [1, 2], DIARY, qty=3) == [TEN[:3], TEN[3:6]], "6 names, 2 labels for 3 each")
got = engraving.txt_blocks_for_page(
    [{"order_id": "OD439161640237637100", "product_name": " | ".join(TEN), "quantity": "10"}], DIARY, 1, "")
names = [x for _, ln in got for x in ln if x]
check(names == ["Name1"] + [f"{x} (extra)" for x in TEN[1:]], "10 names, one label for 1 diary: 1 name, 9 marked (extra)", names)
got = engraving.txt_blocks_for_page([{"product_name": "Name1 | Name2"}], ONE, 1, "")
check([x for _, ln in got for x in ln if x] == ["Name1", "Name2 (extra)"], "'for Men & Women' is not a pack of 2", got)
check([label_fit.label_takes(t, 2) for t in (DIARY, DUO, ONE, "Keychain pack of 5", "[set: 2 metal keychain] Keychain", "[set: wallet, pen] Combo")] == [2, 4, 2, 10, 4, 2], "how many names a label takes")

print("Box: wraps and grows, nothing cut off")
many = " | ".join(f"Name Surname {i}" for i in range(1, 31))
long_stamp = server.order_stamp({"product_name": many, "notes": "please pack carefully " * 12 + "END", "quantity": "30"})
for make, oid in ((meesho_page, "346592266133259264_1"), (flipkart_small, "OD438950920364369100")):
    src = pymupdf.open()
    make(src, oid)
    t = " ".join(pymupdf.open(stream=server.build_label_pdf(src, [long_stamp], "bottom-right", 8), filetype="pdf")[0].get_text().split())
    check("Name Surname 1 " in t and "Name Surname 30" in t and "END" in t and "Qty: 30" in t, f"{make.__name__}: 30 names and a long note all print")
src = pymupdf.open()
meesho_page(src, "346592266133259264_1")
pg = pymupdf.open(stream=server.build_label_pdf(src, [server.order_stamp({"product_name": "Riya \U0001F618 \u0906\u0930\u0935"})], "bottom-right", 8), filetype="pdf")[0]
check("Devanagari" in {w for f in pg.get_fonts(True) for w in f[3].split()}, "Hindi prints in the box", pg.get_fonts(True))
pic = pg.get_pixmap(dpi=100)
yellow = sum(pic.pixel(x, y)[0] > 230 and 150 < pic.pixel(x, y)[1] < 220 and pic.pixel(x, y)[2] < 120 for x in range(pic.width // 3) for y in range(450, 620))
check(yellow > 20, "emojis print in colour", yellow)
import emojis  # noqa: E402
html = emojis.to_html("A 1 \U0001F468‍\U0001F469‍\U0001F467 \U0001F44D\U0001F3FD \U0001F1EE\U0001F1F3 ❤️ ©", 8)
check([m.split('"')[1] for m in html.split("<img ")[1:]] == ["1f468-200d-1f469-200d-1f467.svg", "1f44d-1f3fd.svg", "1f1ee-1f1f3.svg", "2764.svg"]
      and html.startswith("A 1 ") and html.endswith("©"), "families, skin tones and flags are one picture; plain text stays text", html)

print("A big PDF is made by a separate program, so the app keeps answering")
import asyncio  # noqa: E402
import time  # noqa: E402
src = pymupdf.open()
for k in range(30):
    meesho_page(src, f"3465922661332592{k:02d}_1")
job = (src.tobytes(), [STAMP] * 30, "bottom-right", 8, [], [], "a.txt")


async def freeze():
    gaps, last = [], time.perf_counter()
    t = asyncio.create_task(asyncio.to_thread(label_pdf.make_filled_pdf, *job))
    while not t.done():
        await asyncio.sleep(0.01)
        gaps.append(time.perf_counter() - last)
        last = time.perf_counter()
    return t.result(), max(gaps)
data, longest = asyncio.run(freeze())
check(len(pymupdf.open(stream=data, filetype="pdf")) == 30 and longest < 0.5, "other work keeps going while the labels are made", round(longest, 2))
for what, args, limit in (("a crash", (b"not a pdf", *job[1:]), 60), ("taking too long", job, 0.01)):
    try:
        label_pdf.make_filled_pdf(*args, timeout=limit)
        failed = False
    except label_pdf.PdfFailed:
        failed = True
    check(failed, f"{what} in the separate program is reported, not fatal")

print("Flipkart: the first number is the row; \"N QTY - \" before the SKU is the quantity, not part of the SKU")
import engraving  # noqa: E402
fk_cat = [{"marketplace": "flipkart", "sku": "Test-Diary-Pen", "title": "Test Diary with Pen", "items": "", "items_fixed": "", "products_fixed": ""}]
fk = "SKU ID | Description\nQTY\n1 20 QTY - Test-Diary-Pen | CELED 2026 A5 Diary Ruled 150\nPages\n20\nFMPP0000000000"
hit, _, q = label_text.label_listing(fk, fk_cat)
check(hit is fk_cat[0] and q == 20, "\"20 QTY - Test-Diary-Pen\" is the saved SKU, 20 of it", (hit, q))
check(label_text.label_sku(fk)[0] == "Test-Diary-Pen", "a new-SKU suggestion never keeps the QTY prefix", label_text.label_sku(fk))
fk3 = "SKU ID | Description\nQTY\n" + "".join(f"{r} Test-Diary-Pen | CELED 2026 A5 Diary\n1\n" for r in (1, 2, 3))
check(label_text.label_listing(fk3, fk_cat)[2] == 3, "3 rows of the same SKU are 3 sets, not row number 1")
fk_mix = "SKU ID | Description\nQTY\n1 Test-Diary-Pen | CELED Diary\n1\n2 Other-Pen | CELED Pen\n1"
check(label_text.label_listing(fk_mix, fk_cat)[2] == 1, "another SKU's row does not add to the quantity")

print("A crash still gives the browser an answer it can read")
from fastapi.testclient import TestClient  # noqa: E402


@server.app.get("/api/test-crash")
async def test_crash():
    raise RuntimeError("boom")
res = TestClient(server.app, raise_server_exceptions=False).get("/api/test-crash", headers={"Origin": server.CORS_ORIGINS[0]})
check(res.status_code == 500 and "detail" in res.json() and res.headers.get("access-control-allow-origin"), "500 with the CORS header", (res.status_code, dict(res.headers)))

print(f"\nALL {passed} CHECKS PASSED")
