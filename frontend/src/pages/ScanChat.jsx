import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { toast } from "sonner";
import { Barcode, Camera, ChatsTeardrop, X } from "@phosphor-icons/react";
import { api, errorMessage } from "../lib/api";
import { cn, timeAgo } from "../lib/utils";
import { Button } from "../components/ui/button";
import { Input, RowsSkeleton, Spinner } from "../components/ui/primitives";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../components/ui/overlays";
import { EmptyState } from "../components/common";
import ProductPhoto from "../components/ProductPhoto";
import { fmtPhone } from "../components/ContactInfo";
import { Thread } from "./Chats";

const MARKET = { meesho: "Meesho", flipkart: "Flipkart", amazon: "Amazon" };
const GAP = 60; // milliseconds: a scanner types faster than this between two letters, a person doesn't
const wide = () => window.matchMedia("(min-width: 1024px)").matches;
const canFilm = () => "BarcodeDetector" in window && !!navigator.mediaDevices?.getUserMedia;

// One high beep: a chat was found. Two low ones: look at the screen.
let audio = null;
function beep(good) {
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    (good ? [0] : [0, 0.18]).forEach((at) => {
      const tone = audio.createOscillator(), loud = audio.createGain();
      tone.frequency.value = good ? 1200 : 300;
      loud.gain.value = 0.08;
      tone.connect(loud).connect(audio.destination);
      tone.start(audio.currentTime + at);
      tone.stop(audio.currentTime + at + 0.12);
    });
  } catch (e) {
    /* no sound here */
  }
}

/** Takes what a scanner types while the cursor is somewhere else, so that it never lands in a reply to a customer. */
function useScannerAnywhere(onScan) {
  const call = useRef(onScan);
  call.current = onScan;
  useEffect(() => {
    let typed = "", last = 0;
    const onKey = (e) => {
      if (e.target?.dataset?.scanBox || e.ctrlKey || e.altKey || e.metaKey) return;
      if (e.timeStamp - last > GAP) typed = "";
      last = e.timeStamp;
      if (e.key.length === 1) typed += e.key;
      else if ((e.key === "Enter" || e.key === "Tab") && /^[\w-]{8,}$/.test(typed)) {
        e.preventDefault();
        e.stopImmediatePropagation();
        const code = typed, box = e.target;
        typed = "";
        let writing = false;
        if (box instanceof HTMLTextAreaElement || box instanceof HTMLInputElement) {
          const at = box.value.lastIndexOf(code);
          const rest = at < 0 ? box.value : box.value.slice(0, at) + box.value.slice(at + code.length);
          Object.getOwnPropertyDescriptor(Object.getPrototypeOf(box), "value").set.call(box, rest);
          box.dispatchEvent(new Event("input", { bubbles: true }));
          writing = !!rest.trim();
        }
        call.current(code, writing);
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);
}

function CameraDialog({ onScan, onClose }) {
  const video = useRef(null);
  const call = useRef(onScan);
  call.current = onScan;
  const [problem, setProblem] = useState("");
  const [last, setLast] = useState("");
  useEffect(() => {
    let on = true, stream = null, timer = null, seen = "", seenAt = 0;
    (async () => {
      try {
        const reader = new window.BarcodeDetector({ formats: ["code_128", "code_39", "itf"] });
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } } });
        if (!on) return stream.getTracks().forEach((t) => t.stop());
        video.current.srcObject = stream;
        await video.current.play();
        const look = async () => {
          const found = await reader.detect(video.current).catch(() => []);
          if (!on) return;
          const code = found.map((f) => f.rawValue.trim()).find((v) => v.length >= 8);
          if (code && (code !== seen || Date.now() - seenAt > 5000)) {
            navigator.vibrate?.(80);
            setLast(code);
            call.current(code, true); // the list fills up; the camera stays open for the next label
          }
          if (code) [seen, seenAt] = [code, Date.now()];
          timer = setTimeout(look, 200);
        };
        look();
      } catch (e) {
        if (on) setProblem(e?.name === "NotAllowedError" ? "Allow the camera for this site in the browser, then try again." : "The camera couldn't be opened on this device.");
      }
    })();
    return () => {
      on = false;
      clearTimeout(timer);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, []);
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Scan with the camera</DialogTitle>
          <DialogDescription>Hold the barcode of the label in the picture, one label after the other. Close when done.</DialogDescription>
        </DialogHeader>
        {problem ? <p role="alert" className="text-sm text-danger">{problem}</p> : <video ref={video} muted playsInline className="w-full rounded-xl bg-ink" />}
        {last && <p className="text-sm">Last scanned: <span className="font-mono">{last}</span></p>}
      </DialogContent>
    </Dialog>
  );
}

