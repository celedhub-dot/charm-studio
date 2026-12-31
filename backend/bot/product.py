"""Which product a chat is about, what it needs (name, charm, colour), and orders with a set of items."""
import re
from typing import Dict, List, Optional

import bot_rule
import box_names
import catalogue as cat
from core import BOT_RULE, chat_catalogue_shop, chat_platform, db
from order_ids import detect_ids
from products import CATALOGUE
from pieces import KEEP_PIECE, item_label, per_item, whole
from bot.charm import chart_for_ai


async def chat_product(biz: str, customer: str) -> Dict[str, str]:
    """What this chat's product needs (from an order screenshot, else the customer's own words), for saved orders."""
    rows = await db().fetch(
        "SELECT body, ai_note FROM wa_messages WHERE number_label=$1 AND customer_phone=$2 AND direction='in' "
        "ORDER BY created_at DESC LIMIT 60", biz, customer)
    found: Dict[str, str] = {}
    for r in rows:
        m = PRODUCT_NOTE_RE.search(r["ai_note"] or "")
        if m and "STEP 1:-" in m.group(1) and "read by free OCR" in r["ai_note"]:
            continue  # read before 14 Dec 2026: the screen's words were taken for this listing, not the product
        if m:
            apply_product(found, m.group(1).strip(), seen=m.group(2) or "")
            return found
    for r in rows:
        txt = cat.own_words(r["body"] or "")
        if txt and len(txt) < 300 and cat.items_in(txt):
            apply_product(found, txt, from_words=True)
            return found
    return found


def catalogue_for_chat():
    marketplace = chat_platform.get().lower()
    shop = chat_catalogue_shop.get()
    return (row for row in CATALOGUE
            if (not marketplace or row.get("marketplace", marketplace) == marketplace)
            and (not shop or (row.get("shop") or shop).casefold() == shop))


def product_needs(title: str, from_words: bool = False):
    """(what the bot must collect, the catalogue title it matched) for a product title from a screenshot.

    from_words: the title is the customer's own words ("on keychain"). A catalogue listing may then only be
    used if it names the same items; it never adds an item the customer didn't mention (a wallet combo)."""
    # "[set: diary] ...": the listing is already known. Matching it again could pick another one (a diary + pen set).
    match = None if cat.has_set(title) else cat.best_match(title, catalogue_for_chat())
    if match and from_words and set(cat.items_in(cat.product_text(match))) - set(cat.items_in(title)):
        match = None
    name = cat.product_text(match) if match else title
    return cat.needs_for(name), name


ONLY_ITEMS_RE = re.compile(r"\bonly\b|\bsirf\b|\bjust\b|\bnot\s+(?:a\s+)?(?:wallet|purse|pen|combo)|\bno\s+(?:wallet|purse|pen|combo)", re.I)

SET_ONLY_RE = re.compile(r"\s*(?:option|opt|set|no\.?|number|num)?\s*#?\s*([1-4])\s*(?:st|nd|rd|th)?\s*(?:one|wala|vala|set)?\s*[.!]?\s*", re.I)


def pick_set(said: str, fields: Dict[str, str]) -> Optional[List[str]]:
    """The set the customer chose: its number ("2") or its items ("wallet keychain pen")."""
    sets = [s.split(",") for s in (fields.get("_set_choices") or "").split("|") if s]
    m = SET_ONLY_RE.fullmatch(said or "")
    if m:
        n = int(m.group(1))
        return sets[n - 1] if n <= len(sets) else None
    norm = lambda items: {"metal keychain" if i == "keychain" else i for i in items}  # noqa: E731
    named = norm(cat.items_in(cat.own_words(said))) if said and len(said) < 300 else set()
    if not named:
        return None
    exact = [s for s in sets if norm(s) == named]
    if len(exact) == 1:
        return exact[0]
    holding = [s for s in sets if named <= norm(s)]
    return holding[0] if len(named) >= 2 and len(holding) == 1 else None


