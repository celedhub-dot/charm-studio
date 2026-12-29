import { ArrowUUpLeft, CheckCircle, Truck, Warning, X } from "@phosphor-icons/react";
import { cn } from "../lib/utils";
import { MARKET, num, SHOP } from "./DayChart";
import { SPOTS } from "./Packets";
import ProductPhoto from "./ProductPhoto";

// What a scan does on the Scan to Chat page (owner, 29 Dec 2026). "chat" opens the chat, the others record the packet.
export const MODES = {
  chat: { name: "Open chat", on: "bg-forest text-white" },
  sent: { name: "Dispatched", on: "bg-emerald-700 text-white", text: "Scan every packet that leaves." },
  rto: { name: "RTO", on: "bg-violet-700 text-white", text: "Scan every packet that came back undelivered." },
  return: { name: "Return", on: "bg-pink-700 text-white", text: "Scan every packet that the customer sent back." },
};
const KIND = {
  sent: ["Dispatched", "bg-emerald-100 text-emerald-900"], cancelled: ["Not going out", "bg-sand text-ink"], rto: ["RTO", "bg-violet-100 text-violet-900"],
  return: ["Return", "bg-pink-100 text-pink-900"], back: ["Came back", "bg-sand text-ink"],
};
const time = (at) => new Date(at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const spot = (p) => [SHOP[p.shop], MARKET[p.channel]].filter(Boolean).join(" · ");
const known = (p) => p.shop && p.channel;

function PickSpot({ packet, onPick }) {
  return (
    <div className="mt-2">
      <p className="text-xs font-medium text-danger">Its label isn't in the Label database. Whose packet is it?</p>
      <div className="mt-1 flex flex-wrap gap-1.5">
        {SPOTS.map((s) => (
          <button key={s.shop + s.market} type="button" onClick={() => onPick(packet, s)} className="rounded-lg border border-line bg-white px-2 py-1 text-xs font-semibold text-ink hover:bg-sand">
            {SHOP[s.shop]} {MARKET[s.market]}
          </button>
        ))}
      </div>
    </div>
  );
}

export function PacketRow({ packet, onPick, onRemove }) {
  const { label } = packet;
  const [name, style] = KIND[packet.kind];
  return (
    <div className="relative flex gap-3 border-b border-line p-3 pr-10 text-sm" data-testid={`packet-${packet.scanned}-${packet.way}`}>
      <ProductPhoto file={label?.photo} sku={label?.sku} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-[11px] font-bold", style)}>{name}</span>
          <span className="truncate font-semibold">{label?.buyer || packet.scanned}</span>
        </div>
        {label && <div className="mt-0.5 truncate font-mono text-xs text-muted">{label.order_id || label.code}</div>}
        {label && <div className="truncate text-xs">{[label.sku, label.qty > 1 && `${label.qty} pcs`].filter(Boolean).join(" · ")}</div>}
        <div className="text-[11px] text-muted">{[spot(packet), time(packet.at)].filter(Boolean).join(" · ")}</div>
        {!label && !known(packet) && <PickSpot packet={packet} onPick={onPick} />}
      </div>
      <button type="button" onClick={onRemove} className="absolute right-2 top-2 rounded-lg p-1.5 text-muted hover:bg-sand hover:text-danger"
        aria-label={`Take back the scan of ${packet.scanned}`} title="Scanned by mistake: take this scan back"><X size={14} /></button>
    </div>
  );
}

/** The last scan, large enough to read from the packing table. */
export function LastPacket({ last, mode, packets, onPick }) {
  const made = (packets || []).filter((p) => p.kind === mode).length;
  const count = <p className="text-sm text-muted"><b className="font-heading text-2xl font-extrabold text-ink">{num(made)}</b> scanned as {MODES[mode].name} today</p>;
  if (!last) {
    const Icon = mode === "sent" ? Truck : ArrowUUpLeft;
    return (
      <div className="grid justify-items-center gap-3 p-6 text-center">
        <Icon size={56} weight="duotone" className="text-muted" />
        <h2 className="font-heading text-2xl font-extrabold text-ink">{MODES[mode].text}</h2>
        <p className="max-w-md text-sm text-muted">Any barcode or square code of the label works. Scan one packet after the other.</p>
        {count}
      </div>
    );
  }
  const { packet, problem } = last;
  const bad = problem || packet.result === "twice" || (!packet.label && !known(packet));
  const Icon = bad ? Warning : CheckCircle;
  return (
    <div className="grid w-full max-w-xl gap-4 p-6" aria-live="polite" data-testid="last-packet">
      <div className={cn("flex items-center gap-3 rounded-2xl p-4", bad ? "bg-amber-100 text-amber-950" : "bg-emerald-100 text-emerald-950")}>
        <Icon size={44} weight="fill" className="shrink-0" />
        <div className="min-w-0">
          <div className="font-heading text-2xl font-extrabold">
            {problem ? "Not recorded" : packet.result === "twice" ? `Already scanned as ${KIND[packet.kind][0]}` : packet.result === "changed" ? `Changed to ${KIND[packet.kind][0]}` : KIND[packet.kind][0]}
          </div>
          <div className="text-sm">{problem || (packet.result === "twice" ? `First scanned ${new Date(packet.at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}. It counts once.` : spot(packet))}</div>
        </div>
      </div>
      {packet && (
        <div className="flex gap-4">
          <ProductPhoto file={packet.label?.photo} sku={packet.label?.sku} />
          <div className="min-w-0">
            <div className="font-heading text-lg font-bold text-ink">{packet.label?.buyer || packet.scanned}</div>
            <div className="break-all font-mono text-sm text-muted">{packet.label?.order_id}</div>
            <div className="text-sm">{[packet.label?.sku, packet.label && `${packet.label.qty} ${packet.label.qty === 1 ? "piece" : "pieces"}`].filter(Boolean).join(" · ")}</div>
            {packet.label?.custom && <div className="text-sm text-muted">{packet.label.custom}</div>}
            {!packet.label && !known(packet) && <PickSpot packet={packet} onPick={onPick} />}
          </div>
        </div>
      )}
      {count}
    </div>
  );
}
