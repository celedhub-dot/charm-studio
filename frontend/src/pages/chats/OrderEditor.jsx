import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Copy, FloppyDisk, PaperPlaneRight, SealCheck, Trash } from "@phosphor-icons/react";
import { confirmExtraCharms, errorMessage, updateOrder } from "../../lib/api";
import { Input, Label, Spinner } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";
import { SourceBadge } from "../../components/common";
import { cn, timeAgo } from "../../lib/utils";

const ORDER_FIELDS = ["order_id", "product_name", "caption", "colour", "charm", "quantity", "notes", "buyer_name"];
export const isBlankOrder = (o) => ORDER_FIELDS.every((k) => !(o[k] || "").trim());

const COMBO_LABEL = /^\s*(wallet|purse|clutch|passport cover|(leather |metal )?key ?chain|(metal |glitter )?pen|diary|bottle|bracelet|kada|chain|rakhi|belt|card holder|luggage tag|sunglasses cover|item)\b[^|]*:/i;
const splitList = (v) => (v || "").split(/\s*[|\n]\s*/).map((x) => x.trim());

/** A bulk order (several names under one Order ID): one line per piece with its own name and charm, in label order.
 *  Saved as "A | B" and "11 (Camera) | 44 (Bow)". Returns null when the order isn't one. */
const SIDES = /^\s*front\s*(?:side)?\s*[:-]\s*(.*?)\s*[,;]\s*back\s*(?:side)?\s*[:-]\s*(.*?)\s*$/i; // "Front: A, Back: B"
function bulkPieces(form) {
  const names = splitList(form.product_name);
  const sided = names.some((n) => SIDES.test(n));
  if ((names.length < 2 && !sided) || names.some((n) => COMBO_LABEL.test(n))) return null;
  if (sided && !form.charm) return { names, charms: null, sides: names.map((n) => (n.match(SIDES) || [n, n, ""]).slice(1, 3)) };
  const charms = splitList(form.charm);
  if (charms.length !== names.length && form.charm) return { names, charms: null }; // one charm for all pieces
  return { names, charms: names.map((_, i) => (charms[i] === "-" ? "" : charms[i] || "")) };
}

function BulkPieces({ id, pieces, onChange }) {
  const { names, charms, sides } = pieces;
  const put = (n, c) => onChange({ product_name: n.join(" | "), ...(c && { charm: c.some((x) => x.trim()) ? c.map((x) => x || "-").join(" | ") : "" }) });
  const set = (list, i, v) => list.map((x, k) => (k === i ? v.replace(/[|\n]/g, " ") : x));
  return (
    <div className="space-y-1" data-testid={`order-pieces-${id}`}>
      <Label className="text-[10px]">Pieces ({names.length}): label 1 gets the first line, label 2 the second…</Label>
      {sides && <p className="text-[11px] text-muted">Front and back of each piece. Use " / " for a new line on one side.</p>}
      {sides && sides.map((two, i) => (
        // eslint-disable-next-line react/no-array-index-key
        <div key={i} className="flex items-center gap-1">
          <span className="w-5 shrink-0 text-right text-[11px] tabular-nums text-muted">{i + 1}</span>
          {["Front", "Back"].map((side, k) => (
            <Input key={side} aria-label={`${side} of piece ${i + 1}`} placeholder={side} value={two[k]} title={two[k]}
              onChange={(e) => {
                const next = sides.map((x, at) => (at === i ? x.map((y, q) => (q === k ? e.target.value.replace(/[|\n]/g, " ") : y)) : x));
                onChange({ product_name: next.map(([f, b]) => `Front: ${f}, Back: ${b}`).join(" | ") });
              }}
              className="h-8 min-w-0 flex-1 text-sm" data-testid={`piece-${side.toLowerCase()}-${id}-${i + 1}`} />
          ))}
        </div>
      ))}
      {!sides && names.map((name, i) => (
        // eslint-disable-next-line react/no-array-index-key
        <div key={i} className="flex items-center gap-1">
          <span className="w-5 shrink-0 text-right text-[11px] tabular-nums text-muted">{i + 1}</span>
          <Input aria-label={`Name of piece ${i + 1}`} placeholder="Name" value={name} onChange={(e) => put(set(names, i, e.target.value), charms)}
            className="h-8 min-w-0 flex-1 text-sm" data-testid={`piece-name-${id}-${i + 1}`} />
          {charms && (
            <Input aria-label={`Charm of piece ${i + 1}`} placeholder="Charm" value={charms[i]} onChange={(e) => put(names, set(charms, i, e.target.value))}
              className="h-8 min-w-0 flex-1 text-sm" data-testid={`piece-charm-${id}-${i + 1}`} />
          )}
        </div>
      ))}
    </div>
  );
}