def choose_set(fields: Dict[str, str], items: List[str]) -> None:
    """Apply the set the customer chose to a cut-off screenshot title."""
    title = fields.pop("_set_title", "") or fields.get("_product", "")
    fields.pop("_set_choices", None)
    fields.pop("_set_staff", None)
    name = f"[set: {', '.join(items)}] {title}"
    set_needs(fields, cat.needs_for(name), name)


_ITEM_ON_RE = re.compile(r"^(?:pr|par|pe|per|on|upar|mein|me|ke\s+upar|ke\s+liye|for|[:=\-])\s*", re.I)
_ITEM_CHARM_RE = re.compile(r"(?:charm\s*)?(?:no\.?\s*|number\s*|#\s*)?(\d{1,3})", re.I)
_ITEM_BOTH_RE = re.compile(r"(.*?[^\W\d].*?)[\s,;\-]+(?:charms?|ch)\s*(?:no\.?|number|#)?\s*[:=\-]?\s*(\d{1,3})", re.I)  # "Asha, charm 5"
_ITEM_SECOND_RE = re.compile(r"(?:covers?|holders?|tags?|chains?|keychains?|wallets?|purses?|kadas?)[:,\-]*", re.I)
_ITEM_WISH_RE = re.compile(r"\b(?:colou?rs?|charms?|same|chahiye|chahie|chaiye|lagana|lagao|laga\s*do|karna|kar\s*do|kardo|rakhna|only|sirf|change|"
                           r"black|brown|blue|red|green|tan|pink|white|gr[ae]y|maroon|want|need)\b", re.I)


def _item_lines(said: str) -> List[tuple]:
    """Every line with what it answers: [(line, [(item, "name" or "charm", value), ...]), ...]."""
    out: List[tuple] = []
    last = None  # the item named on the line before: "Wallet pe Asha" then "5" = the wallet's charm
    for line in (said or "").splitlines():
        words = line.strip().split()
        bare = _ITEM_CHARM_RE.fullmatch(line.strip())
        out.append((line, []))
        if bare and last:
            before = [x for _, found in out for x in found]
            without = {i for i, k, _ in before if k == "name"} - {i for i, k, _ in before if k == "charm"} - {last}
            if not without:  # after several items with only names, the charm is for all of them
                out[-1] = (line, [(last, "charm", bare.group(1))])
            last = None
            continue
        last = None
        if len(words) < 2 or len(line) > 80 or detect_ids(line):
            continue
        two = " ".join(words[:2]).rstrip(" :,-")  # "Passport cover - Ravi": the item has two words
        n = 2 if len(words) > 2 and _ITEM_SECOND_RE.fullmatch(words[1]) and len(cat.items_in(two)) == 1 else 1
        items = cat.items_in(two if n == 2 else words[0])
        if len(items) != 1 or items[0] not in cat.items_in(cat.own_words(line)):  # "Rakhi Rao - 12": a person's name
            continue
        rest = _ITEM_ON_RE.sub("", " ".join(words[n:])).strip(" .,!")
        if _ITEM_WISH_RE.search(rest) and not re.search(r"[:=]|\s-|-\s|\bna(?:me|am)\b", line, re.I) and not _ITEM_CHARM_RE.fullmatch(rest):
            continue  # "wallet black chahiye" is a wish, not the name on the wallet: the AI reads it
        rest = re.sub(r"^(?:name|naam)\s*[:=\-]?\s*", "", rest, flags=re.I)
        if not rest or cat.items_in(cat.own_words(rest)):
            continue
        both = _ITEM_BOTH_RE.fullmatch(rest)
        if both:  # "Wallet - Asha, charm 5"
            out[-1] = (line, [(items[0], "name", whole(both.group(1).strip(), KEEP_PIECE)), (items[0], "charm", both.group(2))])
            continue
        m = _ITEM_CHARM_RE.fullmatch(rest)
        out[-1] = (line, [(items[0], "charm", m.group(1)) if m else (items[0], "name", whole(rest, KEEP_PIECE))])
        last = items[0] if not m else None
    return out


