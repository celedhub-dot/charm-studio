"""What is on one order: its items, and the name, charm and extras of each."""
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Tuple

import catalogue as cat
import charms
import order_names
from label_pdf import _EMOJI_RUN
from core import EXTRA_CHARM_PRICE, EXTRA_NAME_PRICE, EXTRA_PEN_PRICE, RULE_CHARMS, log
from products import CUSTOM_CHARMS


# How much of a customer's details is kept, in letters. An order has up to 50 pieces, each with a front and a back name:
# no real order comes near these, they only stop a runaway text (owner, 29 Dec 2026: a customer's 10 names were cut to 6).
KEEP = {"order_id": 40, "product_name": 6000, "colour": 3000, "charm": 3000, "quantity": 10, "notes": 1000, "caption": 1000,
        "extra_charms": 3000, "extra_pens": 3000}
KEEP_NOTES = 3000  # all the notes of one order together
KEEP_PIECE = 300  # one piece's name: both sides, with their lines


def whole(value: Any, limit: int) -> str:
    """The value, at most `limit` letters: when it must be cut, after a whole piece ("A | B") or note ("x; y"), never
    inside a name, and the log says so."""
    value = str(value or "").strip()
    if len(value) <= limit:
        return value
    log.warning("A customer's detail of %d letters was cut to %d", len(value), limit)
    cut = next((at for at in (value.rfind(sep, 0, limit + 1) for sep in ("|", ";", "\n")) if at > 0), limit)
    return value[:cut].strip()


def clean_caption(value: Any) -> str:
    """A passport cover caption: up to 4 lines, each kept as the customer wrote it."""
    lines = [ln.strip() for ln in re.split(r"\s*(?:\n|\r|\|)\s*", str(value or "")) if ln.strip()]
    return "\n".join(whole(ln, 200) for ln in lines[:4])


def capitalize_engraving_name(name: str) -> str:
    """Uppercase the first cased letter while preserving engravable text around it."""
    for index, char in enumerate(name):
        if char.islower():
            return name[:index] + char.upper() + name[index + 1:]
        if char.isupper() or char.istitle():
            break
    return name


def clean_buyer_name(value: Any) -> str:
    """A person's name from an address: no phone number, no address after a comma, never the shop itself."""
    name = re.sub(r"^\s*name\s*[:\-]\s*", "", str(value or "").split("\n")[0], flags=re.I).split(",")[0]
    name = " ".join(re.sub(r"[|+]|\d{5,}", " ", name).split()).strip(" .:-")[:60]
    if not any(ch.isalpha() for ch in name) or re.search(r"celed|mee\s*stuff", name, re.I):
        return ""
    return "" if name.lower() in ("home", "work", "office", "other", "address", "customer", "customer address", "n/a", "na", "unknown") else name


def drop_names(names_value: str, charm_value: str, drop: List[str], all_of_them: bool = False) -> Tuple[str, str]:
    """(names, charms) without the dropped extra names: the last place of each (every place with all_of_them)."""
    sep = " | " if "|" in names_value else " / "
    parts = [x.strip() for x in re.split(r"\s*\|\s*" if sep == " | " else r"\s+/\s+", names_value) if x.strip()]
    each = [x.strip() for x in charm_value.split("|")]
    aligned = sep == " | " and len(each) == len(parts) > 1
    plain = lambda x: re.sub(r"^[^:]{1,20}:\s*", "", x).strip()  # noqa: E731
    for x in drop:
        hits = [k for k in range(len(parts) - 1, -1, -1) if x in (parts[k], plain(parts[k]))]
        for hit in hits if all_of_them else hits[:1]:
            parts.pop(hit)
            if aligned:
                each.pop(hit)
    return sep.join(parts), " | ".join(each)


def name_parts(value: str) -> List[str]:
    """The separate names saved in one order ("A | B | C", one per line, or with commas). A combo's
    "Wallet: A | Keychain: B" stays whole: those are items, not pieces of a bulk order."""
    value = (value or "").strip()
    if order_names.one_two_sided(value):
        return [value]  # the two sides of one piece
    for sep in (r"\|", r"\n", ","):
        parts = [p.strip() for p in re.split(sep, value) if p.strip()]
        if len(parts) > 1:
            if any(":" in p and cat.items_in(p.split(":", 1)[0]) for p in parts):
                return [value]
            return parts
    return [value] if value else []


