"""A box of pieces of one kind (Pencil Y1: 10 pencils) and the names in it. Rule (owner, 31 Dec 2026): one name is free and
goes on every pencil of the box; a different name on some of them is an extra name (Rs 20 each), with its number of pencils.

An order keeps the number with the name: "Asha (3 pencils) | Ravi (4 pencils) | Dev (3 pencils)". A name that was paid for
before more names were added says so: "Ravi (4 pencils, paid)"."""
from __future__ import annotations

import math
import re
from typing import Dict, List, Tuple

PIECES: Dict[str, int] = {}  # item -> pieces in one box, from the BOT Rule's categories (core.apply_bot_rule)
MOST_NAMES = 5  # the order form's most names in one box
NAMES_EACH = " + "  # one box's names in one text, for the form: "Asha (3 pencils) + Ravi (7 pencils)"

_UNIT = r"(?:pencils?|pensils?|pcs?|pieces?)"
_COUNT = re.compile(rf"^(.*?)\s*\(\s*(?:all\s+)?(\d{{1,3}})\s*{_UNIT}\s*(,\s*paid)?\s*\)\s*$", re.I | re.S)
_AFTER = re.compile(rf"^(.*?\w.*?)(?:\s*[-:,=x*]\s*|\s+)(\d{{1,3}})\s*{_UNIT}\s*$", re.I | re.S)  # "Asha - 5 pencils", "Asha 5 pcs"
_BEFORE = re.compile(rf"^(\d{{1,3}})\s*{_UNIT}\s*(?:[-:,=]|for|of|with|on|par|pe|pr|me|mein|name)?\s+(.*\w.*)$", re.I | re.S)  # "5 pencil Asha"


def pieces_in(item: str) -> int:
    """How many pieces one box of this item has; 0 for an item that isn't a box."""
    return PIECES.get(item, 0) if item else 0


def word(n: int = 2) -> str:
    return "pencil" if n == 1 else "pencils"


def split(name: str) -> Tuple[str, int]:
    """"Ravi (4 pencils)" -> ("Ravi", 4); a name without a number -> (name, 0)."""
    m = _COUNT.match(name or "")
    return (m.group(1).strip(), int(m.group(2))) if m and m.group(1).strip() else ((name or "").strip(), 0)


def paid(name: str) -> bool:
    m = _COUNT.match(name or "")
    return bool(m and m.group(3))


def write(name: str, n: int, is_paid: bool = False) -> str:
    return f"{name} ({n} {word(n)}{', paid' if is_paid else ''})" if n else name


def tidy(name: str) -> str:
    """The number of pencils written one way: "Asha - 5 pencils", "5 pencil Asha", "Asha (5 PCS)" -> "Asha (5 pencils)"."""
    name = " ".join((name or "").split())
    m = _COUNT.match(name)
    if m and m.group(1).strip():
        return write(m.group(1).strip(), int(m.group(2)), bool(m.group(3)))
    m = _AFTER.match(name)
    if m:
        return write(m.group(1).strip(" -:,="), int(m.group(2)))
    m = _BEFORE.match(name)
    return write(m.group(2).strip(), int(m.group(1))) if m else name


def counted(names: List[str]) -> bool:
    """The customer said how many pencils a name is for."""
    return any(split(x)[1] for x in names)


def size_for(names: List[str]) -> int:
    """The box size of names that come with a number of pencils, when the item itself isn't known; 0: no number given."""
    if not PIECES or not any(split(x)[1] and re.search(r"pencil", x, re.I) for x in names):
        return 0
    return next(iter(PIECES.values()))


def names_in(value: str) -> List[str]:
    """The separate names of an order row; a place without a name yet ("-") is none."""
    return [x.strip() for x in re.split(r"[|\n]", value or "") if x.strip(" -")]


