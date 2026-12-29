"""Names sent later next to the ones already saved: a short answer never takes the place of a longer list. No database, no
AI. Made-up names only.

    cd backend
    .venv/Scripts/python.exe tests/test_keep_names.py
"""
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.update({"DATABASE_URL": "postgresql://nobody@localhost/none", "AUTH_SECRET": "x" * 48, "ANTHROPIC_API_KEY": ""})

from whole_app import server  # noqa: E402,F401
from bot.keep_names import join_names, longer_list, moved_charms, numbered  # noqa: E402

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
check(join_names("Diary: Asha | Pen: Asha | Diary: Ravi | Pen: Ravi", "Diary: Ravi Rao", "Ravi Rao"),
      "Diary: Asha | Pen: Asha | Diary: Ravi Rao | Pen: Ravi", "the second set's diary")

print("The chat is read again")
check(longer_list(SIX, TEN), TEN, "names that came later are added")
check(longer_list("Asha", "Asha | Ravi | Meena"), "Asha | Ravi | Meena", "also after one name")
check(longer_list(TEN, SIX), TEN, "a shorter reading changes nothing")
check(longer_list(SIX, "Rohan | " + TEN), SIX + "" if False else "Rohan | " + TEN, "a list holding every saved name in its order")
check(longer_list(SIX, TEN.replace("Zoya", "Ziya")), SIX, "another spelling of a saved name: a person decides, nothing is written over")
check(longer_list("Asha | - | Meena", "Asha | Ravi | Meena"), "Asha | Ravi | Meena", "an open place is filled")
check(longer_list("Asha", "Ravi"), "Asha", "one other name: the saved one stays")
check(moved_charms("Asha | Ravi", "5 | 44", "Asha | Ravi | Meena"), "5 | 44 | -", "the charms stay with their names")
check(moved_charms("Asha | Ravi", "5", "Asha | Ravi | Meena"), "5", "one charm for all stays")

print("The numbered list for the AI")
check(numbered("Asha | Ravi", 3), "1: Asha | 2: Ravi | 3: -", "with the pieces that have no name yet")
check(numbered("Asha"), "", "nothing for one piece")
print(f"\nALL {passed} CHECKS PASSED")
