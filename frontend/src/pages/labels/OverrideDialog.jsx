import { useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowCounterClockwise, CheckCircle, MagnifyingGlass, PencilSimple, Plus } from "@phosphor-icons/react";
import { createOrder, errorMessage, getOrders, updateOrder } from "../../lib/api";
import { Input, Label, Spinner } from "../../components/ui/primitives";
import {
  ConfirmDialog, Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, Tabs, TabsContent, TabsList, TabsTrigger,
} from "../../components/ui/overlays";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import LabelPreview, { detailsOf } from "./LabelPreview";
import { CopyIds } from "./notes";

const NL = String.fromCharCode(10);

/** The order a label prints: pick another one, change its details, or write a new one. */
export default function OverrideDialog({ page, orders, currentId, current, file, opts, startTab, onPick, onClear, onClose, onCreated }) {
  const [q, setQ] = useState("");
  const editing = !!current?.id; // this label already has an order: edit that order, don't make a duplicate
  const [draft, setDraft] = useState({
    order_id: current?.order_id || page?.detected_ids?.[0] || "",
    product_name: current?.product_name || "",
    colour: current?.colour || "",
    charm: current?.charm || "",
    quantity: current?.quantity || "",
    notes: current?.notes || "",
    caption: current?.caption || "",
  });
  const [saving, setSaving] = useState(false);
  const [confirmSave, setConfirmSave] = useState(false);

  // the newest orders until something is typed; the server then looks through all of them
  const [found, setFound] = useState(null);
  const search = q.trim().replace(/^od(?=\d)/i, ""); // orders are saved without Flipkart's OD
  useEffect(() => {
    setFound(null);
    if (!search) return undefined;
    let current = true;
    const t = setTimeout(() => {
      getOrders({ q: search, limit: 50 })
        .then((r) => current && setFound(r.list))
        .catch((e) => {
          if (!current) return;
          setFound([]);
          toast.error(errorMessage(e, "Could not search orders"));
        });
    }, 300);
    return () => {
      current = false;
      clearTimeout(t);
    };
  }, [search]);
  const filtered = search ? found || [] : orders;

  const create = async () => {
    if (!draft.order_id.trim()) return toast.error("Order ID is required");
    setSaving(true);
    try {
      if (editing) {
        const updated = await updateOrder(current.id, draft);
        toast.success(`Order ${updated.order_id} updated`);
        onCreated(updated);
      } else {
        const created = await createOrder({ ...draft, source: "manual" });
        toast.success("Order created and assigned to this page");
        onCreated(created);
      }
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={!!page} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-5xl">
        <DialogHeader>
          <DialogTitle>Page {page?.page}: choose an order</DialogTitle>
          <DialogDescription>
            {page?.detected_ids?.length ? (
              <>
                Detected ID: <CopyIds ids={page.detected_ids} />
              </>
            ) : (
              "No order ID was detected on this page."
            )}
          </DialogDescription>
        </DialogHeader>

        <Tabs defaultValue={startTab || (editing || !orders.length ? "new" : "pick")}>
          <TabsList>
            <TabsTrigger value="pick" data-testid="override-tab-pick">
              Pick existing
            </TabsTrigger>
            <TabsTrigger value="new" data-testid="override-tab-new">
              {editing ? "Edit details" : "New order"}
            </TabsTrigger>
          </TabsList>
          <TabsContent value="pick">
            <div className="relative">
              <MagnifyingGlass size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
              <Input
                data-testid="override-search-input"
                placeholder="Search by customer name, order ID, name, charm or phone"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                className="pl-9"
              />
            </div>
            <ul className="mt-3 max-h-72 divide-y divide-line overflow-y-auto rounded-xl border border-line">
              {filtered.length === 0 && <li className="p-4 text-center text-sm text-muted">{search && !found ? "Searching…" : "No orders found"}</li>}
              {filtered.map((o) => (
                <li key={o.id}>
                  <button
                    data-testid={`override-pick-${o.id}`}
                    onClick={() => onPick(o)}
                    className={cn(
                      "flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-forest-50",
                      currentId === o.id && "bg-forest-50"
                    )}
                  >
                    <span className="min-w-0">
                      <span className="block truncate font-mono text-sm">{o.order_id || "—"}</span>
                      <span className="block truncate text-xs text-muted">
                        {[o.buyer_name && `Customer: ${o.buyer_name}`, o.product_name, o.charm, o.notes].filter(Boolean).join(" · ") || "No details"}
                      </span>
                    </span>
                    {currentId === o.id && <CheckCircle size={18} weight="fill" className="shrink-0 text-forest" />}
                  </button>
                </li>
              ))}
            </ul>
            {currentId && (
              <Button variant="ghost" size="sm" className="mt-3" onClick={onClear} data-testid="override-clear-btn">
                <ArrowCounterClockwise size={14} /> Remove manual choice
              </Button>
            )}
          </TabsContent>
          <TabsContent value="new">
            <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div>
            {editing && (
              <p className="mb-3 rounded-lg bg-forest-50 px-3 py-2 text-xs text-forest">
                This label already has order <span className="font-mono">{current.order_id}</span>. Saving updates that order, so the label and the order stay the same.
              </p>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              {[
                ["order_id", "Order ID"],
                ["product_name", "Name on product"],
                ["colour", "Colour"],
                ["charm", "Charm"],
                ["quantity", "Quantity"],
                ["notes", "Notes"],
                ["caption", "Caption (passport cover, one line each, up to 4)"],
              ].map(([k, l]) => (
                <div key={k} className={cn("space-y-1.5", k === "caption" && "sm:col-span-2")}>
                  <Label>{l}</Label>
                  {k === "caption" ? (
                    <textarea
                      data-testid="override-new-caption"
                      rows={3}
                      value={draft.caption}
                      onChange={(e) => setDraft({ ...draft, caption: e.target.value.split(NL).slice(0, 4).join(NL) })}
                      className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm"
                    />
                  ) : (
                    <Input
                      data-testid={`override-new-${k}`}
                      value={draft[k]}
                      onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}
                      className={k === "order_id" ? "font-mono" : ""}
                    />
                  )}
                </div>
              ))}
            </div>
            <div className="mt-4 flex justify-end">
              <Button onClick={() => (editing ? setConfirmSave(true) : create())} disabled={saving} data-testid="override-create-btn">
                {saving ? <Spinner /> : editing ? <PencilSimple size={16} /> : <Plus size={16} />} {editing ? "Save changes" : "Create & assign"}
              </Button>
            </div>
            </div>
            <div>
              <Label>Preview</Label>
              <LabelPreview file={file} page={page.page} opts={opts} details={detailsOf(draft, page)} className="mt-1.5" />
              <p className="mt-1.5 text-xs text-muted">Updates as you type: this is exactly how this label will print.</p>
            </div>
            </div>
            <ConfirmDialog
              open={confirmSave}
              onOpenChange={setConfirmSave}
              testId="override-save"
              title={`Change order ${current?.order_id || ""}?`}
              description="The saved order's details will change everywhere (Orders, Chats, this label)."
              confirmLabel="Save changes"
              onConfirm={create}
            />
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}
