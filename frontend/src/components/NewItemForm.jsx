import { useState } from "react";
import { toast } from "sonner";
import { Plus } from "@phosphor-icons/react";
import { addItem, errorMessage } from "../lib/api";
import { Input, Label, Spinner } from "./ui/primitives";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter, SimpleSelect } from "./ui/overlays";
import { Button } from "./ui/button";
import { CategorySelect, ColourPicker } from "./ItemColours";

const YES_NO = [
  { value: "yes", label: "Yes" },
  { value: "no", label: "No" },
];
const CHARMS = [0, 1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: n === 0 ? "No charm" : `${n} charm${n > 1 ? "s" : ""}` }));
const ENGRAVING = [
  { value: "none", label: "Not Required" },
  { value: "leather", label: "Leather Strip" },
  { value: "direct", label: "Direct on Product" },
];
const EMPTY = { name: "", name_required: "yes", charms: "1", engraving: "leather", category: "", colours: [] };

// A new item for the product list: its name, whether a name goes on it, charms included and how it is engraved.
// Once added it shows in every item list (SKU items, Item 1 / Item 2...). `onAdded` gets the saved item.
export function NewItemFields({ onAdded, compact = false, colours = null, onColours }) {
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const noName = form.name_required === "no";

  const save = async () => {
    setBusy(true);
    try {
      const d = await addItem({
        name: form.name.trim(),
        name_required: !noName,
        charms: noName ? 0 : Number(form.charms),
        engraving: noName ? "none" : form.engraving,
        category: form.category,
        colours: form.colours,
      });
      toast.success(`${d.name} added: ${d.name_required ? "name" : "no name"}, ${d.charms} charm${d.charms === 1 ? "" : "s"}, ${d.engraving}`);
      setForm(EMPTY);
      onAdded?.(d);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={compact ? "grid gap-3 rounded-xl border border-line p-3" : "grid gap-4"} data-testid="new-item-form">
      <div className="space-y-1.5">
        <Label htmlFor="new-item-name">Item name</Label>
        <Input id="new-item-name" data-testid="new-item-name" placeholder="e.g. Royal Wallet" value={form.name}
               onChange={(e) => setForm({ ...form, name: e.target.value })} />
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-1.5">
          <Label>Name on product</Label>
          <SimpleSelect value={form.name_required} onValueChange={(v) => setForm({ ...form, name_required: v })} options={YES_NO} testId="new-item-name-required" />
        </div>
        <div className="space-y-1.5">
          <Label>Charm</Label>
          <SimpleSelect value={noName ? "0" : form.charms} onValueChange={(v) => setForm({ ...form, charms: v })} options={CHARMS} testId="new-item-charms"
                        className={noName ? "pointer-events-none opacity-50" : ""} />
        </div>
        <div className="space-y-1.5">
          <Label>Engraving category</Label>
          <SimpleSelect value={noName ? "none" : form.engraving} onValueChange={(v) => setForm({ ...form, engraving: v })} options={ENGRAVING} testId="new-item-engraving"
                        className={noName ? "pointer-events-none opacity-50" : ""} />
        </div>
      </div>
      {colours && (
        <>
          <div className="space-y-1.5">
            <Label>Main category</Label>
            <CategorySelect data={colours} value={form.category} onChange={(v) => setForm((f) => ({ ...f, category: v }))} onData={onColours} />
          </div>
          <div className="space-y-1.5">
            <Label>Colours available</Label>
            <ColourPicker value={form.colours} onChange={(v) => setForm((f) => ({ ...f, colours: v }))} palette={colours.colours} />
          </div>
        </>
      )}
      {noName && <p className="text-xs text-muted">No name on the product: no charm and nothing to engrave.</p>}
      <div className="flex justify-end">
        <Button type="button" onClick={save} disabled={busy || form.name.trim().length < 2 || (!!colours && !form.category)} data-testid="new-item-add">
          {busy ? <Spinner /> : <Plus size={16} />} Add item
        </Button>
      </div>
    </div>
  );
}

export default function NewItemDialog({ open, onOpenChange, onAdded, colours, onColours }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl" data-testid="new-item-dialog">
        <DialogHeader>
          <DialogTitle>New item</DialogTitle>
          <DialogDescription>Add an item to the product list. It shows in every item list, so it can be picked for any SKU.</DialogDescription>
        </DialogHeader>
        <NewItemFields
          colours={colours}
          onColours={onColours}
          onAdded={(d) => {
            onAdded?.(d);
            onOpenChange(false);
          }}
        />
        <DialogFooter />
      </DialogContent>
    </Dialog>
  );
}