function ScanRow({ scan, active, onOpen, onRemove }) {
  const { label, chat } = scan;
  const time = new Date(scan.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return (
    <div className={cn("relative border-b border-line", active ? "bg-sand" : "hover:bg-cream")} data-testid={`scan-${scan.scanned}`}>
      <div className="flex gap-3 p-3 pr-10">
        <ProductPhoto file={label?.photo} sku={label?.sku} />
        <button type="button" className="min-w-0 flex-1 text-left text-sm disabled:cursor-default" disabled={!chat} onClick={onOpen}>
          <div className="flex items-center gap-2">
            <span className="truncate font-semibold">{chat?.name || label?.buyer || (chat ? fmtPhone(chat.phone) : scan.scanned)}</span>
            {chat?.unread > 0 && <span className="grid h-5 min-w-5 place-items-center rounded-full bg-terracotta px-1.5 text-[10px] font-bold text-white">{chat.unread}</span>}
          </div>
          {label ? (
            <>
              <div className="truncate font-mono text-xs text-muted">{label.order_id || label.code}</div>
              <div className="truncate text-xs">{[label.sku, label.qty > 1 && `${label.qty} pcs`, MARKET[label.channel]].filter(Boolean).join(" · ")}</div>
              {label.custom && <div className="truncate text-xs text-muted" title={label.custom}>{label.custom}</div>}
            </>
          ) : (
            <div className="text-xs font-medium text-danger">Not in the Label database. Upload its PDF in Label Studio, then scan again.</div>
          )}
          {chat ? <div className="mt-0.5 truncate text-xs text-forest">{chat.preview || "Open chat"} · {timeAgo(chat.at)}</div>
            : label && <div className="mt-0.5 text-xs font-medium text-terracotta-700">No WhatsApp chat found for this order</div>}
          <div className="mt-0.5 text-[11px] text-muted">Scanned {time}</div>
        </button>
      </div>
      <button type="button" onClick={onRemove} className="absolute right-2 top-2 rounded-lg p-1.5 text-muted hover:bg-white hover:text-danger"
        aria-label={`Remove ${scan.scanned} from the list`} title="Remove from this list (the label and the chat stay)">
        <X size={14} />
      </button>
    </div>
  );
}

/** Scan the barcode of a label: the chat of its order opens. The team's scanned labels stay listed for 24 hours. */
export default function ScanChat() {
  const [params, setParams] = useSearchParams();
  const [scans, setScans] = useState(null);
  const [error, setError] = useState("");
  const [code, setCode] = useState("");
  const [waiting, setWaiting] = useState(0);
  const [camera, setCamera] = useState(false);
  const turn = useRef(0); // counts the changes made here: an older answer of the server doesn't undo them
  const line = useRef(Promise.resolve()); // fast scans wait for each other, so the list keeps their order
  const box = useRef(null);
  const sel = params.get("phone") && params.get("number") ? { label: params.get("number"), phone: params.get("phone") } : null;
  const open = (chat) => setParams(chat ? { number: chat.number, phone: chat.phone } : {});

  const load = useCallback(async () => {
    const at = turn.current;
    try {
      const { data } = await api.get("/label-scans");
      if (at === turn.current) setScans(data.scans); // else a label was scanned meanwhile: the next look has it
      setError("");
    } catch (e) {
      setError(errorMessage(e, "Couldn't read the scanned labels"));
    }
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 10000);
    if (wide()) box.current?.focus();
    return () => clearInterval(t);
  }, [load]);

  const look = async (text, listOnly) => {
    turn.current++;
    try {
      const { data } = await api.post("/label-scans", { code: text });
      setScans((old) => [data, ...(old || []).filter((s) => s.scanned !== data.scanned)].sort((a, b) => b.at.localeCompare(a.at)));
      beep(!!data.chat);
      // on a phone, and while a reply is being written, the chat waits in the list
      if (data.chat && !listOnly && wide()) open(data.chat);
      else if (!data.chat) toast.error(data.label ? `${data.label.buyer || data.scanned}: no WhatsApp chat found` : `${data.scanned}: not in the Label database`);
    } catch (e) {
      beep(false);
      toast.error(errorMessage(e, `${text} couldn't be looked up. Scan it again.`));
    } finally {
      turn.current++;
      setWaiting((n) => n - 1);
    }
  };
  const scan = (text, listOnly = false) => {
    setWaiting((n) => n + 1);
    line.current = line.current.then(() => look(text, listOnly));
  };
  useScannerAnywhere(scan);

  const submit = (e) => {
    e.preventDefault();
    const text = code.trim();
    setCode("");
    if (text) scan(text);
  };
  const remove = async (s) => {
    turn.current++;
    setScans((old) => old.filter((x) => x.scanned !== s.scanned));
    try {
      await api.delete("/label-scans", { params: { code: s.scanned } });
    } catch (e) {
      toast.error(errorMessage(e));
      load();
    }
  };

  return (
    <div className="-mx-4 -my-6 sm:-mx-6 lg:-mx-10 lg:-my-10">
      <div className="flex h-[calc(100vh-57px)] min-h-[480px] overflow-hidden border-line bg-white lg:h-screen">
        <div className={cn("w-full shrink-0 flex-col border-r border-line lg:flex lg:w-96", sel ? "hidden" : "flex")}>
          <div className="border-b border-line p-4">
            <h1 className="font-heading text-lg font-extrabold">Scan to Chat</h1>
            <form onSubmit={submit} className="mt-3 flex gap-2">
              <div className="relative min-w-0 flex-1">
                <Barcode size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
                <Input ref={box} data-scan-box="1" value={code} onChange={(e) => setCode(e.target.value)} className="pl-9" autoComplete="off"
                  placeholder="Scan a label, or type its number" aria-label="Scan a label" data-testid="scan-box" />
              </div>
              {canFilm() && <Button type="button" variant="outline" onClick={() => setCamera(true)} aria-label="Scan with the camera" title="Scan with the camera"><Camera size={18} /></Button>}
            </form>
            <div className="mt-2 flex items-center gap-2 text-xs text-muted">
              {waiting > 0 && <Spinner />}
              <span>{scans ? `${scans.length} scanned` : "Reading"}{waiting > 1 ? `, ${waiting} waiting` : ""} · each label leaves this list after 24 hours</span>
            </div>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto" data-testid="scan-list">
            {!scans ? (error ? <p role="alert" className="p-4 text-sm text-danger">{error}</p> : <div className="p-4"><RowsSkeleton rows={5} /></div>)
              : !scans.length ? <p className="p-4 text-sm text-muted">No labels scanned in the last 24 hours. Scan the barcode of a label: the customer's chat opens, and the label is listed here.</p>
                : scans.map((s) => <ScanRow key={s.scanned} scan={s} onOpen={() => open(s.chat)} onRemove={() => remove(s)}
                  active={!!sel && s.chat?.phone === sel.phone && s.chat?.number === sel.label} />)}
          </div>
        </div>
        <div className={cn("min-w-0 flex-1", sel ? "block" : "hidden lg:block")}>
          {sel ? <Thread key={`${sel.label}|${sel.phone}`} sel={sel} onBack={() => open(null)} onSent={load} onDeleted={() => { open(null); load(); }} /> : (
            <div className="grid h-full place-items-center p-6">
              <EmptyState icon={ChatsTeardrop} title="Scan a label" text="The chat of its order opens here. Scan as many labels as you like, then pick any of them from the list." />
            </div>
          )}
        </div>
      </div>
      {camera && <CameraDialog onScan={scan} onClose={() => setCamera(false)} />}
    </div>
  );
}
