import { Link } from "react-router";
import { ChatCenteredText, Check, PaperPlaneRight, PencilSimple, SealCheck, Trash, X } from "@phosphor-icons/react";
import { NameOnProduct, SourceBadge } from "../../components/common";
import { Input, TR, TD } from "../../components/ui/primitives";
import { ConfirmDialog } from "../../components/ui/overlays";
import { Button } from "../../components/ui/button";
import { formatDate } from "../../lib/utils";
import { fromInput, niceDay } from "./dates";

function OrderDate({ order: o }) {
  return (
    <TD className="whitespace-nowrap text-xs" title={`Saved in Custom Label ${formatDate(o.created_at)}`} data-testid={`order-date-${o.id}`}>
      {o.order_date ? (
        <span className="text-ink">{niceDay(fromInput(o.order_date))}</span>
      ) : (
        <span className="text-muted" title="Not found in the chat or on a label yet">—</span>
      )}
    </TD>
  );
}

/** An extra name, charm or pen that waits for its payment. */
function ExtraWaiting({ order: o, can, onExtra }) {
  return (
    <div className="mt-1 rounded-md bg-amber-50 px-1.5 py-1 text-[11px] text-amber-800" data-testid={`extra-charms-${o.id}`}>
      <div title="Extra names and charms are Rs 20 each, extra pens Rs 40 each: added after the payment screenshot is checked">+ extra {[o.extra_names && `Name: ${o.extra_names}`, o.extra_charms && `Charm: ${o.extra_charms}`, o.extra_pens && !o.extra_paid && `Pen: ${o.extra_pens}`].filter(Boolean).join(" · ")} · waiting for payment</div>
      {can("edit") && (
        <div className="mt-1 flex gap-1">
          <button type="button" className="rounded bg-forest px-1.5 py-0.5 font-semibold text-white" onClick={() => onExtra(o, true)} data-testid={`extra-confirm-${o.id}`}>Payment confirmed</button>
          <button type="button" className="rounded border border-amber-300 px-1.5 py-0.5" onClick={() => onExtra(o, false)} data-testid={`extra-drop-${o.id}`}>Drop</button>
        </div>
      )}
    </div>
  );
}