def item_answers(said: str) -> List[tuple]:
    """Lines that start with an item: 'Wallet pr 47' -> (wallet, charm, 47); 'Purse pr 100NU SAINI' -> (purse, name,
    100NU SAINI); 'Wallet 100NU Arti' -> (wallet, name, 100NU Arti). The rest of the line is kept whole (digits are
    part of a name unless the rest is only a charm number)."""
    return [x for _, found in _item_lines(said) for x in found or []]


def item_answer_text(said: str) -> str:
    """The message without the lines item_answers used (so "5" after "Wallet pe Asha" isn't read again)."""
    return "\n".join(line for line, found in _item_lines(said) if not found)


SET_SIZE_RE = re.compile(r"\b([2-6])\s*-?\s*(?:set|piece|pcs?|in\s*1)\b", re.I)
SET_OPTION_RE = re.compile(r"\b(?:set|option|opt)\s*(?:no\.?\s*|number\s*|#\s*)?([1-4])\b", re.I)
ALL_ITEMS_RE = re.compile(r"\ball\s+(?:the\s+)?(?:products?|items?|pieces?)\b|\bsab(?:hi)?\s+(?:products?|items?|pe|par|pr)\b"
                          r"|\bhar\s+(?:product|item)\b|\bsabme\b|\bsab\s+me\b", re.I)


def set_from_words(said: str, fields: Dict[str, str]) -> Optional[List[str]]:
    """The set a longer message names: "set 2" / "option 2" (its number), "3set" / "3 piece" (the only set with 3
    items), or "all products name X" (the only biggest set)."""
    sets = [s.split(",") for s in (fields.get("_set_choices") or "").split("|") if s]
    if not sets or not said:
        return None
    m = SET_OPTION_RE.search(said)
    if m and int(m.group(1)) <= len(sets):
        return sets[int(m.group(1)) - 1]
    m = SET_SIZE_RE.search(said)
    if m:
        sized = [s for s in sets if len(s) == int(m.group(1))]
        return sized[0] if len(sized) == 1 else None
    if ALL_ITEMS_RE.search(said):
        big = max(len(s) for s in sets)
        biggest = [s for s in sets if len(s) == big]
        return biggest[0] if big >= 2 and len(biggest) == 1 else None
    return None


def _same_item(a: str, b: str) -> bool:
    return a == b or (a.endswith("keychain") and b.endswith("keychain"))


def apply_item_answers(fields: Dict[str, str], answers: List[tuple]) -> None:
    """Rule: item-wise answers pick the set (when it is still asked) and give each item its own name and charm."""
    named = list(dict.fromkeys(i for i, _, _ in answers))
    if fields.get("_set_choices"):
        norm = lambda xs: {"keychain" if x.endswith("keychain") else x for x in xs}  # noqa: E731
        sets = [s.split(",") for s in fields["_set_choices"].split("|") if s]
        exact = [s for s in sets if norm(s) == norm(named)]
        holding = [s for s in sets if norm(named) <= norm(s)]
        picked = exact[0] if len(exact) == 1 else holding[0] if len(named) >= 2 and len(holding) == 1 else None
        if picked:
            choose_set(fields, picked)
    items = [i for i in (fields.get("_items") or "").split(",") if i] or named
    names = per_item(fields.get("product_name") or "", items) if fields.get("_items") else per_item(fields.get("product_name") or "", items, False)
    charms = per_item(fields.get("charm") or "", items, False)
    for item, kind, value in answers:
        key = next((i for i in items if _same_item(i, item)), None)
        if key is None:  # an item that isn't in the set: kept under the customer's word for staff
            key = item
            items.append(item)
        (charms if kind == "charm" else names)[key] = value
    fields["product_name"] = " | ".join(f"{item_label(i)}: {names[i]}" for i in items if names.get(i))
    if any(charms.get(i) for i in items):
        fields["charm"] = " | ".join(f"{item_label(i)}: {charms[i]}" for i in items if charms.get(i))
    if fields.get("_set_choices"):  # the items named fit none of the sets: staff decide
        fields["_set_staff"] = "the customer named " + ", ".join(item_label(i) for i in named)


