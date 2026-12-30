/** Choosing several chats or messages to delete. */
import { Check, Trash, X } from "@phosphor-icons/react";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

/** The tick circle shown on chats and messages while choosing several to delete. */
export function Tick({ on }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "grid h-5 w-5 shrink-0 place-items-center rounded-full border-2 transition-colors",
        on ? "border-[#1DAA61] bg-[#1DAA61] text-white" : "border-[#8696A0] bg-white"
      )}
    >
      {on && <Check size={12} weight="bold" />}
    </span>
  );
}

/** The bar at the top of the list or bottom of a chat while choosing: "3 selected · Select all · Delete · Cancel". */
export function SelectBar({ count, total, onAll, onDelete, onCancel, testId, what }) {
  return (
    <div className="flex items-center gap-2 border-b border-line bg-[#F0F2F5] px-3 py-2 text-[13px]" data-testid={testId}>
      <button type="button" onClick={onCancel} className="rounded p-1 text-[#54656F] hover:bg-black/5" aria-label="Stop selecting" title="Cancel">
        <X size={18} />
      </button>
      <span className="flex-1 font-medium text-[#111b21]">{count} selected</span>
      {onAll && total > 0 && (
        <button type="button" onClick={onAll} className="rounded px-2 py-1 font-medium text-forest hover:bg-forest-50" data-testid={`${testId}-all`}>
          {count === total ? "Select none" : `Select all ${total}`}
        </button>
      )}
      <Button size="sm" variant="destructive" disabled={!count} onClick={onDelete} data-testid={`${testId}-delete`}>
        <Trash size={15} /> Delete {what}
      </Button>
    </div>
  );
}
