import { ArrowCounterClockwise, CheckCircle, Eye, HandPointing, MinusCircle, PencilSimple, Plus, Trash, WarningCircle } from "@phosphor-icons/react";
import { NameOnProduct } from "../../components/common";
import { Badge } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { BulkNote, ChatButton, CopyIds, PartialNote } from "./notes";

const STATUS = {
  matched: { label: "Matched", variant: "default", icon: CheckCircle },
  manual: { label: "Matched (manual)", variant: "accent", icon: HandPointing },
  needs_review: { label: "Needs review", variant: "danger", icon: WarningCircle },
  not_found: { label: "Not found", variant: "danger", icon: WarningCircle },
  no_id: { label: "No ID", variant: "neutral", icon: MinusCircle },
  removed: { label: "No box", variant: "neutral", icon: MinusCircle },
};

/** One label of the PDF: its picture, its Order ID, what will be printed on it, and its buttons. `st` is a key of STATUS. */
export default function PageCard({ p, st, order, chat, onOpen, onPreview, onRemove, onUndo }) {
  const meta = STATUS[st];
  return (
  <div
    role="button"
    tabIndex={0}
    data-testid={`page-card-${p.page}`}
    onClick={() => onOpen(p)}
    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && e.target === e.currentTarget && onOpen(p)}
    className={cn(
      "hover-lift group flex flex-col overflow-hidden rounded-2xl border bg-white text-left shadow-card",
      st === "not_found" ? "border-danger/30" : "border-line"
    )}
  >
    <div className="relative bg-sand/60 p-3">
      <img src={p.thumbnail} alt={`Page ${p.page}`} className="mx-auto max-h-64 rounded-md border border-line bg-white object-contain" />
      <span className="absolute left-3 top-3 rounded-md bg-ink/80 px-2 py-0.5 text-[11px] font-semibold text-white">
        Page {p.page}
      </span>
      <Badge variant={meta.variant} className="absolute right-3 top-3 bg-white shadow-card">
        <meta.icon size={12} weight="fill" /> {meta.label}
      </Badge>
    </div>
    <div className="flex flex-1 flex-col gap-2 p-4">
      <div className="text-xs text-muted">
        {p.detected_ids.length ? (
          <>
            ID <CopyIds ids={p.detected_ids} />
          </>
        ) : (
          "No ID detected"
        )}
      </div>
      {(p.buyer || order?.buyer_name) && (
        <div className="truncate text-xs" data-testid={`page-buyer-${p.page}`}>
          <span className="text-muted">Customer:</span> {p.buyer || order.buyer_name}
        </div>
      )}
      {(st === "matched" || st === "needs_review") && <PartialNote page={p} />}
      {order && <BulkNote page={p} manual={st === "manual"} />}
      {order ? (
        <div className="rounded-xl border border-forest/15 bg-forest-50/60 p-3 text-sm">
          <div className="break-words"><span className="text-muted">Name:</span> <NameOnProduct order={order} /></div>
          {order.caption && <div className="whitespace-pre-line text-xs text-muted">{order.caption}</div>}
          <div className="truncate"><span className="text-muted">Charm:</span> {order.charm || "—"}
            {order.colour && <span className="text-muted"> · {order.colour}</span>}
            {order.quantity && order.quantity !== "1" && <span className="text-muted"> · Qty {order.quantity}</span>}
          </div>
          <div className="truncate"><span className="text-muted">Notes:</span> {order.notes || "—"}</div>
        </div>
      ) : st === "removed" ? (
        <div className="text-xs text-muted">Details removed: this label prints without a box.</div>
      ) : (
        <div className="mt-auto text-xs font-medium text-terracotta-700 group-hover:underline">Click to pick or create an order</div>
      )}
      <div className="mt-auto flex flex-wrap gap-1.5 pt-1" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
        <Button size="sm" variant="outline" onClick={() => onPreview(p)} data-testid={`page-preview-${p.page}`}>
          <Eye size={14} /> Preview
        </Button>
        <ChatButton chat={chat} page={p.page} />
        <Button size="sm" variant="outline" onClick={() => onOpen({ ...p, startTab: "new" })} data-testid={`page-edit-${p.page}`}>
          {order ? <PencilSimple size={14} /> : <Plus size={14} />} {order ? "Edit details" : "Add details"}
        </Button>
        {order && (
          <Button size="sm" variant="ghost" className="text-danger hover:bg-red-50" onClick={() => onRemove(p)} data-testid={`page-remove-${p.page}`}>
            <Trash size={14} /> Remove
          </Button>
        )}
        {st === "removed" && (
          <Button size="sm" variant="ghost" onClick={onUndo} data-testid={`page-undo-${p.page}`}>
            <ArrowCounterClockwise size={14} /> Undo
          </Button>
        )}
      </div>
    </div>
  </div>
  );
}
