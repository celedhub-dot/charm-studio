"""Names sent later next to the ones already saved: a short answer never takes the place of a longer list. No database, no
AI. Made-up names only.

    cd backend
    .venv/Scripts/python.exe tests/test_keep_names.py
"""
import os
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.update({"DATABASE_URL": "postgresql://nobody@localhost/none", "AUTH_SECRET": "x" * 48, "ANTHROPIC_API_KEY": ""})

from whole_app import server  # noqa: E402,F401
import asyncio  # noqa: E402
import ai  # noqa: E402
import order_form as F  # noqa: E402
import pieces  # noqa: E402
from bot.form import newest_forms  # noqa: E402
from bot import product  # noqa: E402
from bot.save_order import with_saved  # noqa: E402
from bot.details import next_to_saved, gives_details  # noqa: E402
from bot.form import _with_other_side, form_set_rows  # noqa: E402
from bot.keep_names import (  # noqa: E402
    WHICH_ONE, fill_charms, grown_list, join_charms, join_names, longer_list, moved_charms, named_charms, numbered, on_rows, pieces_of,
    row_items, which_one,
)

passed = 0
TEN = "Asha | Ravi | Meena | Kabir | Zoya | Tarun | Neha | Veer | Tina | Omkar"
SIX = "Asha | Ravi | Meena | Kabir | Zoya | Tarun"


def two(back, front="Sunrise Residency"):
    return f"Front: {front}, Back: {back}"


def check(got, want, label):
    global passed
    if got != want:
        raise AssertionError(f"FAILED: {label}\n  got  {got!r}\n  want {want!r}")
    passed += 1
    print(f"  ok  {label}")


print("One name of ten is corrected")
check(join_names(TEN, "Ravi Kumar", "Ravi ko Ravi Kumar kar do"), TEN.replace("Ravi", "Ravi Kumar"), "only that name changes")
check(join_names(TEN, "Rohan", "please change Ravi to Rohan"), TEN.replace("Ravi", "Rohan"), "the name they want changed is in their message")
check(join_names(TEN, "2: Rohan"), TEN.replace("Ravi", "Rohan"), "by its number")
check(join_names(TEN, "2: Rohan | 9: Tina Rao"), TEN.replace("Ravi", "Rohan").replace("Tina", "Tina Rao"), "two of them by number")
check(join_names(TEN, "Meenaa", "spelling galat hai, Meenaa"), TEN.replace("Meena", "Meenaa"), "a corrected spelling")
check(join_names(TEN, "Rohan", "change the name to Rohan"), None, "which name to change isn't said: nothing is written over")
check(join_names(TEN.replace("Ravi", "Rohan"), "Farhan", "change one name to Farhan"), None, "another name that only looks a little alike is not a corrected spelling")
check(join_names(TEN, "12: Rohan", pieces=10), None, "a number beyond the order")
check(join_names(TEN, "Asha | Ravi", "Asha and Ravi are correct"), TEN, "two names we have: all ten stay")
check(join_names(TEN, "Asha | Ravi", "only Asha and Ravi please"), "Asha | Ravi", "fewer names when they say only")
check(join_names(TEN, "Happy Home", "same name on all: Happy Home"), "Happy Home", "one name for all when they say so")
check(join_names(TEN, TEN.replace("Zoya", "Ziya")), TEN.replace("Zoya", "Ziya"), "the full list again, one name corrected")