/** One saved order of the customer: its details can be changed, sent for confirmation or removed. */
export default function OrderEditor({ order, onSaved, onConfirm, onRemove, comboItem }) {
  const [askRemove, setAskRemove] = useState(false);
  const [form, setForm] = useState(order);
  const [saving, setSaving] = useState(false);
  const synced = useRef(order); // the server values the form was last filled from
  const dirty = ORDER_FIELDS.some((k) => (form[k] || "") !== (order[k] || ""));
  // The thread refreshes every few seconds with fresh objects. Take the server's new values (e.g. the bot just
  // saved the name) unless someone has typed in this card since it was last filled; only the fields they typed
  // in are kept.
  const serverKey = ORDER_FIELDS.map((k) => order[k] || "").join("\u0000");
  const lastKey = useRef(serverKey);
  useEffect(() => {
    if (serverKey === lastKey.current) return;
    lastKey.current = serverKey;
    const typed = ORDER_FIELDS.filter((k) => (form[k] || "") !== (synced.current[k] || ""));
    setForm({ ...order, ...Object.fromEntries(typed.map((k) => [k, form[k]])) });
    synced.current = order;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverKey]);

  const pieces = bulkPieces(form);
  const save = async () => {
    setSaving(true);
    try {
      await updateOrder(order.id, {
        order_id: form.order_id,
        product_name: form.product_name,
        colour: form.colour || "",
        charm: form.charm,
        quantity: form.quantity || "",
        notes: form.notes,
        caption: form.caption || "",
        buyer_name: form.buyer_name || "",
      });
      toast.success("Order saved");
      onSaved();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-2 rounded-xl border border-line bg-white p-3" data-testid={`order-card-${order.id}`}>
      {comboItem && <div className="text-sm font-semibold text-ink">{comboItem}</div>}
      <div className="flex items-center justify-between gap-2">
        <SourceBadge source={order.source} />
        <button
          type="button"
          className="inline-flex items-center gap-1 text-[11px] text-muted hover:text-forest"
          onClick={() => {
            navigator.clipboard?.writeText(form.order_id || "");
            toast.success("Order ID copied");
          }}
          data-testid={`order-copy-${order.id}`}
        >
          <Copy size={12} /> Copy ID
        </button>
        {onRemove && (askRemove ? (
          <span className="inline-flex items-center gap-1 text-[11px]">
            Remove?
            <button type="button" className="rounded bg-danger px-1.5 py-0.5 font-semibold text-white" onClick={() => onRemove(order)} data-testid={`order-remove-yes-${order.id}`}>Yes</button>
            <button type="button" className="rounded border border-line px-1.5 py-0.5" onClick={() => setAskRemove(false)}>No</button>
          </span>
        ) : (
          <button
            type="button"
            className="inline-flex items-center gap-1 text-[11px] text-muted hover:text-danger"
            onClick={() => (isBlankOrder(order) ? onRemove(order) : setAskRemove(true))}
            title={isBlankOrder(order) ? "Remove this empty entry" : "Remove this order"}
            data-testid={`order-remove-${order.id}`}
          >
            <Trash size={12} /> Remove
          </button>
        ))}
      </div>
      {[
        ["order_id", "Order ID", "font-mono"],
        ["product_name", "Name on product", ""],
        ["caption", "Caption (passport cover)", ""],
        ["colour", "Colour", ""],
        ["charm", "Charm", ""],
        ["quantity", "Quantity", ""],
        ["notes", "Notes", ""],
        ["buyer_name", "Customer name (on the order)", ""],
      ].filter(([k]) => !((pieces?.charms || pieces?.sides) && k === "charm" && !order.extra_charms && !order.extra_names)).map(([k, l, cls]) => (
        k === "product_name" && pieces ? (
          <BulkPieces key={k} id={order.id} pieces={pieces} onChange={(v) => setForm({ ...form, ...v })} />
        ) :
        <div key={k} className="space-y-1">
          <Label className="text-[10px]">{k === "charm" && pieces ? "Charm (the same for all pieces)" : l}</Label>
          {k === "caption" ? (
            <textarea
              data-testid={`order-${order.id}-caption`}
              rows={2}
              placeholder="One line each, up to 4"
              value={form.caption || ""}
              onChange={(e) => setForm({ ...form, caption: e.target.value })}
              className="w-full rounded-md border border-line px-2 py-1 text-sm"
            />
          ) : (
            <Input
              data-testid={`order-${order.id}-${k}`}
              value={form[k] || ""}
              onChange={(e) => setForm({ ...form, [k]: e.target.value })}
              className={cn("h-8 text-sm", cls)}
            />
          )}
          {k === "charm" && (order.extra_charms || order.extra_names || (order.extra_pens && !order.extra_paid)) && (
            <div className="rounded-md bg-amber-50 px-2 py-1.5 text-[11px] text-amber-800" data-testid={`order-extra-${order.id}`}>
              + extra {[order.extra_names && `Name: ${order.extra_names}`, order.extra_charms && `Charm: ${order.extra_charms}`, order.extra_pens && !order.extra_paid && `Pen: ${order.extra_pens}`].filter(Boolean).join(" · ")} · waiting for the payment (₹20 a name or charm, ₹40 a pen)
              <div className="mt-1 flex gap-1">
                <button type="button" className="rounded bg-forest px-1.5 py-0.5 font-semibold text-white"
                  onClick={async () => { try { await confirmExtraCharms(order.id, true); toast.success("Payment confirmed: the label shows the extra as paid"); onSaved(); } catch (e) { toast.error(errorMessage(e)); } }}
                  data-testid={`order-extra-confirm-${order.id}`}>Payment confirmed</button>
                <button type="button" className="rounded border border-amber-300 px-1.5 py-0.5"
                  onClick={async () => { try { await confirmExtraCharms(order.id, false); toast.success("Extra dropped"); onSaved(); } catch (e) { toast.error(errorMessage(e)); } }}
                  data-testid={`order-extra-drop-${order.id}`}>Drop</button>
              </div>
            </div>
          )}
        </div>
      ))}
      {dirty && (
        <Button size="sm" className="w-full" disabled={saving} onClick={save} data-testid={`order-save-${order.id}`}>
          {saving ? <Spinner /> : <FloppyDisk size={14} />} Save changes
        </Button>
      )}
      {onConfirm && (
        <div className="flex items-center justify-between gap-2 border-t border-line pt-2">
          <span className="text-[11px] text-muted" data-testid={`order-confirmed-${order.id}`}>
            {order.confirmed_at ? (
              <span className="inline-flex items-center gap-1 text-forest">
                <SealCheck size={13} weight="fill" /> Confirmed {timeAgo(order.confirmed_at)}
              </span>
            ) : (
              "Not confirmed yet"
            )}
          </span>
          <Button size="sm" variant="outline" disabled={dirty} title={dirty ? "Save your changes first" : ""} onClick={() => onConfirm(order)} data-testid={`order-confirm-${order.id}`}>
            <PaperPlaneRight size={13} /> {order.confirmed_at ? "Send again" : "Send confirmation"}
          </Button>
        </div>
      )}
    </div>
  );
}