def tidy_all(value: str, box: bool = False) -> str:
    """tidy() for a whole list, when it is for a box of pencils (box) or says pencils itself. Anything else stays."""
    if not PIECES or not value or not (box or re.search(r"\d\s*pen[cs]il", value, re.I)):
        return value
    names = [tidy(x) for x in re.split(r"[|\n]", value) if x.strip()]
    if len(names) == 1:  # "Asha 5 pencils, Ravi 5 pencils" or "Asha, Ravi 5 pencils"
        each = [tidy(x) for x in re.split(r"\s*(?:[,;&+]|\band\b|\baur\b)\s*", value) if x.strip()]
        names = each if len(each) > 1 and counted(each[1:2]) and all(split(x)[1] for x in each[1:]) else names
    return " | ".join(names)


def keep_number(was: str, now: str) -> str:
    """A corrected name goes on the same pencils: "Ravi (4 pencils)" -> "Kabir (4 pencils)"."""
    return write(now, split(was)[1], paid(was)) if split(was)[1] and now and not split(now)[1] else now


def together(old: List[str], got: List[str]) -> List[str]:
    """The names of one box after the customer sent some of them with their numbers: a name we have gets its new number, a new
    one is added, and the box's own name goes on the pencils that are left. A list for the whole box takes its place."""
    size = size_for(old + got)
    at = lambda x, many: next((k for k, y in enumerate(many) if same(x, y)), None)  # noqa: E731
    known = [keep_number(old[k], x) if (k := at(x, old)) is not None else x for x in got]
    if all(at(x, got) is not None for x in old) or sum(split(x)[1] for x in got) >= size:
        return known
    out = list(old)
    for x in known:
        if (k := at(x, out)) is None:
            out.append(x)
        else:
            out[k] = x
    return out if at(out[0], got) is not None else [split(out[0])[0], *out[1:]]


def told(value: str, waiting: str = "") -> str:
    """An order's names as the customer is told them, one a line: "Ravi - 4 pencils (extra)". Other names stay as they are."""
    names, due = names_in(value), names_in(waiting)
    if not size_for(names) or ":" in value or NAMES_EACH in value:
        return value
    return "\n" + "\n".join(split(x)[0] + (f" - {split(x)[1]} {word(split(x)[1])}" if split(x)[1] else "") + " (extra)" * (x in due) for x in names)


def same(a: str, b: str) -> bool:
    plain = lambda x: re.sub(r"[\W_]+", "", split(x)[0]).casefold() or split(x)[0]  # noqa: E731
    return plain(a) == plain(b)


def without_twins(names: List[str]) -> List[str]:
    """A name written twice for one box is one name, with its pencils together."""
    out: List[str] = []
    for x in names:
        at = next((k for k, y in enumerate(out) if same(x, y)), None)
        if at is None:
            out.append(x)
        elif split(x)[1] and split(out[at])[1]:
            out[at] = write(split(out[at])[0], split(out[at])[1] + split(x)[1], paid(out[at]) and paid(x))
    return out


def boxes_for(names: List[str], size: int, quantity: str = "") -> int:
    """How many boxes an order has before its label is known: as said ("2"), else what the pencils add up to. "10" for a
    box of 10 is the number of pencils."""
    said = int(quantity) if str(quantity or "").strip().isdigit() else 0
    if 0 < said < size:
        return said
    return max(1, math.ceil(sum(split(x)[1] for x in names) / size))


def grouped(names: List[str], n: int, size: int) -> List[List[str]]:
    """The names box by box, in the order given, for at most n boxes. A name without a number is the next box's; one with a
    number goes in the open box while it has pencils left (the box's first name keeps at least one). Names beyond the last
    box are in it."""
    names, out = [x for x in names if x.strip(" -")], []
    if not counted(names):  # one name a box
        out = [[x] for x in names[:n]]
        for x in names[n:]:
            out[-1].append(x)
        return [without_twins(b) for b in out]
    for x in names:
        k = split(x)[1]
        used = sum(max(1, split(y)[1]) for y in out[-1]) if out else 0
        whole = k // size if k and k % size == 0 else 0
        if whole and len(out) + whole <= n:
            out += [[write(split(x)[0], size)] for _ in range(whole)]
        elif out and (len(out) >= n or k and used + k <= size):
            out[-1].append(x)
        else:
            out.append([x])
    return [without_twins(b) for b in out]