print("The missing names come later")
check(join_names(SIX, "Neha | Veer | Tina | Omkar", "Neha Veer Tina Omkar", 10), TEN, "four names for the four empty pieces")
check(join_names(SIX, "Neha", "Neha", 10), SIX + " | Neha", "one more name")
check(join_names(SIX, "8: Veer", pieces=10), SIX + " | - | Veer", "the eighth name stays the eighth")
check(join_names(SIX + " | - | Veer", "Neha", "Neha", 10), SIX + " | Neha | Veer", "and the open place is filled")
check(join_names(SIX, TEN, "", 10), TEN, "the whole list again")
check(join_names(SIX, "Neha", "Neha"), None, "how many pieces isn't known: not guessed")
check(join_names(SIX, "Neha", "Neha", more=True), SIX + " | Neha", "names sent one after another before the order is complete")
check(join_names("Asha | Ravi", "Meena | Kabir", "Meena Kabir", 4), "Asha | Ravi | Meena | Kabir", "two and two for four pieces")
check(join_names("Asha | Ravi", "Meena | Kabir", "Meena Kabir"), "Meena | Kabir", "two new names for two pieces")
check(join_names("Asha | Ravi", "Meena | Kabir", "Meena Kabir", more=True), "Asha | Ravi | Meena | Kabir", "two and two before the order is complete")
check(join_names("Asha | Ravi", "Meena | Kabir", "sorry, change to Meena Kabir", more=True), "Meena | Kabir", "unless they correct them")
check(join_names("Asha", "Ravi", "Ravi", 2, more=True), "Asha | Ravi", "the second name of two")
check(join_names("Asha", "Ravi", "Ravi", more=True), "Ravi", "one name, one new name, one piece: as before")
check(join_names("", "1: Asha | 2: Ravi"), "Asha | Ravi", "a first list with numbers")
check(join_names("Asha", "Ravi", "Ravi"), "Ravi", "one name, one new name: as before")

print("Front and back")
SIDES = " | ".join(two(n) for n in SIX.split(" | "))
check(join_names(SIDES, "Neha | Veer", "Neha Veer", 10), SIDES + " | " + two("Neha") + " | " + two("Veer"), "back names get the front all pieces have")
check(join_names(SIDES, "2: Rohan"), SIDES.replace("Ravi", "Rohan"), "a corrected back name keeps its front")
check(join_names(SIDES, "2: Front: Moon Villa"), SIDES.replace(two("Ravi"), two("Ravi", "Moon Villa")), "a corrected front keeps its back")
check(join_names(SIDES, " | ".join(f"{n} Rao" for n in SIX.split(" | "))), " | ".join(two(f"{n} Rao") for n in SIX.split(" | ")), "all back names again: the front stays")
check(join_names(two("Asha", "Home"), "Back: Ravi"), two("Ravi", "Home"), "one piece, only its back side changes")
check(join_names("Home", "Back: Ravi"), two("Ravi", "Home"), "a back side added to one name")

print("A combo's items")
check(join_names("Wallet: Asha | Pen: Ravi", "Pen: Dev", "pen pe Dev"), "Wallet: Asha | Pen: Dev", "only the pen's name changes")
check(join_names("Wallet: Asha", "Pen: Dev"), "Wallet: Asha | Pen: Dev", "the pen's name is added")
check(join_names("Wallet: Asha", "Dev", "Dev", items=["wallet", "pen"]), "Wallet: Asha | Pen: Dev", "the item that had no name yet")
check(join_names("Wallet: Asha", "Dev", "Dev", items=["wallet", "pen", "diary"]), None, "two items without a name: not guessed")
check(join_names("Diary: Asha | Pen: Asha | Diary: Ravi | Pen: Ravi", "Diary: Ravi Rao", "Ravi Rao"),
      "Diary: Asha | Pen: Asha | Diary: Ravi Rao | Pen: Ravi", "the second set's diary")

print("The chat is read again")
check(longer_list(SIX, TEN), TEN, "names that came later are added")
check(longer_list("Asha", "Asha | Ravi | Meena"), "Asha | Ravi | Meena", "also after one name")
check(longer_list(TEN, SIX), TEN, "a shorter reading changes nothing")
check(longer_list(SIX, "Rohan | " + TEN), "Rohan | " + TEN, "a list holding every saved name in its order")
check(longer_list(SIX, TEN.replace("Zoya", "Ziya")), SIX, "another spelling of a saved name: a person decides, nothing is written over")
check(longer_list("Asha | - | Meena", "Asha | Ravi | Meena"), "Asha | Ravi | Meena", "an open place is filled")
check(longer_list("Asha", "Ravi"), "Asha", "one other name: the saved one stays")
check(moved_charms("Asha | Ravi", "5 | 44", "Asha | Ravi | Meena"), "5 | 44 | -", "the charms stay with their names")
check(moved_charms("Asha | Ravi", "5", "Asha | Ravi | Meena"), "5", "one charm for all stays")

