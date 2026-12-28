"""The bot's fixed questions and answers, and the words in a customer's message it looks for."""
import os
import re
from pathlib import Path
from typing import Dict

from core import BOT_RULE, DEFAULT_SETTINGS, SETTINGS, chat_platform, chat_rule_mode


STEP_KEYS = ["order_id", "product_name", "charm", "notes"]
RESET_WORDS = {"restart", "reset", "hi", "hello", "start"}
# A message that is only a greeting: "Hi", "Hiii", "Hello ji", "Hey", "Namaste sir", "Good morning", "Ram Ram"
GREETING_RE = re.compile(
    r"\s*(?:(?:h+i+|h+e+l+o+w?|h+e+ll+o+|hlo+|hel+o+|he+y+|hy+|hii+|hlw|namaste+|namaskar|नमस्ते|हाय|हेलो|"
    r"good\s*(?:morning|afternoon|evening|night)|gm|ram\s*ram|jai\s*shree\s*ram|radhe\s*radhe|salam|assalamu?\s*alaikum|"
    r"sir|mam|ma'?am|madam|ji|bhai(?:ya)?|didi|dear|there|team|👋[🏻-🏿]?|🙏[🏻-🏿]?|😊)[\s,.!।️]*)+", re.I)
GREETING_REPLY = "greeting"  # the bot setting with the reply (Settings > Charm, Colour & Bot)
SKIP_WORDS = {"none", "no", "skip", "-", "nil", "na", "n/a"}


def bot_text(key: str) -> str:
    """A bot message from Settings (falls back to the default wording)."""
    text = (SETTINGS.get("bot") or {}).get(key) or DEFAULT_SETTINGS["bot"][key]
    if key == "ask_order_id" and chat_rule_mode.get() and BOT_RULE.get("ask_order_id"):
        text = BOT_RULE["ask_order_id"]  # Rule (BOT Rule sheet): the Order ID only, never a screenshot request
    return text.replace("{platform}", chat_platform.get() or "Meesho or Flipkart")


def bot_question(step: int) -> str:
    return bot_text(f"ask_{STEP_KEYS[step]}")


FEWER_FOLLOWUPS = os.environ.get("BOT_FEWER_FOLLOWUPS", "true").lower() == "true"
ORDER_ID_GUIDE = Path(__file__).with_name("order-id-guide.jpg")  # a Flipkart order page (also numbers selling on both)
ORDER_ID_GUIDE_MEESHO = Path(__file__).with_name("order-id-guide-meesho.jpg")  # a Meesho order page


PIECE_CHARM_QUESTION = "Please send the charm number for each name, or one number for all:"
COMBO_NAME_QUESTION = "Please send one name for all items, or a different name for each:"
PRODUCT_QUESTION = "Which product did you order? For example: wallet, keychain, kada, pen."  # the charm is asked after, only if it takes one
SCREENSHOT_AGAIN = "Thanks! Please also send a screenshot of this order from your {platform} app, so we know which product it is."


def screenshot_again() -> str:
    """A typed Order ID and the product still unknown: ask once for the order screenshot (then: which product)."""
    return SCREENSHOT_AGAIN.replace("{platform}", chat_platform.get() or "Meesho or Flipkart")


CHARM_CHART_NOTE = "\U0001F48E Our charm chart: send the number of the charm you'd like."

BAD_ID_QUESTION = ("The Order ID isn't fully clear. Please type your Order ID from the order details page: "
                   "it starts with OD and has 18 digits.")
BAD_ID_QUESTION_MEESHO = ("The Order ID isn't fully clear. Please type your Order ID from the order details page (it has "
                          "18 digits), or send a screenshot of that page.")

S_CODE_REPLY = ("This number (starting with S-) is not your Order ID. Please send the Order ID shown in your "
                "Meesho order details, as in this picture.")

SET_QUESTION = "Which set did you order?"

SET_STAFF_REPLY = "Thank you! Our team will check which set you ordered and confirm here."

GUIDE_NOTE = "\U0001F4CC Example picture (not your order): send a screenshot of this page from your order."
# Owner (23 Dec 2026): with every Order ID ask (BOT Rule: the Order ID only, never a screenshot request)
ID_GUIDE_NOTE = "\U0001F4CC Example picture (not your order): your Order ID is shown here, in the app under My Orders."


def fill_template(text: str, values: Dict[str, str]) -> str:
    """Replace {placeholders} we know about; leave any other braces untouched."""
    for key, value in values.items():
        text = text.replace("{" + key + "}", value)
    return text


CHASE_RE = re.compile(r"\?|\b(?:any update|update|reply|respond|response|nobody|no one|waiting|status|batao)\b", re.I)

# Owner (27 Dec 2026)
PHOTO_REPLY = "We will try to share the photo with you."
SHIPPING_FACTS = (
    "Direct order: the customer has no Order ID and wants to buy straight from the shop, paying online in advance. Cash on "
    "delivery (COD) is not available for direct orders now. The price is the item price plus shipping; the team confirms the "
    "item price, never give or estimate it yourself. Only the team confirms a payment: never say a payment is received or "
    "confirmed yourself, say the team will check and confirm it. Shipping charge, on direct orders only, by the parcel's "
    "total weight: below 500 g Rs 100 (1 or 2 small items such as wallets, diaries, keychains or pens: say Rs 100), 500 to 700 g Rs 200, above 700 g to 1 kg Rs 300. "
    "Above 1 kg, or for 3 or more items without a weight, say only that the team will confirm the shipping charge. "
    "On a Meesho or Flipkart order the customer pays the price shown there: never add this shipping charge. "
    "Mention direct orders and shipping charges only when the customer asks, and never tell the customer where to order or not to order.")

_acknowledgment = re.compile(
    r"(?:(?:ok(?:ay)?|thanks|thank you|got it|noted|theek hai|ठीक है|धन्यवाद|👍[🏻-🏿]?|🙏[🏻-🏿]?)"
    r"[\s,.!।\ufe0f]*)+", re.I)

# Match the whole notice so an added staff question or confirmation request still gets context review.
_dispatch_notice = re.compile(
    r"(?:hi [^,!?\n]{1,80},\s*here is an update about your order [\w-]+:\s*)?"
    r"(?:your |the )?order (?:is ready (?:to|for) dispatch|(?:has been|was|is) (?:dispatched|shipped))"
    r"[.!]?\s*(?:reply to this message if you have any questions[.!]?\s*)?"
    r"(?:thank you for shopping with [\w &'-]{1,80}[.!]?)?", re.I)

CHANGE_RE = re.compile(r"\b(?:chang(?:e|ed|ing)|correct(?:ion)?|galat|wrong|mistake|instead|badal|badlo|badalna|update|edit)\b", re.I)

TEAM_HANDOFF = "Sorry, we couldn't understand that. Our team will read your message and reply here soon."
WHICH_ORDER = "Which order is this for? Please send its Order ID:"

BULK_REPLY = ("Thanks! Our team will reply here about your bulk order (price, names and colours). "
              "Your saved order {order_id} stays as it is.")

_follow_up_reply = "Updated your order {order_id}:"