def piece_charms(names_value: str, charm: str, before: str = "") -> str:
    """A bulk order's charms in the order of its names, one per piece with the chart's name: names "A | B", charm
    "B: 44 | A: 11" -> "11 (Camera) | 44 (Bow)". Rule: charms sent with names go to those names, in whatever order they
    came; a piece without one keeps its charm from `before`, else gets "-". One charm for all pieces, or a list that doesn't add up, stays as written."""
    names, charm = name_parts(names_value), (charm or "").strip()
    if len(names) < 2 or not charm:
        return charm
    parts = [p.strip() for p in re.split(r"\s*(?:\||\n)\s*", charm) if p.strip()]
    if len(parts) == 1 and len(split_charms(charm)) == len(names):
        parts = split_charms(charm)  # "11, 44, 3" for three names

    def plain(text: str) -> str:
        return "".join(ch for ch in text.casefold() if ch.isalnum() or unicodedata.category(ch).startswith("M"))  # Hindi vowels too

    def whose(label: str) -> int:
        """Which name a label means ("Vrushalo" -> Vrushali); -1 when it's none of them or unclear."""
        want, scores = plain(label), []
        for i, name in enumerate(names):
            forms = [plain(name)] + [plain(x) for x in re.split(r"\s*[:=]\s*", name) if x.strip()]
            scores.append((max(1.0 if f == want else SequenceMatcher(None, f, want).ratio() for f in forms), i))
        scores.sort(reverse=True)
        if want and [s for s, _ in scores].count(1.0) == 1:
            return scores[0][1]  # exactly this name, however much another looks like it (Ankit, Ankita)
        return scores[0][1] if want and scores[0][0] >= 0.75 and scores[0][0] - scores[1][0] >= 0.1 else -1

    labelled = [re.match(r"([^:=|]{1,60}?)\s*[:=]\s*(.+)$", p) for p in parts]
    owners = [whose(m.group(1)) if m else -1 for m in labelled]
    if all(labelled) and all(i >= 0 for i in owners) and len(set(owners)) == len(owners):
        placed = dict(zip(owners, (m.group(2) for m in labelled)))
        kept = [p.strip() for p in before.split("|")]
        kept = kept if len(kept) == len(names) else ["-"] * len(names)
        parts = [placed.get(i, kept[i]) for i in range(len(names))]
    elif len(parts) != len(names) or any(i >= 0 and i != at for at, i in enumerate(owners)):
        return charm  # a name that doesn't fit its place: never guess
    out = []
    for part in parts:
        got = resolve_charm_text(part) if part != "-" else None
        out.append(got[0] if got and not got[1] else part)
    return " | ".join(out)


def charms_by_name(names_value: str, charm: str) -> str:
    """A bulk order's charms for a message to the customer: "Neeraja: 11 (Camera) | Prem: 14 (Pirates)"."""
    names, parts = name_parts(names_value), [p.strip() for p in (charm or "").split("|")]
    return " | ".join(f"{n}: {c}" for n, c in zip(names, parts)) if len(names) > 1 and len(names) == len(parts) else charm


_PAID = " (paid for extra)"


def charm_spot(row: Dict[str, Any], name: str, item: str) -> int:
    """Which part of a row's "1, 32 | 1, 31" charms is this piece's (-1: the charms aren't given piece by piece)."""
    parts = (row.get("charm") or "").split("|")
    if len(parts) < 2:
        return -1
    kinds = [cat.items_in(m.group(1)) if (m := re.match(r"\s*([^:]{1,40}):", x)) else [] for x in parts]
    names = [clean for x in order_names.piece_names(row) for clean in ([y for _, y in order_names.item_names([x])] or [x])]
    spots = [i for i, ks in enumerate(kinds) if any(order_names.same_item(k, item) for k in ks)] if item and all(kinds) else \
        list(range(len(parts))) if len(names) == len(parts) else []
    same = [i for i in spots if len(names) == len(parts) and order_names._same_name(names[i], name)]
    return (same or (spots if len(spots) == 1 else []) or [-1])[0]


CHARM_CHART = Path(__file__).with_name("charm-chart.jpg")


def off_chart(value: str) -> bool:
    """A bare number that isn't on the charm chart (1-55), e.g. '2721'."""
    v = (value or "").strip().lstrip("#")
    return v.isdigit() and int(v) not in charms.CHARMS


NO_CHARM_REPLY = "This product doesn't take a charm. We only print the name on it."
OFF_CHART_REPLY = "Our charm chart has numbers 1 to 55. Please send the number of the charm you'd like from the chart."