print("The numbered list for the AI")
check(numbered("Asha | Ravi", 3), "1: Asha | 2: Ravi | 3: -", "with the pieces that have no name yet")
check(numbered("Asha"), "", "nothing for one piece")
def bare(value):
    """Charms without the names our chart adds to them: "5 (Infinite love)" -> "5"."""
    return value and re.sub(r" \([^)]*\)", "", value)


cj = lambda *a, **k: bare(join_charms(*a, **k))  # noqa: E731
cf = lambda *a: bare(fill_charms(*a))  # noqa: E731
print("One charm per name")
check(cj("Asha | Ravi", "5 | 7", "Ravi: 44"), "5 | 44", "a charm with its name")
check(cj("Asha | Ravi", "5 | 7", "2: 44"), "5 | 44", "a charm with its number")
check(cj("Asha | Ravi", "5", "2: 44"), "5 | 44", "one charm for all, then one piece changes: the other keeps its own")
check(cj("Asha | Ravi", "5 | -", "44"), "5 | 44", "the one that was missing")
check(cj("Asha | Ravi", "5 | 7", "44"), None, "a bare charm and two different ones saved: not guessed")
check(cj("Asha | Ravi", "5 | 7", "44", "same charm for all 44"), "44", "one for all when they say so")
check(cj("Asha | Ravi", "5 | 7", "1 | 2"), "1 | 2", "a charm for every name")
check(cj("Asha | Ravi", "5 | 7", "3: 44"), None, "a number beyond the list")
check(cj("Wallet: Asha | Passport cover: Ravi", "Wallet: 5", "46", "46", ["wallet", "passport cover"]), "Wallet: 5 | Passport cover: 46", "a combo: the item that had no charm yet")
check(cj("Asha", "5", "44"), "44", "one piece: as before")
check(join_charms("Asha | Ravi", "Blue | Red", "Ravi: Black", charm=False), "Blue | Black", "one piece's colour changes")
check(join_charms("Asha | Ravi", "Asha: Black", "Ravi: Brown", charm=False), "Black | Brown", "the second one's colour in a later message")
check(join_charms("Asha | Ravi", "Blue | Red", "Black", charm=False), None, "a colour for one of two pieces: not guessed")
check(named_charms("Asha | Ravi", "5 | 44"), "Asha: 5 | Ravi: 44", "each charm with its name")
check(cf("Asha | Ravi | Meena", "5 | 44 | -", "Ravi | Meena", "9 | 12"), "5 | 44 | 12", "the chat read again fills only the open place")
check(cf("Asha | Ravi", "5 | 44", "Asha | Ravi", "1 | 2"), "5 | 44", "saved charms stay")

print("A combo saved one row per item")
ROWS = [{"product_name": "Asha", "notes": "Item: Wallet"}, {"product_name": "Ravi", "notes": "Item: Pen"}]
KINDS = row_items(ROWS)
check(len(KINDS), 2, "each row is one item")
check(row_items(ROWS[:1]), [], "one row isn't a combo")
check(on_rows(KINDS, ["Asha", "Ravi"], "Pen: Dev", "pen pe Dev"), (["Asha", "Dev"], ""), "only the pen's row changes")
check(on_rows(KINDS, ["Asha", "Ravi"], "Dev", "change Asha to Dev"), (["Dev", "Ravi"], ""), "the row whose name is in the message")
check(on_rows(KINDS, ["Asha", "Ravi"], "Dev", "Dev"), None, "which item isn't said: nothing is written over")
check(on_rows(KINDS, ["", "Ravi"], "Wallet: Asha"), (["Asha", "Ravi"], ""), "an empty row is filled")


def order(**kw):
    return {"id": "r1", "order_id": "111", "product_name": "", "charm": "", "quantity": "", "notes": "", "colour": "", "caption": "", **kw}


