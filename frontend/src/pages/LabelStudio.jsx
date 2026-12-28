import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { ArrowCounterClockwise, DownloadSimple, FileText, MagnifyingGlass, UploadSimple } from "@phosphor-icons/react";
import {
  analyzePdf, annotatePdf, downloadBlob, engravingTxtFromFilled, errorMessage, filenameFromDisposition, getExtractOptions, getOrders,
} from "../lib/api";
import { PageHeader, EmptyState } from "../components/common";
import { Card, CardContent, Badge, Input, Label, Switch, Spinner } from "../components/ui/primitives";
import { ConfirmDialog, SimpleSelect } from "../components/ui/overlays";
import { Button } from "../components/ui/button";
import StickerPreview, { POSITIONS } from "../components/StickerPreview";
import { useSession } from "../lib/session";
import NewSkus from "./labels/NewSkus";
import OverrideDialog from "./labels/OverrideDialog";
import PageCard from "./labels/PageCard";
import PreviewDialog from "./labels/PreviewDialog";
import SavedInBusinessOs from "./labels/SavedInBusinessOs";
import UploadBox from "./labels/UploadBox";

const REMOVED = { removed: true }; // details taken off this label: it prints without a box

export default function LabelStudio() {
  const [model, setModel] = useState("");
  const [effort, setEffort] = useState("medium");
  const [options, setOptions] = useState(null);
  useEffect(() => { getExtractOptions().then(setOptions).catch(() => {}); }, []);
  const [file, setFile] = useState(null);
  const [analysis, setAnalysis] = useState(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [makingTxt, setMakingTxt] = useState(false);
  const { settings, me } = useSession();
  const defaults = settings?.labels;
  const [position, setPosition] = useState(defaults?.position || "bottom-right");
  const [skipUnmatched, setSkipUnmatched] = useState(!!defaults?.skip_unmatched);
  const [engravingList, setEngravingList] = useState(true);
  // Settings may arrive after this page opens: apply the saved defaults once.
  const appliedDefaults = useRef(!!defaults);
  useEffect(() => {
    if (defaults && !appliedDefaults.current) {
      appliedDefaults.current = true;
      setPosition(defaults.position);
      setSkipUnmatched(!!defaults.skip_unmatched);
    }
  }, [defaults]);
  const [overrides, setOverrides] = useState({}); // page -> order
  const [activePage, setActivePage] = useState(null);
  const [orders, setOrders] = useState([]);
  const [newSkus, setNewSkus] = useState([]); // SKUs on these labels that aren't in Products yet
  const [skusOpen, setSkusOpen] = useState(false);
  const canAddSkus = me?.role !== "employee" || me.permissions.includes("create");

  const handleFile = async (f) => {
    if (!f) return;
    if (f.type !== "application/pdf" && !/\.pdf$/i.test(f.name)) return toast.error("Please choose a PDF file");
    setFile(f);
    setAnalysis(null);
    setOverrides({});
    setAnalyzing(true);
    try {
      const canViewOrders = me?.role !== "employee" || me.permissions.includes("orders");
      const [res, all] = await Promise.all([analyzePdf(f, model, effort), canViewOrders ? getOrders({ limit: 50 }) : { list: [] }]);
      setAnalysis(res);
      setNewSkus(res.new_skus || []);
      setSkusOpen((res.new_skus || []).length > 0);
      window.dispatchEvent(new Event("skus-changed")); // the number beside Products & SKUs
      setOrders(all.list);
      toast.success(`Analysed ${res.summary.total_pages} pages`);
    } catch (e) {
      toast.error(errorMessage(e, "Could not analyse PDF"));
      setFile(null);
    } finally {
      setAnalyzing(false);
    }
  };

  const pageStatus = (p) => (overrides[p.page] === REMOVED ? "removed" : overrides[p.page] ? "manual" : p.status);
  const orderFor = (p) => (overrides[p.page] === REMOVED ? null : overrides[p.page] || (p.status === "matched" || p.check_names ? p.matches[0] : null));
  // a manually picked order opens its own customer's chat
  const chatFor = (p) => {
    const o = overrides[p.page];
    if (!o || o === REMOVED || o.customer_phone === p.chat?.phone) return p.chat;
    const canChat = me?.role !== "employee" || me.permissions.includes("chats");
    return canChat && o.customer_phone && o.channel ? { phone: o.customer_phone, number: o.channel } : p.chat;
  };
  const [previewPage, setPreviewPage] = useState(null);
  const [removePage, setRemovePage] = useState(null);
  const [find, setFind] = useState("");
  const visible = useMemo(() => {
    const s = find.trim().toLowerCase();
    const digits = s.replace(/\D/g, "");
    return (analysis?.pages || []).filter((p) => {
      if (!s) return true;
      const o = orderFor(p) || {};
      return [p.buyer, ...p.detected_ids, o.order_id, o.product_name, o.buyer_name, o.charm, o.notes].some((v) => (v || "").toLowerCase().includes(s))
        || (digits.length >= 4 && (o.customer_phone || "").includes(digits));
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysis, overrides, find]);
  const opts = useMemo(() => ({ position }), [position]);

  const counts = useMemo(() => {
    const c = { matched: 0, not_found: 0, needs_review: 0, no_id: 0 };
    analysis?.pages.forEach((p) => {
      const s = pageStatus(p);
      if (s !== "removed") c[s === "manual" ? "matched" : s] += 1;
    });
    return c;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysis, overrides]);

  const generate = async (output = "pdf") => {
    output === "txt" ? setMakingTxt(true) : setGenerating(true);
    try {
      const ov = Object.fromEntries(Object.entries(overrides).map(([pg, o]) => [pg, o === REMOVED ? "__none__" : o.id]));
      if (model) {
        for (const page of analysis.pages) {
          ov[page.page] ??= page.status === "matched" || page.check_names ? page.matches[0].id : "__unmatched__";
        }
      }
      const res = await annotatePdf(file, { position, skipUnmatched, overrides: ov, engravingList, output });
      if (output === "txt") {
        downloadBlob(res.data, filenameFromDisposition(res.headers["content-disposition"], "engraving.txt"));
        toast.success("Engraving .txt downloaded");
        return;
      }
      const name = filenameFromDisposition(res.headers["content-disposition"], `annotated_${file.name}`);
      downloadBlob(res.data, name);
      const matched = res.headers["x-matched-pages"] ?? "?";
      const nf = res.headers["x-not-found-pages"] ?? "?";
      const dates = Number(res.headers["x-order-dates-saved"] || 0);
      const asks = Number(res.headers["x-detail-asks"] || 0);
      toast.success(`PDF ready: ${matched} matched, ${nf} not found${dates ? `. Saved the order date for ${dates} order${dates === 1 ? "" : "s"} from the labels` : ""}${asks ? `. ${asks} order${asks === 1 ? " has" : "s have"} items without a name or charm: the bot is asking ${asks === 1 ? "that customer" : "those customers"} (where WhatsApp's 24-hour window is open)` : ""}`);
    } catch (e) {
      let msg = errorMessage(e);
      if (e?.response?.data instanceof Blob) {
        try {
          msg = JSON.parse(await e.response.data.text()).detail || msg;
        } catch {
          /* keep default */
        }
      }
      toast.error(msg);
    } finally {
      setGenerating(false);
      setMakingTxt(false);
    }
  };

  const txtFromFilled = async (f) => {
    if (!f) return;
    setMakingTxt(true);
    try {
      const res = await engravingTxtFromFilled(f);
      downloadBlob(res.data, filenameFromDisposition(res.headers["content-disposition"], "engraving.txt"));
      toast.success("Engraving .txt downloaded");
    } catch (e) {
      let msg = errorMessage(e);
      if (e?.response?.data instanceof Blob) {
        try {
          msg = JSON.parse(await e.response.data.text()).detail || msg;
        } catch {
          /* keep default */
        }
      }
      toast.error(msg);
    } finally {
      setMakingTxt(false);
    }
  };

  const reset = () => {
    setFile(null);
    setAnalysis(null);
    setOverrides({});
    setNewSkus([]);
    setSkusOpen(false);
  };

  return (
    <div>
      <PageHeader
        title="Label Studio"
        subtitle="Upload the day's label PDF from Meesho or Flipkart. We find each Order ID and put the customisation box right below each label. Every label comes out on its own page."
        actions={
          analysis && (
            <Button variant="outline" onClick={reset} data-testid="label-reset-btn">
              <ArrowCounterClockwise size={16} /> New PDF
            </Button>
          )
        }
      />
      <UploadBox
        file={file}
        read={!!analysis}
        analyzing={analyzing}
        onFile={handleFile}
        model={model}
        setModel={setModel}
        effort={effort}
        setEffort={setEffort}
        options={options}
        canUseAi={me?.role !== "employee" || me.permissions.includes("ai_labels")}
        makingTxt={makingTxt}
        onFilledFile={txtFromFilled}
      />

      {analysis && (
        <div className="page-enter grid gap-6">
          {newSkus.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-red-50 px-4 py-3 text-sm" data-testid="new-skus-banner">
              <span className="font-semibold text-danger">
                {newSkus.length} new SKU{newSkus.length === 1 ? "" : "s"} found: {newSkus.length === 1 ? "its labels" : "their labels"} will say NEW SKUS FOUND.
              </span>
              <Button size="sm" variant="outline" onClick={() => setSkusOpen(true)} data-testid="new-skus-show">See new SKUs</Button>
            </div>
          )}
          <Card>
            <CardContent className="grid gap-5 p-5 lg:grid-cols-[1fr_auto] lg:items-end">
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="space-y-1.5">
                  <Label title="Meesho, Flipkart and most labels get the box right below the label. The corner is used only for layouts Custom Label doesn't recognise.">
                    Corner (unusual labels only)
                  </Label>
                  <div className="flex items-center gap-3">
                    <StickerPreview position={position} />
                    <SimpleSelect value={position} onValueChange={setPosition} options={POSITIONS} testId="sticker-position-select" />
                  </div>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="skip-unmatched">Skip unmatched pages</Label>
                  <div className="flex h-10 items-center gap-3">
                    <Switch id="skip-unmatched" data-testid="skip-unmatched-switch" checked={skipUnmatched} onCheckedChange={setSkipUnmatched} />
                    <span className="text-sm text-muted">{skipUnmatched ? "No red stickers" : "Mark with red sticker"}</span>
                  </div>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="engraving-list" title="A first page listing every name to engrave: leather strip names, metal pen, metal keychain (two sides), bracelet, neck chain, rakhi, and labels with a name missing.">
                    Engraving list page
                  </Label>
                  <div className="flex h-10 items-center gap-3">
                    <Switch id="engraving-list" data-testid="engraving-list-switch" checked={engravingList} onCheckedChange={setEngravingList} />
                    <span className="text-sm text-muted">{engravingList ? "Added at the front" : "Not added"}</span>
                  </div>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" size="lg" onClick={() => generate("txt")} disabled={makingTxt || generating} data-testid="generate-txt-btn"
                  title="Names to engrave as a .txt for the laser: leather (strap) names, then each metal item under its own heading">
                  {makingTxt ? <Spinner /> : <FileText size={18} />} Engraving .txt
                </Button>
                <Button variant="accent" size="lg" onClick={() => generate()} disabled={generating} data-testid="generate-pdf-btn">
                  {generating ? <Spinner /> : <DownloadSimple size={18} />} Generate &amp; Download PDF
                </Button>
              </div>
            </CardContent>
          </Card>

          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="mr-1 font-medium text-ink">{analysis.filename}</span>
            <Badge variant="default" data-testid="summary-matched">{counts.matched} matched</Badge>
            <Badge variant="danger" data-testid="summary-not-found">{counts.not_found} not found</Badge>
            {counts.needs_review > 0 && <Badge variant="danger">{counts.needs_review} need review</Badge>}
            <Badge variant="neutral" data-testid="summary-no-id">{counts.no_id} no ID</Badge>
            {Object.values(overrides).filter((o) => o !== REMOVED).length > 0 && <Badge variant="accent">{Object.values(overrides).filter((o) => o !== REMOVED).length} manual</Badge>}
            {Object.values(overrides).filter((o) => o === REMOVED).length > 0 && <Badge variant="neutral">{Object.values(overrides).filter((o) => o === REMOVED).length} without box</Badge>}
          </div>

          {analysis.saved_id ? <SavedInBusinessOs key={analysis.saved_id} id={analysis.saved_id} /> : analysis.pages.length > 0 && (
            <p className="text-sm font-semibold text-danger" role="alert" data-testid="not-saved-in-business-os">
              These labels are not saved in the Business OS, so the scanning app can't show their products. Open Labels in the Business OS, connect Label Studio, then upload this PDF again.
            </p>
          )}

          <div className="relative mb-4 max-w-md">
            <MagnifyingGlass size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <Input
              data-testid="label-search-input"
              placeholder="Find a label: customer name, order ID, name or phone"
              value={find}
              onChange={(e) => setFind(e.target.value)}
              className="pl-9"
            />
          </div>
          {analysis.pages.length === 0 ? (
            <EmptyState icon={UploadSimple} title="This PDF has no pages" />
          ) : visible.length === 0 ? (
            <EmptyState icon={MagnifyingGlass} title="No label matches" text="Try another name, or clear the search. The download always has all labels." />
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {visible.map((p) => (
                <PageCard
                  key={p.page}
                  p={p}
                  st={pageStatus(p)}
                  order={overrides[p.page] ? orderFor(p) : p.printed} // what this label prints
                  chat={chatFor(p)}
                  onOpen={setActivePage}
                  onPreview={setPreviewPage}
                  onRemove={setRemovePage}
                  onUndo={() => setOverrides(({ [p.page]: _d, ...rest }) => rest)}
                />
              ))}
            </div>
          )}
        </div>
      )}

      <NewSkus skus={newSkus} setSkus={setNewSkus} open={skusOpen} setOpen={setSkusOpen} canAdd={canAddSkus} />

      {previewPage && (
        <PreviewDialog
          page={previewPage}
          status={pageStatus(previewPage)}
          order={orderFor(previewPage)}
          chat={chatFor(previewPage)}
          skipUnmatched={skipUnmatched}
          file={file}
          opts={opts}
          onClose={() => setPreviewPage(null)}
        />
      )}

      <ConfirmDialog
        open={!!removePage}
        onOpenChange={(v) => !v && setRemovePage(null)}
        testId="page-remove"
        title={`Remove the details from page ${removePage?.page || ""}?`}
        description="This label will print without a customisation box. The saved order isn't changed or deleted, and you can undo this before downloading."
        confirmLabel="Remove details"
        onConfirm={() => {
          const pg = removePage.page;
          setOverrides((m) => ({ ...m, [pg]: REMOVED }));
          setRemovePage(null);
          toast.success(`Page ${pg}: details removed from the label`);
        }}
      />

      {activePage && (
        <OverrideDialog
          key={activePage.page}
          page={activePage}
          orders={orders}
          file={file}
          opts={opts}
          current={orderFor(activePage)}
          startTab={activePage.startTab}
          currentId={overrides[activePage.page]?.id}
          onClose={() => setActivePage(null)}
          onPick={(o) => {
            setOverrides((m) => ({ ...m, [activePage.page]: o }));
            setActivePage(null);
          }}
          onClear={() => {
            setOverrides(({ [activePage.page]: _drop, ...rest }) => rest);
            setActivePage(null);
          }}
          onCreated={(o) => {
            setOrders((list) => [o, ...list.filter((x) => x.id !== o.id)]);
            setOverrides((m) => ({ ...m, [activePage.page]: o }));
            setActivePage(null);
          }}
        />
      )}
    </div>
  );
}
