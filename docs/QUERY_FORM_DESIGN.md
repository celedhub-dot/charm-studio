# Query form design (draft for review, 19 Dec 2026)

Goal: most customer messages end in a form or a button. The bot settles what it can.
The rest goes to the team as a Needs-staff query, and onto the label when the packer must act.

## 1. What customers sent in the last 7 days (12 to 19 Dec)

About 1,300 chats and 9,300 customer messages on the 4 numbers.
864 chats got an order saved. After the save, those chats sent 2,799 more messages:

| After the order was saved | Messages | Today the bot... |
|---|---|---|
| Thanks / ok / emoji | 596 | stays quiet (right) |
| A new Order ID or a new order's details | 116 | starts the new order (right) |
| Delivery / dispatch / "kab aayega" | 75 | AI answer |
| Change name / charm / colour | 75 | updates the order |
| "Send me a photo / preview before dispatch" | 54 | AI answer, often no real action |
| Cancel / return | 25 | AI answer or staff |
| Only "Hello" | 28 | menu, or nothing while collecting |
| Other: extra names, photos, "2 different names on 2 pens" | 1,830 | read by AI as order details |

Across all chats:
- Two or more items with different names: 193 chats.
- Colour mentioned: 398 chats.
- Charm numbers or the charm list: 162 chats.
- Bulk, logo or custom work: 185 chats.
- "Nobody replied", "call me", "give me your number": about 30 chats.

Team queries opened in 7 days: 179. Only 2 were marked In progress or Resolved.
By reason: custom order 50, complaint 31, add-on 20, order problem 19, urgent delivery 19,
extra quantity 17, logo 8, wants a person 7, cancel or refund 5, payment 2.

## 2. The idea: one Query form next to the Order form

A second WhatsApp form, called "Query form", with a "Raise a query" button:

1. Screen 1, "What is it about?" (prefilled Order ID if we know it):
   - Change name / charm / colour
   - Add extra name or charm
   - Delivery date / urgent
   - Photo before dispatch
   - Gift wrap / card / message
   - Missing / damaged / wrong item
   - Cancel / return / refund
   - Bulk / logo / custom order
   - Something else
2. Screen 2: the Order ID, a box for the details, and the needed date (for urgent).

## 3. Who settles what

| Query | Bot settles | Goes to team | Printed on label |
|---|---|---|---|
| Change name / charm / colour, label not downloaded | Order form with Edit details | no | the new details, as today |
| Change, label already downloaded | no | yes | red "CHANGE ASKED" note if the label is re-made |
| Add extra name / charm | asks which, says the price | yes, to collect the Rs 20 | "Extra name/charm asked" |
| Delivery date (no hurry) | tracking reply | no | no |
| Urgent / needed by a date | no | yes | red "NEEDED BY 24 Dec" |
| Photo before dispatch | no | yes | red "SEND PHOTO BEFORE DISPATCH" |
| Gift wrap / card / message | no | yes | "Gift wrap" / card text |
| Missing / damaged / wrong item | no | yes | no (after delivery) |
| Cancel / return / refund | no | yes | red "CANCEL ASKED, DON'T MAKE" |
| Bulk / logo / custom | no | yes | no |
| Something else | no | yes | the query text in Notes |

## 4. When the bot sends which form

| Customer | Sends | Bot sends |
|---|---|---|
| New or unknown | anything at the start | start menu (as today); "Other queries" opens the Query form |
| Old, label not downloaded | wants a change | Order form with Edit details |
| Old, label downloaded | wants a change | Query form (change already printed) |
| Old | a new Order ID | a new Order form |
| Old | a question (delivery, photo, gift...) | Query form with that choice picked |
| Anyone | "call me", "nobody replied" | Query form, or straight to team |
| Anyone with an open query | writes again | "Your query is with our team" (once), saved to the query |

## 5. Old chats that are still active

Chats with a message in the last 24 hours can get the Query form now.
Older chats need a Meta template message (paid, needs approval). See the open questions.

## 6. Master Prompt check

- Line 36 already says a returning customer gets "the Order ID option or the New query option". This fits.
- Line 52 says Other queries: pick the kind, **type** the query. This would change to: pick the kind **in the form**.
  It needs the owner's OK before it's built.

## 7. Owner's decisions (19 Dec 2026)

**Query form**
- "Other queries" opens a Query form instead of typing (Master Prompt line 52 changes, approved).
- 8 topics, each with its own options:
  1. Change my order: name, charm, colour, extra name/charm (Rs 20 each), different names per item.
     Label not downloaded: the Order form with Edit details. Downloaded: the bot says it's already being made (no team query).
  2. Delivery: where's my parcel, need by a date, faster dispatch.
  3. Photo before dispatch.
  4. Gift: gift wrap, card message.
  5. Problem with item: missing, damaged, wrong name/charm, wrong item/colour. Photo box.
  6. Cancel or return.
  7. Bulk / logo / custom: item, quantity, date, logo. Photo box.
  8. Something else.
- A photo box on Problem and Bulk. If the photo can't go through the form, the bot asks for it in the chat.

**Bot replies to typed questions**
- "Kab aayega" / delivery time: "Please check in the Flipkart app" on Flipkart numbers, "Meesho app" on Meesho numbers.
- "Send photo": "We will try to share the photo with you." The label gets the red photo note.
- Cancel or return: "Please cancel or return in the Flipkart/Meesho app." It also goes to the team, and the label gets the red CANCEL note.
- Gift wrap: the bot asks for Rs 40. If the customer agrees, it sends the UPI QR (one QR, uploaded in BOT Rule) and "Please share the screenshot after payment".
  Label: "GIFT WRAP Rs 40 · check payment screenshot in chat".
- A customer with an open query writes again: "Your query is with our team" once. Later messages are added to the query, which moves to the top.
- Old chats (no message in 24 hours): nothing is sent. They get the forms when they next write.

**Label notes (red, for the packer)**
- SEND PHOTO BEFORE DISPATCH
- NEEDED BY <date>
- CANCEL ASKED, DON'T MAKE
- GIFT WRAP Rs 40 · check payment
- PHOTOS IN CHAT, CHECK THE CHAT (problem or bulk queries with photos)
- Any other open query's text goes in Notes.

**Team Inquiry Chat (renamed from Staff inquiry chats)**
- "Team" replaces "Staff" everywhere in the app.
- At the top, a date filter that opens on the last 3 days (17, 18, 19 Dec today), with From and To dates to change.
- Under it, topic buttons: All plus the 8 topics. Queries the bot finds in typed chat are put under the same topics.
- Select chats (or Select all) and press Clear: they're marked Resolved and their red label notes go. They can be reopened.
- No auto-close.