def boxes(names: List[str], n: int, size: int) -> List[List[str]]:
    """The names of each of n boxes. Fewer names than boxes: shared out evenly (one name for 3 boxes: all 3), else [] for a
    box without a name."""
    n = max(1, n)
    out = grouped(names, n, size)
    if len(out) == 1 and counted(out[0]) and not split(out[0][0])[1]:  # "4 with Ravi, the rest Asha": the other boxes too
        out += [out[0][:1] for _ in range(n - 1)]
    elif out and n % len(out) == 0 and (len(out) == 1 or not counted(names)):
        out = [b for b in out for _ in range(n // len(out))]
    return out + [[] for _ in range(n - len(out))]


def shares(names: List[str], size: int) -> Tuple[List[Tuple[str, int]], bool]:
    """How many pencils of one box each name is on, and whether the numbers fit the box. The first name goes on all the
    pencils that are left; names without a number share them equally (the first ones get one more)."""
    given = [split(x) for x in without_twins(names)]
    if len(given) == 1:
        return [(given[0][0], size)], given[0][1] in (0, size)
    open_ = [k for k, (_, n) in enumerate(given) if not n]
    left, fits = size - sum(n for _, n in given), True
    if not open_:
        if left:  # the customer's numbers don't add up to the box
            given[0] = (given[0][0], 0)
            open_, left, fits = [0], size - sum(n for _, n in given), False
        else:
            return given, True
    if left < len(open_):
        left, fits = len(open_), False  # nothing left for them: one each, and the team checks
    each, more = divmod(left, len(open_))
    got = {k: each + (1 if at < more else 0) for at, k in enumerate(open_)}
    return [(name, n or got[k]) for k, (name, n) in enumerate(given)], fits


def as_given(names: List[str], size: int) -> List[str]:
    """One box's names, each with its pencils: ["Asha (3 pencils)", "Ravi (7 pencils)"]; a single name stays as it is."""
    names = without_twins(names)
    if len(names) < 2:
        return [split(x)[0] for x in names]
    return [write(name, n, paid(x)) for (name, n), x in zip(shares(names, size)[0], names)]


def dropped(names: List[str], gone: List[str], size: int, quantity: str = "") -> List[str]:
    """The names without the unpaid extra ones that were dropped: the box's own name is on all the pencils left again."""
    out: List[str] = []
    left = list(gone)
    for box in reversed(grouped(names, boxes_for(names, size, quantity), size)):
        stay: List[str] = []
        for x in reversed(box):
            if x in left:
                left.remove(x)
            else:
                stay.insert(0, x)
        if stay and split(stay[0])[1] and not shares(stay, size)[1]:
            stay[0] = split(stay[0])[0]
        out = stay + out
    return out


def settle(names: List[str], n: int, size: int, before: List[str], all_paid: bool) -> Tuple[List[str], List[str], bool]:
    """(the names to keep on the order, the extra ones still to pay, do the numbers fit the box). before, all_paid: the
    names saved until now, and whether their extras are paid. A paid extra name may be changed for another one free."""
    had = [x for box in grouped(before, max(n, boxes_for(before, size)), size) for x in box[1:]] if all_paid else [x for x in before if paid(x)]
    found, fits = [], True
    for box in grouped(names, n, size):
        ok = shares(box, size)[1]
        fits = fits and ok
        plain = [write(*split(x)) for x in box]
        found.append(as_given(plain, size) if ok and n == 1 else plain)
    extras = [(b, k) for b, box in enumerate(found) for k in range(1, len(box))]
    free = []
    for exact in (True, False):  # the paid names themselves first, then other names in their place
        for b, k in extras:
            hit = next((x for x in had if not exact or same(x, found[b][k])), None)
            if (b, k) not in free and hit is not None:
                had.remove(hit)
                free.append((b, k))
    owed = [found[b][k] for b, k in extras if (b, k) not in free]
    if owed or not all_paid:
        for b, k in free:
            found[b][k] = write(*split(found[b][k]), True)
    return [x for box in found for x in box], owed, fits


def numbers_note(size: int) -> str:
    """What the customer is asked when their numbers don't make a full box."""
    return (f"1 box has {size} pencils. Please send how many pencils each name is for, so that they add up to {size}. "
            f"For example: Asha - {size // 2}, Ravi - {size - size // 2}")
