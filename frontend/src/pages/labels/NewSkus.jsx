import { useState } from "react";
import { Plus } from "@phosphor-icons/react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../../components/ui/overlays";
import { Button } from "../../components/ui/button";
import ProductListingDialog from "../../components/ProductListingDialog";

/** The SKUs on these labels that aren't in Products yet, and the form that adds one. */
export default function NewSkus({ skus, setSkus, open, setOpen, canAdd }) {
  const [addSku, setAddSku] = useState(null);
  return (
    <>
      <Dialog open={open && skus.length > 0} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>New SKUs found</DialogTitle>
            <DialogDescription>
              {canAdd
                ? "These SKUs aren't in Products yet. Add what each one holds before you download, so its labels print the right names."
                : "These SKUs aren't in Products yet. Ask someone with access to Products & SKUs to add them before you download."}
            </DialogDescription>
          </DialogHeader>
          <ul className="max-h-[60vh] divide-y divide-line overflow-y-auto" data-testid="new-skus-popup">
            {skus.map((s) => (
              <li key={`${s.marketplace}-${s.sku}`} className="flex items-center justify-between gap-3 py-3">
                <div className="min-w-0 text-sm">
                  <div className="break-words font-semibold">{s.sku}</div>
                  <div className="break-words text-xs text-muted">{s.title}</div>
                  <div className="text-xs text-muted">
                    {s.marketplace === "flipkart" ? "Flipkart" : "Meesho"} · label {s.pages.slice(0, 8).join(", ")}{s.pages.length > 8 ? ` and ${s.pages.length - 8} more` : ""}
                  </div>
                </div>
                {canAdd && (
                  <Button size="sm" onClick={() => setAddSku(s)} data-testid={`label-sku-add-${s.sku}`}>
                    <Plus size={14} /> Add
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </DialogContent>
      </Dialog>
      <ProductListingDialog
        open={!!addSku}
        onOpenChange={(v) => !v && setAddSku(null)}
        initial={addSku && { sku: addSku.sku, marketplace: addSku.marketplace, title: addSku.title }}
        onSaved={() => {
          const done = addSku;
          if (done) setSkus((list) => list.filter((x) => x.sku !== done.sku || x.marketplace !== done.marketplace));
        }}
      />
    </>
  );
}
