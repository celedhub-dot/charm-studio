import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { toast } from "sonner";
import { Barcode, Camera, ChatsTeardrop, X } from "@phosphor-icons/react";
import { api, errorMessage, getPackets, removePacket, scanPacket } from "../lib/api";
import { cn, timeAgo } from "../lib/utils";
import { Button } from "../components/ui/button";
import { Input, RowsSkeleton, Spinner } from "../components/ui/primitives";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../components/ui/overlays";
import { EmptyState } from "../components/common";
import ProductPhoto from "../components/ProductPhoto";
import { fmtPhone } from "../components/ContactInfo";
import { PendingStrip, usePackets } from "../components/Packets";
import { LastPacket, MODES, PacketRow } from "../components/PacketScan";
import Thread from "./chats/Thread";

const MARKET = { meesho: "Meesho", flipkart: "Flipkart", amazon: "Amazon" };
const GAP = 60; // milliseconds: a scanner types faster than this between two letters, a person doesn't
const wide = () => window.matchMedia("(min-width: 1024px)").matches;
// what a scanner types: any barcode or square code of a label, also with signs in it, but never a sentence
const isCode = (text) => /^[\x20-\x7E]{8,}$/.test(text) && (text.match(/\d/g) || []).length >= 3;
const FORMATS = ["code_128", "code_39", "code_93", "codabar", "itf", "ean_13", "ean_8", "upc_a", "data_matrix", "qr_code", "pdf417", "aztec"];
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
      if (e.repeat || e.timeStamp - last > GAP) typed = "";
      last = e.timeStamp;
      if (e.key.length === 1) typed += e.key;
      else if ((e.key === "Enter" || e.key === "Tab") && isCode(typed)) {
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
    let on = true, stream = null, timer = null;
    const seen = new Map(); // code -> when it was last in the picture. All codes in one picture are one label
    (async () => {
      try {
        const reader = new window.BarcodeDetector({ formats: (await window.BarcodeDetector.getSupportedFormats()).filter((f) => FORMATS.includes(f)) });
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1280 } } });
        if (!on) return stream.getTracks().forEach((t) => t.stop());
        video.current.srcObject = stream;
        await video.current.play();
        const look = async () => {
          const found = await reader.detect(video.current).catch(() => []);
          if (!on) return;
          // the long barcode first: the camera reads it more surely than the square ones
          const codes = found.sort((a, b) => /matrix|qr|aztec/.test(a.format) - /matrix|qr|aztec/.test(b.format)).map((f) => f.rawValue.trim()).filter((v) => v.length >= 8);
          if (codes.length && !codes.some((c) => Date.now() - (seen.get(c) || 0) < 5000)) {
            navigator.vibrate?.(80);
            setLast(codes[0]);
            call.current(codes[0], true); // the list fills up; the camera stays open for the next label
          }
          codes.forEach((c) => seen.set(c, Date.now()));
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
          <DialogDescription>Hold any barcode or square code of the label in the picture, one label after the other. Close when done.</DialogDescription>
        </DialogHeader>
        {problem ? <p role="alert" className="text-sm text-danger">{problem}</p> : <video ref={video} muted playsInline className="w-full rounded-xl bg-ink" />}
        {last && <p className="text-sm">Last scanned: <span className="break-all font-mono">{last}</span></p>}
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

/** Scan any code of a label: the chat of its order opens, or its packet is recorded as dispatched, RTO or return. */
export default function ScanChat() {
  const [params, setParams] = useSearchParams();
  const [scans, setScans] = useState(null);
  const [error, setError] = useState("");
  const [code, setCode] = useState("");
  const [waiting, setWaiting] = useState(0);
  const [camera, setCamera] = useState(false);
  const [packets, setPackets] = useState(null); // scanned today
  const [last, setLast] = useState(null); // the packet scanned last: {packet, problem, when}
  const pending = usePackets();
  const mode = MODES[params.get("scan")] ? params.get("scan") : "chat";
  const turn = useRef(0); // counts the changes made here: an older answer of the server doesn't undo them
  const line = useRef(Promise.resolve()); // fast scans wait for each other, so the list keeps their order
  const box = useRef(null);
  const sel = params.get("phone") && params.get("number") ? { label: params.get("number"), phone: params.get("phone") } : null;
  const open = (chat) => setParams(chat ? { number: chat.number, phone: chat.phone } : {});

  const load = useCallback(async () => {
    const at = turn.current;
    try {
      const got = mode === "chat" ? (await api.get("/label-scans")).data.scans : await getPackets();
      if (at === turn.current) (mode === "chat" ? setScans : setPackets)(got); // else a label was scanned meanwhile: the next look has it
      setError("");
    } catch (e) {
      setError(errorMessage(e, "Couldn't read the scanned labels"));
    }
  }, [mode]);
  useEffect(() => {
    load();
    const t = setInterval(load, 10000);
    if (wide()) box.current?.focus();
    return () => clearInterval(t);
  }, [load]);

  const { again } = pending;
  const setSpot = async (packet, spot, kind = packet.kind) => {
    turn.current++;
    try {
      const done = await scanPacket({ code: packet.scanned, kind, ...(spot ? { shop: spot.shop, channel: spot.market } : {}) });
      const row = spot ? { ...done, result: packet.result } : done;
      setPackets((old) => [row, ...(old || []).filter((p) => p.scanned !== row.scanned || p.way !== row.way)]);
      setLast((old) => (spot && old?.packet?.scanned !== row.scanned ? old : { packet: row, when: Date.now() }));
      again();
      return row;
    } catch (e) {
      if (spot) toast.error(errorMessage(e));
      else setLast({ problem: errorMessage(e, `${packet.scanned} couldn't be recorded. Scan it again.`), when: Date.now() });
      return null;
    } finally {
      turn.current++;
    }
  };
  const lastOne = useRef(null);
  lastOne.current = last;
  const record = async (text, kind) => {
    const before = lastOne.current;
    const row = await setSpot({ scanned: text }, null, kind);
    setWaiting((n) => n - 1);
    // the scanner read the same label twice, or its other barcode: nothing to warn about
    if (row?.result === "twice" && before?.packet?.scanned === row.scanned && before.packet.kind === row.kind && Date.now() - before.when < 8000) return setLast(before);
    return beep(!!row && row.result !== "twice" && !!(row.label || (row.shop && row.channel)));
  };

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
    line.current = line.current.then(() => (mode === "chat" ? look(text, listOnly) : record(text, mode)));
  };
  useScannerAnywhere(scan);

  const submit = (e) => {
    e.preventDefault();
    const text = code.trim();
    setCode("");
    if (text) scan(text);
  };
  const takeBack = async (p) => {
    turn.current++;
    setPackets((old) => old.filter((x) => x !== p));
    setLast(null);
    try {
      await removePacket(p.scanned, p.way);
      again();
    } catch (e) {
      toast.error(errorMessage(e));
      load();
    }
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
      <div className="flex h-[calc(100vh-57px)] min-h-[480px] flex-col overflow-hidden bg-white lg:h-screen">
        <PendingStrip {...pending} slim className={cn("shrink-0", sel && "hidden lg:block")} />
        <div className="flex min-h-0 flex-1 overflow-hidden border-line">
          <div className={cn("w-full shrink-0 flex-col border-r border-line lg:flex lg:w-96", sel ? "hidden" : "flex")}>
            <div className="border-b border-line p-4">
              <h1 className="font-heading text-lg font-extrabold">Scan to Chat</h1>
              <div className="mt-2 grid grid-cols-4 gap-1 rounded-xl bg-sand p-1" role="group" aria-label="What a scan does">
                {Object.entries(MODES).map(([key, m]) => (
                  <button key={key} type="button" aria-pressed={mode === key} data-testid={`mode-${key}`}
                    onClick={() => { setLast(null); setParams(key === "chat" ? {} : { scan: key }); box.current?.focus(); }}
                    className={cn("rounded-lg px-1 py-1.5 text-xs font-bold", mode === key ? m.on : "text-ink hover:bg-white")}>{m.name}</button>
                ))}
              </div>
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
                {mode === "chat" ? <span>{scans ? `${scans.length} scanned` : "Reading"}{waiting > 1 ? `, ${waiting} waiting` : ""} · each label leaves this list after 24 hours</span>
                  : <span>{packets ? `${packets.length} ${packets.length === 1 ? "packet" : "packets"} scanned today` : "Reading"}{waiting > 1 ? `, ${waiting} waiting` : ""} · {MODES[mode].text}</span>}
              </div>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto" data-testid="scan-list">
              {mode !== "chat" && last && <div className="border-b border-line lg:hidden"><LastPacket last={last} mode={mode} packets={packets} onPick={setSpot} /></div>}
              {!(mode === "chat" ? scans : packets) ? (error ? <p role="alert" className="p-4 text-sm text-danger">{error}</p> : <div className="p-4"><RowsSkeleton rows={5} /></div>)
                : mode !== "chat" ? (packets.length ? packets.map((p) => <PacketRow key={`${p.scanned}|${p.way}`} packet={p} onPick={setSpot} onRemove={() => takeBack(p)} />)
                  : <p className="p-4 text-sm text-muted">No packets scanned today. {MODES[mode].text}</p>)
                : !scans.length ? <p className="p-4 text-sm text-muted">No labels scanned in the last 24 hours. Scan any barcode or square code of a label: the customer's chat opens, and the label is listed here.</p>
                  : scans.map((s) => <ScanRow key={s.scanned} scan={s} onOpen={() => open(s.chat)} onRemove={() => remove(s)}
                    active={!!sel && s.chat?.phone === sel.phone && s.chat?.number === sel.label} />)}
            </div>
          </div>
          <div className={cn("min-w-0 flex-1", sel ? "block" : "hidden lg:block")}>
            {mode !== "chat" ? <div className="grid h-full place-items-center overflow-y-auto"><LastPacket last={last} mode={mode} packets={packets} onPick={setSpot} /></div> : sel ? <Thread key={`${sel.label}|${sel.phone}`} sel={sel} onBack={() => open(null)} onSent={load} onDeleted={() => { open(null); load(); }} /> : (
              <div className="grid h-full place-items-center p-6">
                <EmptyState icon={ChatsTeardrop} title="Scan a label" text="The chat of its order opens here. Scan as many labels as you like, then pick any of them from the list." />
              </div>
            )}
          </div>
        </div>
      </div>
      </div>
      {camera && <CameraDialog onScan={scan} onClose={() => setCamera(false)} />}
    </div>
  );
}
