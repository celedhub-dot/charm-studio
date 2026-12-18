# Master Prompt (owner's rules for the app, 11 Dec 2026)

The basis of the app. Any new instruction is checked against it first; a conflict is raised with the reason and its effect, and changed only after approval. Copied word for word from MASTER PROMPT.docx.

Owner's decisions since: ST Pen, Gliter Pen and Metal Keychain take 1 name (Direct on Item), not 0 as the final item sheet says; staff send the payment QR for extras (the bot only states the charge); a metal keychain's back side has no extra charge.

---

This app is working as , Firstly customer gives the details. Bot asked him for order details like Order Id, Name on item/product & Charm (if applicable). “ Place Order & share Order ID , Name and Charm (if applicable)”. If customer give Order Id then only ask for Name & Charm (if applicable). If Order Id & Name given then ask for charm (if applicable) only. Analyse customer ask , and details will record properly. And when the label has uploaded at that time as per matching Order id label customization details will be filled up. For customization details filling time only skus is the things which will confirm the number of items and their name required & and quanity on label will decide the number of set. All item name will be list as per skus and if some of the missing details will be observed for item name : customer details (name & Charm) and quanity at that time bot has to instruct back to ask customer for missing details. So which item name is not filled as per label order id & sku only that list of items for name and charm (if applicable) will be ask back by bot to customer related to that order id. At this label generation time sku and quanity on label give details of items and how much name for that items required and how much charm is required. Also For that items number of name and charm details has been uploaded as master sku details and as per master item name, charm list excel sheet name will be used. For this customer can give more and less number of names and charms by mistake or by intentionally. But at the time of filling of customization details only required number of name and charm will be observe only. If less number of name and charm has provide by customer then it is ok and that will be comes in customization details on label. But if more name & charms has provided by customer per items. Then Bot has to instructed to send msg to customer for extra charges for extra name- Rs. 20 & for extra charm Rs 20 will be ask. All extra details given by customer should be shown in customization details with written in bracket (extra) for that name or charm in label. Also at any condition bot has suggested to ask back during label generation time, one instruction in Red BOLD Fond should be write in label. So that while making the order ready by team can understand that this label having some need to fulfill and accordingly team will make order physically. We need to balance the customer requirement and no extra waste of product for adding customization physically. For extra payment one QR code will be provide and payment confirmation will be done by staff/team. After that if label generated at that time in label Paid for extra will be write in bracket (paid for extra) for that name or charm in label. for txt file generation items name with engraving categories & item names separately. There are 3 category as Leather strip, Direct on product & Not required  as per master item file given. For item name which is listed in leather strip as per sku of label  for that item name will be generate in this category. And for direct on product/item engraving category what ever item name come that list of name should be come in txt file as item name on top and list of name in bottom separately for all items. And for not required category no name will be come on txt file. Also as per customization details filling up rule , in case of the bot instruction ask back by customer has been suggested above so some instruction suggested to write on (extra) should be come as same. But when in case of paid of extra the insruction in side of name should not come in txt file. Since it has paid by customer and which is confirmed by staff/team. In case of Metal Keychain front and back side engraving is allowed and that customer request must be accept by bot and in customisation detail during label filling and generation and in txt file name list it should be com like item name Metal Keychain (Front side) and Same Metal Keychain ( back Side). Since as we upload the txt file in laser machine software a continuation list of name come one by one after engraving and after pressing to F2 button in that software it engrave one by one. So for case of Metal Keychain it should be smooth operation. When the list of name and item name uploaded at time of item name item changes for engraving. This details we have given for understanding the engraving process physically. We are attaching 2 more file with this name as :   CELED_SKU_Master_Final 11 Dec 2026 1031 PM. & Master Item Name, Name on product, Charm required & Engraving Type Final 11 Dec 2026 1031 PM for save.

The above prompt/instruction/rule is basic of app. So in future if any prompt/instruction and suggestion given to you for app work, then first check & confirm that above criteria must not be violate or any contradiction occurs or any void of this prompt. If it is observed, then you need to ask with reason that your command/instruction is contradicting the Master Prompt and How it will affect the master Prompt. and suggest what will be better to do. Then ask for approval with button to confirm. Its reason to confirm and Its affect to confirm. Then proceed for that changes. There is no issues with addition and modification in app by confirmation approval.

