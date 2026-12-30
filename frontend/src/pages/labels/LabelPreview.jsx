import { useEffect, useState } from "react";
import { previewLabel } from "../../lib/api";
import { Spinner } from "../../components/ui/primitives";
import { cn } from "../../lib/utils";

const DETAIL_KEYS = ["product_name", "caption", "charm", "colour", "quantity", "notes"];
// the server picks this label's name from a bulk order, the same way it does for the download
export const detailsOf = (order, page, check = false) =>
  order
    ? { ...Object.fromEntries(DETAIL_KEYS.map((k) => [k, order[k] || ""])), order_id: order.order_id || "", piece: page.piece || 0, pieces: page.pieces || 0, share: page.share || "", check }
    : null;

/** The label page as it will print, with `details` in its box (or a red "not found" box, or no box). */
export default function LabelPreview({ file, page, opts, details, className }) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const key = JSON.stringify(details ?? null);
  useEffect(() => {
    const controller = new AbortController();
    let made = "";
    setBusy(true);
    const t = setTimeout(async () => {
      try {
        const blob = await previewLabel(file, page, opts, details, controller.signal);
        made = URL.createObjectURL(blob);
        setUrl((old) => {
          if (old) URL.revokeObjectURL(old);
          return made;
        });
        setError("");
      } catch (e) {
        if (!controller.signal.aborted) setError("Couldn't make the preview. Try again.");
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    }, 450);
    return () => {
      clearTimeout(t);
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [file, page, opts.position, key]);
  useEffect(() => () => url && URL.revokeObjectURL(url), [url]);
  return (
    <div className={cn("relative grid min-h-48 place-items-center rounded-xl border border-line bg-sand/50 p-2", className)} data-testid="label-preview">
      {url && <img src={url} alt={`Page ${page} as it will print`} className={cn("max-h-[60vh] w-auto rounded border border-line bg-white", busy && "opacity-60")} />}
      {busy && <Spinner className="absolute h-6 w-6" />}
      {error && !busy && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}
