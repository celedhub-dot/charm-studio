import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { FloppyDisk, PencilSimple, Plus, X } from "@phosphor-icons/react";
import { addMainCategory, errorMessage, saveItemColours } from "../lib/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, Input, Label, Spinner, Table, THead, TBody, TR, TH, TD } from "./ui/primitives";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "./ui/overlays";
import { Button } from "./ui/button";

const selectClass = "h-10 w-full rounded-lg border border-line bg-white px-2 text-sm";
const same = (a, b) => a.trim().toLowerCase() === b.trim().toLowerCase();

/** Tick every colour the item comes in; a colour that isn't there can be typed. No colour ticked = not required. */
export function ColourPicker({ value, onChange, palette }) {
  const [typed, setTyped] = useState("");
  const all = [...palette, ...value.filter((v) => !palette.some((p) => same(p, v)))];
  const has = (c) => value.some((v) => same(v, c));
  const toggle = (c) => onChange(has(c) ? value.filter((v) => !same(v, c)) : [...value, c]);
  const add = () => {
    const c = typed.trim().replace(/\s+/g, " ");
    if (!c) return;
    if (/[,:|]/.test(c)) return toast.error("Add colours one by one.");
    if (!has(c)) onChange([...value, all.find((x) => same(x, c)) || c]);
    setTyped("");
  };
  return (
    <div className="space-y-2" data-testid="colour-picker">
      <div className="flex flex-wrap gap-1.5">
        {all.map((c) => (
          <label
            key={c}
            className={`flex cursor-pointer items-center gap-1.5 rounded-lg border px-2 py-1 text-sm ${has(c) ? "border-forest bg-forest-50 text-forest" : "border-line text-ink"}`}
          >
            <input type="checkbox" checked={has(c)} onChange={() => toggle(c)} data-testid={`colour-${c}`} />
            {c}
          </label>
        ))}
      </div>
      <div className="flex gap-2">
        <Input
          placeholder="Another colour, e.g. Orange"
          aria-label="Another colour"
          value={typed}
          maxLength={40}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }}
          data-testid="colour-new"
        />
        <Button type="button" variant="outline" onClick={add} disabled={!typed.trim()} data-testid="colour-add">
          <Plus size={14} /> Add
        </Button>
      </div>
      <p className="text-xs text-muted">{value.length ? `${value.length} selected` : "None selected: colour is not required, and no colour is printed for this item."}</p>
    </div>
  );
}