def resolve_charm_text(value: str):
    """'Wallet: om | Passport cover: 46, crown' -> ('Wallet: 52 (Om) | Passport cover: 46 (Red heart), ...', options).
    None when a number isn't on the chart. options: the numbers to ask about when a name fits several charms."""
    segments = []
    for seg in re.split(r"\s*\|\s*", value):
        m = re.match(r"\s*([A-Za-z ]{2,20}?)\s*[:=]\s*(.+)", seg)
        label, body = (m.group(1).strip(), m.group(2)) if m and cat.items_in(m.group(1)) else ("", seg)
        who = re.match(r"\s*([^:=|\d]{1,60}?)\s*[:=]\s*(.+)", seg) if "|" in value and not label else None
        if who:  # "Neeraja: 11 | Prem: 14": keep whose charm it is until the names are known
            label, body = who.group(1).strip(), who.group(2)
        out = []
        for part in split_charms(body):
            if off_chart(part):
                return None
            picked, options = charms.resolve(part)
            if options and not picked:
                return value, options
            out.append(picked or part)
        segments.append((f"{label}: " if label else "") + ", ".join(out))
    return " | ".join(segments), []


def item_label(item: str) -> str:
    return {"metal keychain": "Keychain", "leather keychain": "Leather keychain", "passport cover": "Passport cover",
            "luggage tag": "Luggage tag", "sunglasses cover": "Sunglasses cover"}.get(item, item.capitalize())


def keep_emojis(name: str, said: str) -> str:
    """The AI sometimes drops emojis from a name ('chinnu😘' -> 'chinnu'). Put back the emojis the customer wrote
    right before or after each name, so they're saved and printed as written."""
    if not name or not said or not re.search(_EMOJI_RUN, said):
        return name
    out = []
    for part in re.split(r"(\s*\|\s*)", name):
        m = re.match(r"(\s*[A-Za-z ]{2,20}?:\s*)?(.+)", part) if part.strip() and "|" not in part else None
        if not m:
            out.append(part)
            continue
        label, value = m.group(1) or "", m.group(2).strip()
        if re.search(_EMOJI_RUN, value):
            out.append(part)  # already has its emojis
            continue
        hit = re.search(rf"({_EMOJI_RUN}[^\S\r\n]?)?{re.escape(value)}([^\S\r\n]?{_EMOJI_RUN})?", said, re.I)
        if hit and (hit.group(1) or hit.group(2)):
            out.append(label + (hit.group(1) or "") + said[hit.start() + len(hit.group(1) or ""):hit.start() + len(hit.group(1) or "") + len(value)]
                       + (hit.group(2) or ""))
        else:
            out.append(part)
    return "".join(out)


def per_item(value: str, items: List[str], one_for_all: bool = True) -> Dict[str, str]:
    """'Wallet: Aarav | Keychain: Riya' -> {wallet: Aarav, metal keychain: Riya}. An item named again is its next set:
    "Diary: Asha | Pen: Asha | Diary: Ravi | Pen: Ravi" -> "Asha | Ravi" on both. A value with no item labels (one name
    for the whole combo) goes on every item when one_for_all."""
    out: Dict[str, str] = {}
    last = ""  # the item the value before was for
    for part in re.split(r"\s*[|\n;]\s*", value or ""):
        m = re.match(r"\s*([A-Za-z ]{2,20}?)\s*[:=\-]\s*(.+)", part)
        if not m:
            continue
        label, val = m.group(1).strip().lower(), m.group(2).strip()
        if last and label in ("back", "back side") and re.match(r"front\b", out[last].rsplit(" | ", 1)[-1], re.I):
            out[last] += f", {part.strip()}"  # "Keychain: Front: Asha | Back: Ravi": one keychain's two sides
            continue
        # "Sunglass cover" is the sunglasses cover and "Keychain combo" the keychain: the item a label names wins;
        # the last-word guess ("...cover") is only for labels that name no item, so it can't take another item's value
        kinds = cat.items_in(label)
        for i in items:
            if not i.strip():
                continue  # an item the listing doesn't name: nothing to match the label against
            if kinds and any(order_names.same_item(k, i) for k in kinds) or not kinds and label and (
                    label in i or i.split()[-1].startswith(label.split()[-1][:4])):
                out[i] = f"{out[i]} | {val}" if i in out else val
                last = i
                break
    if not out and one_for_all and (value or "").strip():
        return {i: value.strip() for i in items}  # Rule: one name given for a combo = that name on every item
    return out


def combo_names(fields: Dict[str, str]) -> Dict[str, str]:
    """'Wallet: Aarav | Keychain: Riya | Pen: Dev' -> {wallet: Aarav, metal keychain: Riya, pen: Dev};
    a single name for the combo goes on every item."""
    items = [i for i in (fields.get("_items") or "").split(",") if i]
    return per_item(fields.get("product_name") or "", items)


