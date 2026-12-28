import { Link } from "react-router";
import { toast } from "sonner";
import { ChatCenteredText, Copy } from "@phosphor-icons/react";
import { Button } from "../../components/ui/button";

/** Order IDs printed on the label, each with a copy button (copies exactly what the label prints). */
export function CopyIds({ ids }) {
  return ids.map((id, i) => (
    <span key={id} className="inline-flex items-center gap-0.5">
      {i > 0 && <span className="text-muted">, </span>}
      <span className="font-mono text-ink">{id}</span>
      <button
        type="button"
        title={`Copy ${id}`}
        aria-label={`Copy order ID ${id}`}
        data-testid={`copy-id-${id}`}
        className="rounded p-0.5 text-muted hover:bg-sand hover:text-ink"
        onClick={(e) => {
          e.stopPropagation();
          navigator.clipboard?.writeText(id).then(() => toast.success(`Copied ${id}`), () => toast.error("Could not copy"));
        }}
        onKeyDown={(e) => e.stopPropagation()}
      >
        <Copy size={13} />
      </button>
    </span>
  ));
}

/** Meesho: the customer gave only the first 8+ digits of the Order ID and the label's ID starts with all of them. */
export function PartialNote({ page }) {
  if (!page?.match_digits) return null;
  return (
    <div className="rounded-md bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-800" data-testid={`partial-${page.page}`}>
      Confirmed: the customer gave the first {page.match_digits} digits ({page.match_order_id}) and this label's Order ID starts with them.
    </div>
  );
}

/** Opens the customer's chat in a new tab, so the uploaded labels stay here. */
export function ChatButton({ chat, page }) {
  if (!chat) return null;
  return (
    <Button size="sm" variant="outline" asChild>
      <Link to={"/chats?" + new URLSearchParams({ phone: chat.phone, number: chat.number })} target="_blank" rel="noopener" data-testid={`page-chat-${page}`}>
        <ChatCenteredText size={14} /> Open chat
      </Link>
    </Button>
  );
}

/** A bulk order: which of its names this label gets, or why it shows them all. */
export function BulkNote({ page, manual }) {
  if (page?.check_names && !manual)
    return (
      <div className="rounded-md bg-red-50 px-2 py-1 text-xs font-medium text-danger" data-testid={`check-names-${page.page}`}>
        This order has more than one name, and the number of names doesn't match its labels in this PDF. All names print on this label: please check.
      </div>
    );
  if (!(page?.pieces > 1)) return null;
  return (
    <div className="text-xs text-muted" data-testid={`piece-${page.page}`}>
      Label {page.piece} of {page.pieces} in this order{manual ? ": if the order has one name per label, only this label's name prints" : ""}
    </div>
  );
}
