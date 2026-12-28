import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../../components/ui/overlays";
import LabelPreview, { detailsOf } from "./LabelPreview";
import { ChatButton, CopyIds, PartialNote } from "./notes";

/** One label as it will print. */
export default function PreviewDialog({ page, status, order, chat, skipUnmatched, file, opts, onClose }) {
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>Page {page.page}: print preview</DialogTitle>
          {page.detected_ids?.length > 0 && (
            <div className="text-xs text-muted">
              Label ID: <CopyIds ids={page.detected_ids} />
            </div>
          )}
          {status === "matched" && <PartialNote page={page} />}
          <div>
            <ChatButton chat={chat} page={`preview-${page.page}`} />
          </div>
          <DialogDescription>
            {order
              ? `Order ${order.order_id}`
              : status === "removed"
                ? "Details removed: no box on this label."
                : skipUnmatched
                  ? "No order: this label prints without a box (Skip unmatched pages is on)."
                  : "No order: this label gets a red ORDER NOT FOUND box."}
          </DialogDescription>
        </DialogHeader>
        <LabelPreview
          file={file}
          page={page.page}
          opts={opts}
          details={
            order
              ? detailsOf(order, page, status === "needs_review")
              : status === "removed" || skipUnmatched
                ? null
                : { not_found: true, id: page.detected_ids[0] || "" }
          }
        />
      </DialogContent>
    </Dialog>
  );
}