def combo_charms(fields: Dict[str, str]) -> Dict[str, str]:
    """Each combo item's charm(s): 'Wallet: 52 | Passport cover: 46, 9', or one charm for every charm item."""
    value = fields.get("charm") or ""
    logo = "logo" in value.lower()  # a metal keychain takes a logo, never a charm number
    items = [i for i in (fields.get("_items") or "").split(",")
             if i and (cat.takes_charm(i) or (logo and i in cat.LOGO_OK))]
    return per_item(value, items)


def item_takes_charm(item: str) -> bool:
    return cat.takes_charm(item) or item in cat.LOGO_OK


def free_charms(item: str, has_caption: bool) -> int:
    """Rule: charms included in the price. Passport cover: 3 with a caption, otherwise 2; other leather items: 1.
    Each extra charm is Rs 20 (paid, screenshot sent, confirmed by staff)."""
    if item == "passport cover":
        return max(3, RULE_CHARMS.get(item, 2)) if has_caption else RULE_CHARMS.get(item, 2)
    if item in RULE_CHARMS:
        return RULE_CHARMS[item]
    if item in CUSTOM_CHARMS:
        return CUSTOM_CHARMS[item]
    return 1 if cat.NEEDS.get(item, (True, True))[1] else 0


def split_charms(value: str) -> List[str]:
    return [p.strip() for p in re.split(r"\s*(?:,|\+|&|\band\b)\s*", value or "") if p.strip()]


def limit_charms(value: str, item: str, has_caption: bool) -> Tuple[str, str]:
    """(charms that go on the label now, extra charms waiting for payment)."""
    parts = split_charms(value)
    if not item or len(parts) <= 1 or any("logo" in p.lower() for p in parts):
        return value, ""
    free = free_charms(item, has_caption)
    if free <= 0 or len(parts) <= free:
        return value, ""
    if item in cat.NO_EXTRA:  # Rule (BOT Rule sheet): no extra charm option: the first one is used
        return ", ".join(parts[:free]), ""
    return ", ".join(parts[:free]), ", ".join(parts[free:])


EXTRA_PRICES = (f"An extra name costs Rs {EXTRA_NAME_PRICE} per name, an extra charm Rs {EXTRA_CHARM_PRICE} per charm and an "
                f"extra pen added to the order Rs {EXTRA_PEN_PRICE} per pen; our team shares the payment details and adds the "
                "extra once the payment is confirmed. ")
# Rule (BOT Rule sheet): items with no extra option, and the Caption passport cover.
EXTRA_LIMITS = ("Pens, leather keychains, bracelets, kada, rakhi, necklace chains and luggage tags have no extra name or "
                "extra charm option: one name each (and one charm on a leather keychain or luggage tag). If the customer "
                "gives more for one piece, the first is used: say so kindly, never ask for payment. A passport cover takes "
                "1 name and 2 charms; when a customer gives 3 names and charms for one cover, ask whether it is a Caption "
                "passport cover: if yes, all 3 are free; if not, the extra name and charm are Rs 20 each. A metal keychain "
                "takes a front and a back name, both free. ")
EXTRA_PEN_NOTE = ("Each extra pen is ₹{price} (total ₹{total}). Our team will share the payment details; the extra "
                  "pen is added once the payment is confirmed.")
EXTRA_PEN_NAME_ASK = "Please send the name to print on each extra pen."


def pen_names(value: str) -> List[str]:
    return [x.strip() for x in (value or "").split("|") if x.strip()]


def merge_extra_pens(saved: str, new: str) -> str:
    """Names sent for extra pens already asked for fill their '-' places first; a new name beyond is one more pen. The
    same pens again ("Ravi", or 2 pens without names when 2 are noted) are never charged twice."""
    out, got = pen_names(saved), pen_names(new)
    left = [x.casefold() for x in out]
    for x in got:
        if x == "-":
            continue
        if x.casefold() in left:
            left.remove(x.casefold())
        elif "-" in out:
            out[out.index("-")] = x
        else:
            out.append(x)
    return whole(" | ".join(out + ["-"] * (len(got) - len(out))), KEEP["extra_pens"])


EXTRA_CHARM_NOTE = ("Extra names and charms are ₹20 each. Please pay with the QR code we're sending and share the payment "
                    "screenshot here; we'll add the extra after checking it.")

GIFT_NOTE = "GIFT WRAP Rs 40 - check payment screenshot in chat"