# the whole title, also when it has " | " in it ("Leather Diary | Premium Notebook with Name Plate | A5 Size")
PRODUCT_NOTE_RE = re.compile(r"Product: ([^\n]+?)(?=\s*\| (?:read by|In picture:|Quantity:|Customer:)|\s*(?:\n|$))"
                             r"(?:[^\n]*?\| In picture: ([^|\n]+))?")


def apply_product(fields: Dict[str, str], title: str, from_words: bool = False, seen: str = "") -> None:
    fields.pop("_set_choices", None)
    fields.pop("_set_title", None)
    fields.pop("_set_staff", None)
    if not from_words:
        sets = [] if cat.has_set(title) else cat.set_choices(title, catalogue_for_chat())
        if sets:  # the title is cut off and fits listings with different sets
            # Rule: the bot never asks the customer which set they ordered. The product picture may show it; otherwise
            # only the name and charm are asked, and the label download (which has the SKU) tells the set.
            fields["_set_choices"] = "|".join(",".join(s) for s in sets)
            fields["_set_title"] = title[:200]
            picked = pick_set(seen.strip(), fields) if seen.strip() else None
            shown = {"keychain" if i.endswith("keychain") else i for i in cat.items_in(seen)} if seen.strip() else set()
            fit = [s for s in sets if shown <= {"keychain" if i.endswith("keychain") else i for i in s}]
            if not picked and len(shown) >= 2 and len(fit) == 1:
                picked = fit[0]
            if picked:  # the product picture on the screenshot shows which set it is
                choose_set(fields, picked)
            else:
                fields.pop("_set_choices", None)
                fields.pop("_set_title", None)
                set_needs(fields, {"known": False}, title)
            return
    needs, name = product_needs(title, from_words)
    set_needs(fields, needs, name)
    if seen.strip() and not from_words:
        picture_set(fields, title, seen)


def picture_set(fields: Dict[str, str], title: str, seen: str) -> None:
    """Rule: the title names one item but the product picture shows more (a diary with a pen): when exactly one of the
    shop's listings holds those items (with the title's item), that set is the order."""
    norm = lambda xs: frozenset("keychain" if x.endswith("keychain") else x for x in xs)  # noqa: E731
    shown = norm(cat.items_in(seen))
    have = [i for i in (fields.get("_items") or "").split(",") if i] or cat.items_in(fields.get("_product") or title)
    if len(shown) < 2 or norm(have) == shown or not norm(have) <= shown:
        return
    sets = {norm(items): items for items in (cat.items_in(cat.product_text(p)) for p in catalogue_for_chat()) if items}
    hits = [items for key, items in sets.items() if key == shown]
    if len(hits) == 1:
        fields["_set_title"] = title[:200]
        choose_set(fields, hits[0])


def set_needs(fields: Dict[str, str], needs: Dict[str, object], name: str) -> None:
    fields["_product"] = name[:200]
    for k in ("_no_name", "_no_charm", "_items", "_logo_ok", "_colour_ok"):
        fields.pop(k, None)
    if not needs["known"]:
        return
    if not needs["name"]:
        fields["_no_name"] = "yes"
    if not needs["charm"]:
        fields["_no_charm"] = "yes"
    if needs["items"]:
        fields["_items"] = ",".join(needs["items"])
    if needs["logo"]:
        fields["_logo_ok"] = "yes"
    if needs["colour_change"]:
        fields["_colour_ok"] = "yes"


def item_palette() -> List[str]:
    return list(dict.fromkeys(col for c in BOT_RULE["categories"] for col in bot_rule.form_colours(c)))