---

## BOT Rule (owner's sheet "BOT Rule & Item Name and category for BOT", approved 18 Dec 2026, updated the same day)

For customer chat, the bot asks: "Place Order & share Order ID, Name and Charm (if applicable)". It also gives options for the Order ID and other questions: item related, bulk order related and delivery time (actual tracking is on the Meesho portal for Meesho customers and the Flipkart portal for Flipkart customers). When the customer gives the Order ID the bot records it, then sends the WhatsApp order form. If the customer has not given the Order ID, the bot asks for it first. The form first asks: 1. Single item, or 2. Combo or multiple item set. For a single item the customer picks one category from the list; for a combo, 2 to 4. After each category the form shows the name and charm boxes that category takes:

| Category | Names | Charms | Extras |
|---|---|---|---|
| Wallet / Purse / Mens wallet | 1 | 1 | Extra name Rs 20, extra charm Rs 20 |
| Passport cover / Passport holder | 1 | 2 | 3 names and charms: the bot asks if it is a Caption passport cover. Yes: all 3 free. No: the extra name and charm are Rs 20 each |
| Pen | 1 | 0 | No extra name |
| Diary | 1 | 1 | Extra name Rs 20, extra charm Rs 20 |
| Ladies wallet / Clutch | 1 | 1 | Extra name Rs 20, extra charm Rs 20 |
| Metal keychain (house, CA, doctor, advocate) | 1 | 0 | Front and back name if wanted (back is free) |
| Leather keychain (MK, imported, Alpha) | 1 | 1 | No extra name or charm |
| Bracelet (rakhi, silver kada, golden kada) | 1 | 0 | No extra name or charm |
| Sunglasses / specs cover | 1 | 1 | Extra name Rs 20, extra charm Rs 20 |
| Necklace chain / name chain | 1 | 0 | No extra name or charm |
| Luggage tag | 1 | 1 | No extra name or charm |
| Belt, Rose, Card | 0 | 0 | Nothing to fill |

After the details are filled, the bot tells the customer their customisation details are saved, will be checked with the order, and the name will be printed on the product.

If the customer wants to edit, the bot gives the form to edit within the bot reply time, before the label is filled and downloaded. If a customer writes again after an order (in an old or new chat, or for a new order), the bot starts with the Order ID option or the New query option.

The live, editable copy of this BOT Rule is in the app: Settings > Bot setting (owner, and staff given the "Bot setting" access). Changes there apply to the bot, the start menu and the order form; a changed form goes live in WhatsApp only after "Publish the draft".

Owner's decisions with this rule (18 Dec 2026):
- The menu is a WhatsApp form (drop-down list with scroll), sent once per order after the Order ID. Customers who type their details instead are still understood.
- On an item with no extra option, when a customer gives more than one name (or charm) for one piece, the first is used and nothing is charged.
- A Caption passport cover takes 3 names and 3 charms free.
- The customer's choice in the form only helps collect details: at label time the SKU still decides the items (the rule above). When they differ, the label gets the red "ask customer" note as before.
- Meta charges no fee for the form itself; it is a normal bot message (service message: 1,000 free a month per number, then Rs 0.115 each for India, as of Dec 2026).
Owner's decisions to follow the BOT Rule only (18 Dec 2026, apply on numbers where the form is live):
- Every new chat (no message for 12 hours) starts with the BOT Rule start message and its options, whatever the first message is. New customers: Share Order ID, Bulk order, Delivery time, Other queries. Customers who ordered before: Previous order, New order, Bulk order, Delivery time, Other queries.
- The bot asks for the Order ID only: no screenshot request and no example picture. A screenshot the customer sends is still read.
- The form goes after every Order ID (once per order), with the Order ID and any name and charm already typed filled in; the customer checks or changes them in the form. If all details were typed, they are saved first and the form follows to check them.
- The charm chart picture is inside the form, above the charm boxes.
- Previous order opens the form with the last order filled in while its label isn't made; after that the customer gets the query list. New order and Share Order ID open the form on a blank Order ID.
- Other queries: the customer picks the kind (item question, missing item, damaged or wrong item, return or refund, price or offer, design help, something else), types the query, and it goes to the staff as a Needs-staff chat.
- Chats shows each form message with "📋 Order form sent (Fill details)" and its Order ID.

