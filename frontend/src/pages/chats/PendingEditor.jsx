import { useState } from "react";
import { toast } from "sonner";
import { PencilSimple } from "@phosphor-icons/react";
import { createOrder, dropPending, editPending, errorMessage } from "../../lib/api";
import { Input, Label, Spinner } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

const PENDING_SHOW = [["product_name", "Name on product"], ["charm", "Charm"], ["colour", "Colour"],
  ["quantity", "Quantity"], ["notes", "Notes"], ["order_date", "Order date"]];

/** Details that still wait for their Order ID. */
export default function PendingEditor({ order, index, contact, canEdit, onSaved }) {
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ order_id: "", ...order });
  const [saving, setSaving] = useState(false);
  const save = async () => {
    setSaving(true);
    try {
      const fields = Object.fromEntries(["product_name", "charm", "colour", "quantity", "notes"].map((k) => [k, (form[k] || "").trim()]));
      if ((form.order_id || "").trim()) {  // with an Order ID it is a real order: save it, then drop the pending entry
        await createOrder({ ...fields, order_id: form.order_id.trim(), customer_phone: contact.customer_phone,
          channel: contact.number_label, source: "manual" });
        await dropPending(contact.number_label, contact.customer_phone, index);
        toast.success("Saved as an order");
      } else {
        await editPending(contact.number_label, contact.customer_phone, index, fields);
        toast.success("Details saved (still waiting for the Order ID)");
      }
      setEditing(false);
      onSaved();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };
  if (!editing) {
    return (
      <div className="border-t border-line pt-2 text-xs" data-testid={`pending-${index}`}>
        <dl>
          {PENDING_SHOW.filter(([field]) => order[field]).map(([field, label]) => (
            <div key={field} className="flex flex-wrap gap-x-2">
              <dt className="text-muted">{label}</dt><dd className="break-words">{order[field]}</dd>
            </div>
          ))}
        </dl>
        {canEdit && (
          <button type="button" className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-forest hover:underline"
            onClick={() => { setForm({ order_id: "", ...order }); setEditing(true); }} data-testid={`pending-edit-${index}`}>
            <PencilSimple size={12} /> Edit
          </button>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-2 border-t border-line pt-2" data-testid={`pending-form-${index}`}>
      {[["order_id", "Order ID (fill it to save this as an order)", "font-mono"], ["product_name", "Name on product", ""],
        ["charm", "Charm", ""], ["colour", "Colour", ""], ["quantity", "Quantity", ""], ["notes", "Notes", ""]].map(([k, l, cls]) => (
        <div key={k} className="space-y-1">
          <Label className="text-[10px]">{l}</Label>
          <Input data-testid={`pending-${index}-${k}`} value={form[k] || ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })}
            className={cn("h-8 text-sm", cls)} />
        </div>
      ))}
      <div className="flex gap-2">
        <Button size="sm" onClick={save} disabled={saving} data-testid={`pending-save-${index}`}>{saving ? <Spinner /> : null} Save</Button>
        <Button size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={saving}>Cancel</Button>
      </div>
    </div>
  );
}