print("How many pieces, and the question which one")
check(pieces_of(order(quantity="10")), 10, "the quantity the customer gave")
check(pieces_of(order(quantity="2"), {"order_id": "111", "entries": [{"row": "r1", "of": 4}]}), 4, "the label's number of pieces comes first")
check(pieces_of(order(quantity="")), 0, "not known")
ask = lambda names, **new: asyncio.run(which_one(names, new, "English"))  # noqa: E731
check(ask("Asha | -", product_name="Rohan"), WHICH_ONE + "\n2 - Rohan\n\n1. Asha\n2. ?", "the saved list with its numbers")
check(ask("Asha | Ravi", product_name="Rohan", charm="12", colour="Black").splitlines()[1], "2 - Rohan, charm 12, Black", "one question for all that isn't clear")
check(ask("Wallet: Asha | Pen: Ravi", product_name="Rohan").splitlines()[1], "Pen: Rohan", "a combo: by its item")
check(ask("Asha | Ravi"), "", "all clear: no question")

print("Details for an order that is saved already")
new = {"product_name": "Rohan", "notes": "gift wrap"}
grown = next_to_saved(order(product_name="Asha | Ravi", charm="5 | 7", notes="red box"), new, ("product_name", "notes"))
check(new["notes"], "red box; gift wrap; Check name: Rohan", "a name that can't be placed goes in the notes, and the old note stays")
check("product_name" in new, False, "and the saved names stay")
new = {"product_name": "2: Rohan"}
next_to_saved(order(product_name="Asha | Ravi", charm="5 | 7"), new, ("product_name",))
check({k: bare(v) for k, v in new.items()}, {"product_name": "Asha | Rohan"}, "one name by its number")
new = {"product_name": "Asha | Ravi | Meena", "charm": "5 | 7 | 9"}
grown = next_to_saved(order(product_name="Asha | Ravi", charm="5 | 7"), new, ())
check(({k: bare(v) for k, v in new.items()}, sorted(grown)), ({"product_name": "Asha | Ravi | Meena", "charm": "5 | 7 | 9"}, ["charm", "product_name"]), "a longer list with its charms")
check(grown_list(order(product_name="Asha"), "Asha | Ravi"), "Asha", "one piece: a second name is an extra, not a piece")
check(grown_list(order(product_name="Asha", quantity="2"), "Asha | Ravi"), "Asha | Ravi", "two pieces: the second name is saved")
check(grown_list(order(product_name="Asha | Ravi", extra_names="Meena"), "Asha | Ravi | Meena"), "Asha | Ravi", "a paid extra name is never one more piece")
new = {"product_name": "Rohan"}
check((next_to_saved(order(product_name="Asha | Ravi"), new, ()), new), ([], {"product_name": "Rohan"}), "another name without a correction: not written over")

print("The AI's answer about a chat")
one = lambda oid, name, charm="": {"order_id": oid, "product_name": name, "charm": charm}  # noqa: E731
check(ai._one_per_order([one("111", "Asha", "5"), one("111", "Ravi", "44")]), [one("111", "Asha | Ravi", "5 | 44")], "a row for each piece is one list")
check(ai._one_per_order([one("111", "Asha"), one("222", "Ravi")]), [one("111", "Asha"), one("222", "Ravi")], "two orders stay two")
check(ai._clean_row({"order_id": "123456789012", "product_name": ["Asha", "Ravi"]})["product_name"], "Asha | Ravi", "names given as a list")

def cut(text):
    try:
        return ai.whole_answer(text) and False
    except RuntimeError:
        return True


check([cut('[{"product_name": "Asha"}, {"product_na'), cut('[{"product_name": "Asha"}, {"product_name": "Ravi"}'), cut('[{"product_name": "Ash')], [True] * 3, "an answer cut off half way is never read as if it were all")
check([cut("[]"), cut('[{"product_name": "Asha"}]'), cut("```json\n[]\n```"), cut("No orders."), cut('{"orders": []}')], [False] * 5, "a whole answer is")

print("The form, filled with what is saved")
p = F.prefill("1", "Asha | - | Meena", "5 | - | 9")
check([p["a_name"], p["a_s2_name"], p["a_s3_name"], p["a_s3_charm"]], ["Asha", "", "Meena", "9"], "a name not given yet is an empty box, the others keep their place")
p = F.prefill("1", "Front: Asha, Back: Ravi", "")
check([p["a_name"], p["a_back"]], ["Asha", "Ravi"], "both sides of a keychain in their boxes")
p = F.prefill("1", "Wallet: Asha | Passport cover: Ravi", "Passport cover: 46 | Wallet: 5")
check([p["a_charm"], p["b_charm"]], ["5", "46"], "each charm in its own item's box")
p = F.prefill("1", "Asha | Ravi", "46 (Red heart), 52 (Om) | 5")
check(p["a_charm"], "46, 52", "two charms of one name are never cut")
check(F.prefill("1", "Asha | Ravi", "7")["a_charm"], "7", "one charm for all names is shown")