FULL_ID_RE = re.compile(r"OD\d{18}(?!\d)|\d{15,20}(?:_\d{1,2})?", re.I)  # complete Flipkart / Meesho order IDs
_NO_CHARM_WORDS = re.compile(r"^(?:n/?a|na|nil|none|no|not\s*applicable|not\s*required|not\s*needed|no\s*charm|without\s*charm|-+|nahi|nhi)$", re.I)


# Doctor / advocate keychains carry their symbol already: they never take a charm.
PRO_WORDS_RE = re.compile(
    r"\b(?:doctor|dr|adv|advocate|lawyer|vakeel)\.?\s*(?:symbol|logo|sign|key\s*-?\s*chain|key\s*ring)"
    r"|\bsymbol\s+of\s+(?:a\s+)?(?:doctor|advocate|lawyer)|वकील|डॉक्टर", re.I)
PRO_NAME_RE = re.compile(r"^\s*(?:dr|doctor|adv|advocate)\b\.?", re.I)
PRO_CHARM_RE = re.compile(r"^\s*(?:9|55)\b|doctor|advocate|lawyer|\badv\b|\bdr\b|symbol", re.I)


def professional_keychain(fields: Dict[str, str], texts: List[str]) -> None:
    """Product unknown and the customer says 'doctor symbol / Adv keychain', or the name starts with Dr./Adv.
    (with no charm chosen): it's the doctor/advocate keychain, so no charm is asked or kept."""
    if fields.get("_product"):
        return
    words = next((t for t in texts if t and len(t) < 300 and PRO_WORDS_RE.search(t)), "")
    name = (fields.get("product_name") or "").strip()
    if words or (PRO_NAME_RE.match(name) and not fields.get("charm")):
        advocate = re.search(r"adv|lawyer|vakeel|वकील", words or name, re.I)
        apply_product(fields, "Advocate keychain" if advocate else "Doctor keychain", from_words=True)
        if fields.get("charm") and PRO_CHARM_RE.search(fields["charm"]):
            fields.pop("charm")  # "doctor symbol" is the keychain itself, not charm 9
            fields.pop("_charm_ok", None)
        fields.pop("_charm_pick", None)


def not_a_charm(value: str) -> bool:
    """'N/A', 'Not applicable', 'Keychain', 'Doctor keychain', 'kada': not a charm choice."""
    v = re.sub(r"[.!]+$", "", (value or "").strip())
    if _NO_CHARM_WORDS.match(v):
        return True
    items = cat.items_in(v)
    return bool(items) and not re.search(r"\d|charm|logo", v, re.I)  # a product name, not a charm


    # otherwise (thanks, ok, emojis, chat): stay quiet
def box_size(fields: Dict[str, str]) -> int:
    """The pencils in one box when the chat is about one; else 0."""
    return next((n for i in cat.items_in(fields.get("_product") or "") if (n := box_names.pieces_in(i))), 0)


def product_context(fields: Dict[str, str]) -> str:
    """One line for the AI about the ordered product: only which details it needs (never prices)."""
    if not fields.get("_product"):  # product unknown: the charm chart still helps turn names into numbers
        return "" if fields.get("_no_charm") else ("Charm chart (number name): " + chart_for_ai()
                                                   + ". Return the charm as its number when exactly one fits; if several fit, return the word")
    bits = [f"Product ordered: {fields['_product'][:120]}"]
    if fields.get("_items"):
        bits.append("Items needing a name: " + ", ".join(item_label(i) for i in fields["_items"].split(",")))
    bits.append("Charm needed: " + ("no" if fields.get("_no_charm") else "yes"))
    if not fields.get("_no_charm"):
        bits.append("Charm chart (number name): " + chart_for_ai() + ". Return the charm the customer chose as its number "
                    "when exactly one fits; if several fit (e.g. crown = 2, 3, 4) return the word")
    if fields.get("_no_name"):
        bits.append("No name needed")
    if size := box_size(fields):
        bits.append(bot_rule.box_text(size))
    return ". ".join(bits)