function CategoryDialog({ open, onOpenChange, extras, onSaved }) {
  const EMPTY = { title: "", names: 1, charms: 0, extras: "none", colour: true };
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (open) setForm(EMPTY);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const save = async () => {
    setBusy(true);
    try {
      const d = await addMainCategory({ ...form, title: form.title.trim() });
      toast.success(`${form.title.trim()} added`);
      onSaved(d, form.title.trim());
      onOpenChange(false);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const count = (key, label) => (
    <div className="space-y-1.5">
      <Label htmlFor={`category-${key}`}>{label}</Label>
      <select id={`category-${key}`} className={selectClass} value={form[key]} onChange={(e) => setForm({ ...form, [key]: Number(e.target.value) })}>
        {[0, 1, 2, 3].map((n) => (
          <option key={n} value={n}>
            {n}
          </option>
        ))}
      </select>
    </div>
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent data-testid="category-dialog">
        <DialogHeader>
          <DialogTitle>New main category</DialogTitle>
          <DialogDescription>It can then be picked for any item. It is also a choice in the customer's order form once that is published.</DialogDescription>
        </DialogHeader>
        <div className="space-y-1.5">
          <Label htmlFor="category-title">Category name</Label>
          <Input id="category-title" maxLength={30} placeholder="e.g. Bottle" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} data-testid="category-title" />
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {count("names", "Names included")}
          {count("charms", "Charms included")}
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="category-extras">Extra name or charm</Label>
          <select id="category-extras" className={selectClass} value={form.extras} onChange={(e) => setForm({ ...form, extras: e.target.value })}>
            {["none", "name", "paid", "sides"].map((k) => (
              <option key={k} value={k}>
                {extras?.[k] || k}
              </option>
            ))}
          </select>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={form.colour} onChange={(e) => setForm({ ...form, colour: e.target.checked })} /> Ask the colour in the order form
        </label>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="button" onClick={save} disabled={busy || form.title.trim().length < 2} data-testid="category-save">
            {busy ? <Spinner /> : <Plus size={16} />} Add category
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** The main category of an item, with "+ New category" beside it. */
export function CategorySelect({ data, value, onChange, onData, emptyLabel = "Choose a category" }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex gap-2">
      <select className={selectClass} aria-label="Main category" value={value} onChange={(e) => onChange(e.target.value)} data-testid="item-category">
        <option value="">{emptyLabel}</option>
        {(data?.categories || []).map((c) => (
          <option key={c.title} value={c.title}>
            {c.title}
          </option>
        ))}
      </select>
      <Button type="button" variant="outline" className="shrink-0" onClick={() => setOpen(true)} data-testid="category-new">
        <Plus size={14} /> New category
      </Button>
      <CategoryDialog
        open={open}
        onOpenChange={setOpen}
        extras={data?.extras}
        onSaved={(d, title) => {
          onData(d);
          onChange(d.categories.find((c) => same(c.title, title))?.title || title);
        }}
      />
    </div>
  );
}

/** An item sold as a box of pencils: how many are in it, and what a second name costs. */
function BoxOfPieces({ category }) {
  if (!category?.pieces) return null;
  const rows = [
    ["Pieces in one box", `${category.pieces} pencils`],
    ["Name", "1 name a box"],
    ["Charm", "No"],
    ["Extra name", category.extras === "name" ? "Rs 20 each, with number of pencils" : "No"],
  ];
  return (
    <dl className="rounded-lg border border-line px-3 py-2 text-sm" data-testid="box-of-pieces">
      {rows.map(([what, value]) => (
        <div key={what} className="flex gap-3 py-0.5">
          <dt className="w-36 shrink-0 text-muted">{what}</dt>
          <dd className="font-medium text-ink">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Change an item's main category and colours. `item` is a row of getItemColours().items; null = closed. */
export function ItemColourDialog({ item, data, onClose, onData }) {
  const [category, setCategory] = useState("");
  const [colours, setColours] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!item) return;
    setCategory(item.category || "");
    setColours(item.colours);
  }, [item]);
  const asked = data?.categories.find((c) => c.title === category)?.colour;
  const save = async () => {
    setBusy(true);
    try {
      onData(await saveItemColours({ name: item.name, category, colours }));
      toast.success(`${item.name}: ${colours.length ? `${colours.length} colour${colours.length > 1 ? "s" : ""}` : "colour not required"}`);
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={!!item} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-xl" data-testid="item-colour-dialog">
        <DialogHeader>
          <DialogTitle>{item?.name}</DialogTitle>
          <DialogDescription>
            Tick every colour this item comes in. A customer's colour that isn't ticked prints as Check Colour in red on the label.
            {item?.also.length ? ` Also used for ${item.also.join(", ")}.` : ""}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-1.5">
          <Label>Main category</Label>
          <CategorySelect data={data} value={category} onChange={setCategory} onData={onData} />
        </div>
        <BoxOfPieces category={data?.categories.find((c) => c.title === category)} />
        <div className="space-y-1.5">
          <Label>Colours available</Label>
          <ColourPicker value={colours} onChange={setColours} palette={data?.colours || []} />
        </div>
        {category && colours.length > 0 && !asked && (
          <p className="text-xs text-muted">The order form doesn't ask the colour for {category}. Turn it on in Settings, Bot setting (Colour in form).</p>
        )}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="button" onClick={save} disabled={busy || !category} data-testid="item-colour-save">
            {busy ? <Spinner /> : <FloppyDisk size={16} />} Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function ColourList({ item }) {
  if (!item || item.state === "unset") return <span className="text-muted">Not set: printed as the customer gives it</span>;
  if (item.state === "none") return <span className="text-muted">Not required</span>;
  return (
    <span>
      {item.colours.map((c) => c.replace("/", " / ")).join(", ")}
      {!item.own && <span className="text-muted"> (all of its category's colours, not set for this item yet)</span>}
    </span>
  );
}

// Products & SKUs: every item with its main category and the colours it comes in, filled by the team.
export default function ItemColours({ data, onData }) {
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState(null);
  const [newOpen, setNewOpen] = useState(false);
  const shown = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return (data?.items || []).filter((i) => {
      if (category && i.category !== (category === "-" ? "" : category)) return false;
      const text = [i.name, ...i.also, i.category, ...i.colours].join(" ").toLowerCase();
      return words.every((w) => text.includes(w));
    });
  }, [data, category, q]);

  const boxes = Object.fromEntries((data?.categories || []).map((c) => [c.title, c.pieces]));

  return (
    <Card data-testid="item-colours">
      <CardHeader>
        <CardTitle>Items, main categories and colours {data ? `(${data.items.length})` : ""}</CardTitle>
        <CardDescription>
          The colours each item comes in. The label prints the customer's colour when it is in this list, otherwise Check Colour in red.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {!data ? (
          <Spinner />
        ) : (
          <>
            {data.form_waiting && (
              <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900" data-testid="form-waiting">
                Labels use these lists right away. Customers see changed colours and categories in the order form after Settings, Bot setting, Publish the draft.
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <select className="h-10 rounded-lg border border-line bg-white px-2 text-sm" aria-label="Show category" value={category} onChange={(e) => setCategory(e.target.value)} data-testid="colour-filter">
                <option value="">All categories</option>
                {data.categories.map((c) => (
                  <option key={c.title} value={c.title}>
                    {c.title}
                  </option>
                ))}
                {data.items.some((i) => !i.category) && <option value="-">No category yet</option>}
              </select>
              <Input className="min-w-[12rem] flex-1" placeholder="Search item or colour" value={q} onChange={(e) => setQ(e.target.value)} data-testid="colour-search" />
              {(q || category) && (
                <Button
                  variant="ghost"
                  onClick={() => {
                    setQ("");
                    setCategory("");
                  }}
                >
                  <X size={14} /> Clear
                </Button>
              )}
              <Button variant="outline" onClick={() => setNewOpen(true)} data-testid="colours-new-category">
                <Plus size={14} /> New category
              </Button>
            </div>
            <div className="max-h-80 overflow-auto">
              <Table>
                <THead>
                  <TR>
                    <TH>Main category</TH>
                    <TH>Item</TH>
                    <TH>Colours available</TH>
                    <TH />
                  </TR>
                </THead>
                <TBody>
                  {shown.map((i) => (
                    <TR key={i.name} data-testid={`item-row-${i.name}`}>
                      <TD className="whitespace-nowrap">{i.category || <span className="text-muted">No category yet</span>}</TD>
                      <TD className="font-medium">
                        {i.name}
                        {i.also.length > 0 && <span className="block text-xs font-normal text-muted">also {i.also.join(", ")}</span>}
                        {boxes[i.category] > 0 && <span className="block text-xs font-normal text-muted">1 box = {boxes[i.category]} pencils, 1 name</span>}
                      </TD>
                      <TD className="text-xs">
                        <ColourList item={i} />
                      </TD>
                      <TD className="text-right">
                        <Button size="sm" variant="outline" onClick={() => setEdit(i)} data-testid={`item-edit-${i.name}`}>
                          <PencilSimple size={14} /> Edit
                        </Button>
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
              {!shown.length && (
                <p className="py-3 text-sm text-muted">
                  {category && category !== "-" && !q ? "No items in this category yet. Add one with New Item, or edit an item and pick this category." : "No items match."}
                </p>
              )}
            </div>
          </>
        )}
      </CardContent>
      <ItemColourDialog item={edit} data={data} onClose={() => setEdit(null)} onData={onData} />
      <CategoryDialog
        open={newOpen}
        onOpenChange={setNewOpen}
        extras={data?.extras}
        onSaved={(d, title) => {
          onData(d);
          setQ("");
          setCategory(d.categories.find((c) => same(c.title, title))?.title || "");
        }}
      />
    </Card>
  );
}