print("A waiting order that holds something already")
row = {"product_name": "Asha | Ravi", "charm": "5 | 9", "notes": "Item: Wallet; gift wrap; Check charm: 88", "colour": "Black", "caption": "", "quantity": "2"}
done = with_saved(row, {"product_name": "Om", "charm": "7", "notes": "Item: Pen; pack nicely", "colour": "", "caption": ""}, True)
check((done["product_name"], done["charm"], done["colour"]), ("Asha | Ravi", "5 | 9", "Black"), "one name for a row with two: neither is wiped")
check(done["notes"], "gift wrap; Item: Pen; pack nicely; Check name: Om; Check charm: 7", "the old note stays, what is unclear is told to staff")
done = with_saved({**row, "product_name": "", "charm": ""}, {"product_name": "Om", "charm": "7", "notes": "Gift wrap", "colour": "Tan", "caption": "Hi"}, True)
check((done["product_name"], done["charm"], done["notes"], done["colour"]), ("Om", "7", "Item: Wallet; Gift wrap", "Tan"), "an empty row is filled in, a note isn't doubled")
done = with_saved(row, {"product_name": "Om | Dev", "charm": "1 | 2", "notes": "", "colour": ""}, False)
check((done["product_name"], done["charm"]), ("Om | Dev", "1 | 2"), "the form gives every name")

print("Names that look alike")
check(pieces.piece_charms("Ankit | Ankita", "Ankita: 11 | Ankit: 44"), "44 (Bow) | 11 (Small camera)", "Ankit and Ankita keep their own charm")
check(pieces.piece_charms("राम | रमा", "रमा: 11 | राम: 44"), "44 (Bow) | 11 (Small camera)", "also in Hindi")
check(pieces.keep_emojis("Asha | Ravi | Meena", "Asha ❤️\nRavi\nMeena"), "Asha ❤️ | Ravi | Meena", "an emoji stays with its own name")

print("The box for more than 10 sets")
more = lambda raw, sets=12, sig=(1, 1, ""): F._more_lines(raw, sets, sig)  # noqa: E731
check(more("Ravi, 5\nMeena"), {2: ("Ravi", "5"), 3: ("Meena", "")}, "one line a set, as before")
check(more("2. Ravi, 5\n4. Dev - 7\n5. Virat 18"), {2: ("Ravi", "5"), 4: ("Dev", "7"), 5: ("Virat 18", "")}, "their own numbers")
check(more("Set 2: Ravi, charm 5 (Infinite love)"), {2: ("Ravi", "5")}, "our own line sent back")
check(more("1. Asha\n2. Ravi\n3. Meena", 4), {2: ("Asha", ""), 3: ("Ravi", ""), 4: ("Meena", "")}, "1 to 3 for sets 2 to 4")
check(more("1. Asha\n2. Ravi\n3. Meena", 3), {2: ("Ravi", ""), 3: ("Meena", "")}, "1 to 3 for three sets: the first is Set 1")
check(more("Ravi, Meena, Dev", 4), {2: ("Ravi", ""), 3: ("Meena", ""), 4: ("Dev", "")}, "all names on one line")
check(more("Flat 12, Rose Villa", 12, (1, 0, "")), {2: ("Flat 12, Rose Villa", "")}, "an item without a charm: numbers belong to the name")
check(more("${form.more}"), {}, "a box the customer never opened")

print("Fewer names than the order has")
combo = "Wallet: Asha | Pen: Ravi | Diary: Anu"
check(join_names(combo, "asha | ravi", "Asha aur Ravi"), combo, "two names of a combo of three: the third stays")
check(join_names(combo, "Asha | Dev", "Asha, Dev"), None, "a new name among them: asked")
check(join_names("Asha | Ravi", "Om", "same as before"), None, "'same as before' is not 'the same on all'")
check(join_names("Asha | Ravi", "Om", "same name on both"), "Om", "this is")
for said in ("name Om, that's all", "Om. All ok", "Om, sab theek hai", "Om, सब ठीक है"):
    check(join_names("Asha | Ravi", "Om", said), None, f"{said}: not a name for all pieces")
