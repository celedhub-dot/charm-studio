import { useState } from "react";
import { toast } from "sonner";
import { ArrowsClockwise } from "@phosphor-icons/react";
import { rereadImage, errorMessage } from "../lib/api";
import { Spinner } from "./ui/primitives";

/** "Read again": reads a chat photo again with the free OCR (then AI) and shows what it found. */
export default function RereadButton({ m, onDone, dark = false }) {
  const [busy, setBusy] = useState(false);
  if (m.kind !== "image" || !m.media_id) return null;
  const run = async (e) => {
    e?.stopPropagation();
    setBusy(true);
    try {
      const r = await rereadImage(m.id);
      if (r.order_id) toast.success(`Read: Order ID ${r.order_id}${r.product ? ` · ${r.product}` : ""}${r.saved ? " (saved for this chat)" : r.already_saved ? " (already saved)" : ""}`);
      else if (r.ai_note === "not an order screenshot") toast.info("This picture isn't an order screenshot");
      else if (r.ai_note === "not read") toast.error("The picture couldn't be read (it may have expired on WhatsApp)");
      else toast.info(r.ai_note.replace(/^\S+\s/, ""));
      onDone?.(r);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <button
      type="button"
      onClick={run}
      disabled={busy}
      title="Read this picture again (free OCR first, then AI)"
      aria-label="Read this picture again"
      className={dark
        ? "inline-flex items-center gap-1 rounded-full p-2 hover:bg-white/10"
        : "mt-1 inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium text-[#1F7A4D] hover:bg-black/5"}
      data-testid={`reread-${m.id}`}
    >
      {busy ? <Spinner className="h-3 w-3" /> : <ArrowsClockwise size={dark ? 20 : 12} />}
      {!dark && "Read again"}
    </button>
  );
}
