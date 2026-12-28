import { useState } from "react";
import { toast } from "sonner";
import { bulkOrders, errorMessage } from "../../lib/api";
import { Input } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";

const COMBO_TYPES = ["Wallet", "Purse", "Clutch", "Passport cover", "Leather keychain", "Metal keychain",
  "Luggage tag", "Sunglasses cover", "Card holder", "Pen", "Metal pen", "Glitter pen", "Diary", "Bottle", "Bracelet", "Kada",
  "Neck chain", "Rakhi", "Other"];
const EMPTY_COMBO_ITEM = { item: "", product_name: "", charm: "", colour: "", quantity: "", caption: "", notes: "" };

/** A new order of several items under one Order ID. */
export default function ComboOrderForm({ contact, orders, onSaved, onClose }) {
  const [orderId, setOrderId] = useState("");
  const [items, setItems] = useState([EMPTY_COMBO_ITEM, EMPTY_COMBO_ITEM]);
  const [saving, setSaving] = useState(false);
  const patchItem = (index, field, value) => setItems((rows) =>
    rows.map((row, i) => i === index ? { ...row, [field]: value } : row));

  const save = async () => {
    const id = orderId.trim();
    if (!id || items.some((item) => !item.item)) {
      toast.error("Enter an order ID and select every item type.");
      return;
    }
    if (orders.some((order) => order.channel === contact.number_label &&
        order.order_id?.trim().toUpperCase() === id.toUpperCase())) {
      toast.error("This order ID is already saved in this chat.");
      return;
    }
    setSaving(true);
    try {
      await bulkOrders(items.map(({ item, notes, ...fields }) => ({
        ...fields, order_id: id, source: "manual", customer_phone: contact.customer_phone,
        channel: contact.number_label, notes: [`Item: ${item}`, notes.trim()].filter(Boolean).join("; "),
      })));
      toast.success("Combo order saved");
      onSaved();
      onClose();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't save the combo order"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3 rounded-xl border border-line bg-white p-3">
      <h3 className="text-sm font-semibold">New combo order</h3>
      <label className="block space-y-1 text-xs">
        <span>Order ID</span>
        <Input value={orderId} onChange={(event) => setOrderId(event.target.value)} disabled={saving} />
      </label>
      {items.map((item, index) => (
        <fieldset key={index} disabled={saving} className="space-y-2 rounded-md border border-line p-2">
          <legend className="px-1 text-xs font-medium">Item {index + 1}</legend>
          <label className="block space-y-1 text-xs">
            <span>Product type</span>
            <select value={item.item} onChange={(event) => patchItem(index, "item", event.target.value)}
              className="w-full rounded-md border border-line bg-white p-2 text-sm">
              <option value="">Select product type</option>
              {COMBO_TYPES.map((type) => <option key={type}>{type}</option>)}
            </select>
          </label>
          {[["product_name", "Name on product"], ["charm", "Charm"], ["colour", "Colour"],
            ["quantity", "Quantity"], ...(item.item === "Passport cover" ? [["caption", "Caption"]] : []),
            ["notes", "Notes"]].map(([field, label]) => (
            <label key={field} className="block space-y-1 text-xs">
              <span>{label}</span>
              {field === "caption"
                ? <textarea className="w-full rounded-md border border-line p-2" value={item[field]}
                  onChange={(event) => patchItem(index, field, event.target.value)} />
                : <Input value={item[field]} onChange={(event) => patchItem(index, field, event.target.value)} />}
            </label>
          ))}
          {items.length > 2 && <Button size="sm" variant="ghost"
            onClick={() => setItems((rows) => rows.filter((_, i) => i !== index))}>Remove item</Button>}
        </fieldset>
      ))}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" disabled={saving}
          onClick={() => setItems((rows) => [...rows, EMPTY_COMBO_ITEM])}>Add item</Button>
        <Button size="sm" disabled={saving} onClick={save}>{saving ? "Saving…" : "Save combo"}</Button>
        <Button size="sm" variant="ghost" disabled={saving} onClick={onClose}>Cancel</Button>
      </div>
    </div>
  );
}