for said in ("Om on all", "all products name Om", "sab pe Om", "सब पर Om"):
    check(join_names("Asha | Ravi", "Om", said), "Om", f"{said}: a name for all pieces")
done = with_saved(row, {"product_name": "", "charm": "", "notes": "Names given for 2 orders: Om", "colour": ""}, True)
check(done["product_name"], "Asha | Ravi", "several screenshots at once: a saved name stays")

print("A form sent twice in one pause")
form = "Order form\nOrder ID: 360000000000000801\nWallet - Name: {}, Charm: 12"
check(newest_forms([form.format("Ravi"), "sorry", form.format("Ravii")]), ["sorry", form.format("Ravii")], "only the corrected one counts")
other = [form.format("Ravi"), form.format("Dev").replace("801", "802"), form.format("Om").replace("Wallet", "Diary")]
check(newest_forms(other), other, "a form for another order or another item stays")

print("A combo's lines")
lines = product.item_answers
check(lines("Wallet - Asha, charm 5\nDiary - Ravi charm 7"), [("wallet", "name", "Asha"), ("wallet", "charm", "5"), ("diary", "name", "Ravi"), ("diary", "charm", "7")], "name and charm on one line")
check(lines("Wallet - Asha\nDiary - Ravi\nPen - Dev\ncharm 5"), [("wallet", "name", "Asha"), ("diary", "name", "Ravi"), ("pen", "name", "Dev")], "a charm after all the items isn't only the last one's")
check(product.item_answer_text("Wallet - Asha\nPen - Dev\ncharm 5"), "charm 5", "and is still read, for all of them")
check(lines("Wallet pr Asha\n5\nKeychain pr Ravi\n3")[2:], [("keychain", "name", "Ravi"), ("keychain", "charm", "3")], "also under an item that seldom takes one")
check(lines("Wallet pe Asha\n5\nDiary pe Ravi\n7"), [("wallet", "name", "Asha"), ("wallet", "charm", "5"), ("diary", "name", "Ravi"), ("diary", "charm", "7")], "a charm under each item")
check(lines("Passport cover - Ravi\nPassport cover 7"), [("passport cover", "name", "Ravi"), ("passport cover", "charm", "7")], "an item of two words")
check(lines("wallet black chahiye\npen bhi same naam\nwallet pe sirf 12 charm lagana"), [("pen", "name", "bhi same naam")], "a wish is not a name")
check(lines("Wallet pr 47\nPurse pr 100NU SAINI\nWallet 100NU Arti")[1:], [("purse", "name", "100NU SAINI"), ("wallet", "name", "100NU Arti")], "as before")
check([gives_details(x) for x in ("Asha\n5\nKab tak milega?", "Name Asha, delivery kab?", "1. Asha\n2. Ravi", "kab tak aayega?", "Hi")], [True, True, True, False, False], "a question with details in it")

print("The form, sent back")
FORM = "Order form\nQuantity: 3\nOrder ID: 1\nWallet - Name: Asha, Charm: 5\nSet 2: Wallet - Name: same as Set 1, Charm: same as Set 1\nSet 3: Wallet - Name: Meena, Charm: 9"
got = form_set_rows(FORM, [order(product_name="Asha | - | Meena", charm="5 | - | 9")])
check(got[0]["product_name"], "Asha | - | Meena", "an open place stays open, it doesn't get the first name")
got = form_set_rows(FORM, [])
check(got[0]["product_name"], "Asha | Asha | Meena", "a new order: a blank box is Set 1's, as before")
check(_with_other_side("Neha", "Back", two("Ravi", "Sunrise Residency Tower")), two("Neha", "Sunrise Residency Tower"), "one side changed, the other had no room in the form")
check(_with_other_side("", "", "Asha"), "Asha", "an empty box keeps the saved name")
check(_with_other_side("Neha", "", "Asha"), "Neha", "a new name")

print(f"\nALL {passed} CHECKS PASSED")
