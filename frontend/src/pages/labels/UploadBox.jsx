import { useRef, useState } from "react";
import { FilePdf, FileText } from "@phosphor-icons/react";
import { Spinner } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

/** Choosing the label PDF (and who reads it), or a filled one for its .txt. Once the labels are `read`, the box to drop a PDF in is gone. */
export default function UploadBox({ file, read, analyzing, onFile, model, setModel, effort, setEffort, options, canUseAi, makingTxt, onFilledFile }) {
  const [drag, setDrag] = useState(false);
  const inputRef = useRef(null);
  const filledRef = useRef(null);
  return (
    <>
      {!file && <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-white p-4">
        <div className="text-sm">
          <span className="font-semibold">Already have a filled label PDF?</span>{" "}
          <span className="text-muted">Upload it to get the engraving names as a .txt for the laser.</span>
        </div>
        <Button variant="outline" disabled={makingTxt} onClick={() => filledRef.current?.click()} data-testid="filled-txt-btn">
          {makingTxt ? <Spinner /> : <FileText size={16} />} .txt from filled PDF
        </Button>
        <input ref={filledRef} type="file" accept="application/pdf,.pdf" hidden data-testid="filled-txt-input"
          onChange={(e) => { onFilledFile(e.target.files?.[0]); e.target.value = ""; }} />
      </div>}
      {!file && <div className="mb-5 flex flex-wrap gap-4 rounded-xl border border-line bg-white p-4">
        <label>Label reader <select className="ml-2 rounded border p-2" value={model} onChange={e => setModel(e.target.value)}>
          <option value="">Standard order matching (no AI charge)</option>
          {canUseAi && options?.models?.map(m => <option key={m.id} value={m.id}>{m.label}</option>)}
        </select></label>
        {model && <label>Effort <select className="ml-2 rounded border p-2" value={effort} onChange={e => setEffort(e.target.value)}>
          {options.efforts.map(e => <option key={e}>{e}</option>)}
        </select></label>}
      </div>}

      {!read && (
        <div
          data-testid="pdf-dropzone"
          onClick={() => !analyzing && inputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            onFile(e.dataTransfer.files?.[0]);
          }}
          className={cn(
            "page-enter flex cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed px-6 py-16 text-center transition-all",
            drag ? "scale-[1.01] border-forest bg-forest-50" : "border-line bg-white hover:border-forest/40"
          )}
        >
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-terracotta-50 text-terracotta">
            {analyzing ? <Spinner className="h-6 w-6" /> : <FilePdf size={28} weight="duotone" />}
          </span>
          <div className="font-heading text-lg font-bold">{analyzing ? `Reading ${file?.name}…` : "Drop your label PDF here"}</div>
          <div className="text-sm text-muted">Meesho and Flipkart A4 label PDFs work best · or click to browse</div>
          <input
            ref={inputRef}
            type="file"
            accept="application/pdf,.pdf"
            hidden
            data-testid="pdf-file-input"
            onChange={(e) => {
              onFile(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </div>
      )}
    </>
  );
}