/** One saved order in the table. */
export function OrderRow({ order: o, owner, can, onEdit, onExtra, onConfirm, onDelete }) {
  return (
    <TR data-testid={`order-row-${o.id}`}>
      <TD className="whitespace-nowrap pl-5 font-mono text-xs">
        <span className="inline-flex items-center gap-1">
          {o.order_id || "—"}
          {o.bulk && (
            <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800" title={o.bulk} data-testid={`order-bulk-${o.id}`}>Bulk</span>
          )}
          {o.confirmed_at && (
            <SealCheck size={14} weight="fill" className="text-forest" title={`Confirmation sent ${formatDate(o.confirmed_at)}`} data-testid={`order-confirmed-icon-${o.id}`} />
          )}
        </span>
      </TD>
      <TD className="max-w-[200px]" title={o.product_name}>
        <span className={/ pencils?(, paid)?\)/.test(o.product_name) ? "" : "line-clamp-3"}><NameOnProduct order={o} /></span>
        {o.caption && <span className="mt-0.5 block whitespace-pre-line text-[11px] text-muted" title="Caption">{o.caption}</span>}
      </TD>
      <TD className="max-w-[90px]">{o.colour || <span className="text-muted">—</span>}</TD>
      <TD className="max-w-[150px]">
        {o.charm || <span className="text-muted">—</span>}
        {(o.extra_charms || o.extra_names || (o.extra_pens && !o.extra_paid)) && (
          <ExtraWaiting order={o} can={can} onExtra={onExtra} />
        )}
      </TD>
      <TD className="tabular-nums">{o.quantity || <span className="text-muted">—</span>}</TD>
      <TD className="max-w-[240px] truncate text-xs" title={o.notes}>
        {o.notes || <span className="text-muted">—</span>}
      </TD>
      <TD className="whitespace-nowrap">
        {o.buyer_name && <div className="max-w-[150px] truncate text-xs" title={o.buyer_name} data-testid={`order-buyer-${o.id}`}>{o.buyer_name}</div>}
        {o.customer_phone ? (
          o.channel ? (
            <Link
              to={`/chats?number=${encodeURIComponent(o.channel)}&phone=${o.customer_phone}`}
              className="inline-flex items-center gap-1 font-mono text-xs text-forest hover:underline"
              title="Open the chat"
              data-testid={`order-chat-link-${o.id}`}
            >
              <ChatCenteredText size={13} /> +{o.customer_phone}
            </Link>
          ) : (
            <span className="font-mono text-xs text-muted">+{o.customer_phone}</span>
          )
        ) : (
          <span className="text-muted">—</span>
        )}
      </TD>
      <TD>
        <SourceBadge source={o.source} />
      </TD>
      <OrderDate order={o} />
      <TD className="pr-5">
        <div className="flex justify-end gap-1">
          {o.customer_phone && (
            <Button
              size="icon"
              variant="ghost"
              onClick={() => onConfirm(o)}
              data-testid={`confirm-order-${o.id}-btn`}
              aria-label="Send confirmation on WhatsApp"
              title={o.confirmed_at ? `Confirmation sent ${formatDate(o.confirmed_at)}. Send again?` : "Send confirmation on WhatsApp"}
            >
              <PaperPlaneRight size={16} className={o.confirmed_at ? "text-muted" : "text-forest"} />
            </Button>
          )}
          <Button disabled={!can("edit")} size="icon" variant="ghost" onClick={() => onEdit(o)} data-testid={`edit-order-${o.id}-btn`} aria-label="Edit">
            <PencilSimple size={16} />
          </Button>
          {owner && <ConfirmDialog
            testId={`delete-order-${o.id}`}
            title="Delete this order?"
            description={`Order ${o.order_id || ""} will be removed permanently.`}
            confirmLabel="Delete"
            onConfirm={() => onDelete(o.id)}
            trigger={
              <Button size="icon" variant="ghost" data-testid={`delete-order-${o.id}-btn`} aria-label="Delete">
                <Trash size={16} className="text-danger" />
              </Button>
            }
          />}
        </div>
      </TD>
    </TR>
  );
}

/** The same order while it is being changed: a box for each value. */
export function EditRow({ order: o, draft, setDraft, onSave, onCancel }) {
  return (
    <TR className="bg-forest-50/40">
      {["order_id", "product_name", "colour", "charm", "quantity", "notes"].map((k, idx) => (
        <TD key={k} className={idx === 0 ? "pl-5" : ""}>
          <Input
            data-testid={`edit-${k}-input`}
            value={draft[k] || ""}
            onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}
            className={k === "quantity" ? "h-9 w-16" : "h-9 min-w-[110px]"}
          />
          {k === "product_name" && (
            <textarea
              data-testid="edit-caption-input"
              rows={2}
              placeholder="Caption (passport cover), one line each"
              value={draft.caption || ""}
              onChange={(e) => setDraft({ ...draft, caption: e.target.value })}
              className="mt-1 w-full min-w-[110px] rounded-md border border-line px-2 py-1 text-xs"
            />
          )}
        </TD>
      ))}
      <TD className="whitespace-nowrap font-mono text-xs text-muted">
        <Input
          data-testid="edit-buyer_name-input"
          placeholder="Customer name"
          value={draft.buyer_name || ""}
          onChange={(e) => setDraft({ ...draft, buyer_name: e.target.value })}
          className="mb-1 h-9 min-w-[110px] font-sans"
        />
        {o.customer_phone ? `+${o.customer_phone}` : "—"}
      </TD>
      <TD>
        <SourceBadge source={o.source} />
      </TD>
      <OrderDate order={o} />
      <TD className="pr-5">
        <div className="flex justify-end gap-1">
          <Button size="icon" variant="ghost" onClick={onSave} data-testid="edit-save-btn" aria-label="Save">
            <Check size={16} className="text-forest" />
          </Button>
          <Button size="icon" variant="ghost" onClick={onCancel} data-testid="edit-cancel-btn" aria-label="Cancel">
            <X size={16} />
          </Button>
        </div>
      </TD>
    </TR>
  );
}
