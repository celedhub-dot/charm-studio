import { useEffect, useRef, useState } from "react";
import { Check, Checks, DeviceMobile, Robot, User, UsersThree, WarningCircle } from "@phosphor-icons/react";
import { cn } from "../../lib/utils";
import MessageMedia from "../../components/MessageMedia";
import MediaViewer, { isViewable } from "../../components/MediaViewer";
import RereadButton from "../../components/RereadButton";
import { dayLabel, fmtDay, fmtTime, linkify } from "./format";
import { Tick } from "./select";

const SOURCE_META = {
  bot: { label: "Bot", icon: Robot },
  staff: { label: "Team", icon: User },
  phone_app: { label: "Phone app", icon: DeviceMobile },
  team: { label: "Team", icon: UsersThree },
};

function StatusTick({ m }) {
  if (m.status === "failed")
    return (
      <span title={m.error || "Not delivered"} className="text-danger">
        <WarningCircle size={13} weight="fill" />
      </span>
    );
  if (m.status === "read") return <Checks size={16} weight="bold" className="text-[#53BDEB]" />;
  if (m.status === "delivered") return <Checks size={16} weight="bold" className="text-[#8696A0]" />;
  return <Check size={15} weight="bold" className="text-[#8696A0]" />;
}

// Messages from the same side (and same sender) within a few minutes are grouped: only the first gets a tail.
const sameGroup = (a, b) =>
  a && b && a.direction === b.direction && a.source === b.source && (a.sender || "") === (b.sender || "") &&
  fmtDay(a.created_at) === fmtDay(b.created_at) &&
  new Date(b.created_at) - new Date(a.created_at) < 5 * 60 * 1000;

export default function MessageList({ messages, namePrefix, contactName, picked, onPick }) {
  const endRef = useRef(null);
  const [viewing, setViewing] = useState(null); // message id open in the picture viewer
  const lastId = messages.length ? messages[messages.length - 1].id : null;
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [lastId]);

  let lastDay = "";
  return (
    <div className="px-[4%] py-3 sm:px-[6%]">
      {messages.map((m, i) => {
        const day = fmtDay(m.created_at);
        const showDay = day !== lastDay;
        lastDay = day;
        const out = m.direction === "out";
        const src = SOURCE_META[m.source];
        const first = !sameGroup(messages[i - 1], m);
        return (
          <div key={m.id} className={first ? "mt-3" : "mt-0.5"}>
            {showDay && (
              <div className="my-3 flex justify-center">
                <span className="rounded-lg bg-white px-3 py-1 text-[12.5px] text-[#54656F] shadow-[0_1px_0.5px_rgba(11,20,26,0.13)]">{dayLabel(m.created_at)}</span>
              </div>
            )}
            <div
              className={cn("flex items-center gap-2", out ? "justify-end pr-2" : "justify-start pl-2", picked && "-mx-2 cursor-pointer rounded px-2 py-0.5",
                picked?.has(m.id) && "bg-[#1DAA61]/15")}
              data-testid={`msg-${m.id}`}
              role={picked ? "checkbox" : undefined}
              aria-checked={picked ? picked.has(m.id) : undefined}
              // while choosing, a tap anywhere on the message ticks it (never opens a photo or a link)
              onClickCapture={picked ? (e) => { e.preventDefault(); e.stopPropagation(); onPick(m.id); } : undefined}
            >
              {picked && <span className={out ? "mr-auto" : ""}><Tick on={picked.has(m.id)} /></span>}
              <div
                className={cn(
                  "bubble max-w-[85%] sm:max-w-[65%]",
                  out ? "bubble-out" : "bubble-in",
                  first && "bubble-tail",
                  m.status === "failed" && "ring-1 ring-danger/40"
                )}
              >
                {!out && m.sender && first && (
                  <div className="mb-0.5 text-[12px] font-medium text-[#A2481F]" data-testid="msg-sender">
                    {m.sender_name || `+${m.sender}`}
                  </div>
                )}
                {out && src && first && (
                  <div className="mb-0.5 flex items-center gap-1 text-[12px] font-medium text-[#1F7A4D]">
                    <src.icon size={12} /> {m.source === "team" ? `Team · ${m.sender || ""}` : src.label}
                  </div>
                )}
                {m.media_id ? (
                  <div className={m.body && m.body !== m.media_name ? "mb-1" : ""}>
                    <MessageMedia m={m} namePrefix={namePrefix} onOpen={isViewable(m) ? (x) => setViewing(x.id) : undefined} />
                    {!m.customer_phone?.startsWith("g-") && <RereadButton m={m} />}
                  </div>
                ) : (
                  !["text", "template"].includes(m.kind) && <div className="mb-0.5 text-[11px] font-medium uppercase text-muted">[{m.kind}]</div>
                )}
                {m.kind === "template" && <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted">Template</div>}
                {m.ai_note?.startsWith("📷") && (
                  <div className="mb-1 rounded bg-black/5 px-1.5 py-1 text-[11.5px] text-[#1F7A4D]" data-testid="msg-ai-note" title="Read by the bot from this screenshot">
                    {m.ai_note.replace("📷 ", "")}
                  </div>
                )}
                {(!m.media_id || (m.body && m.body !== m.media_name)) ? (
                  <div className="whitespace-pre-wrap break-words">
                    {m.body ? linkify(m.body) : m.media_id || m.kind === "text" ? "" : "(no text)"}
                    {/* the time sits at the end of the last line, like a phone chat app */}
                    <span className="relative top-[5px] float-right ml-3 inline-flex items-center gap-0.5 whitespace-nowrap text-[11px] leading-none text-[#667781]">
                      {fmtTime(m.created_at)}
                      {out && <StatusTick m={m} />}
                    </span>
                  </div>
                ) : (
                  <div className="mt-1 flex items-center justify-end gap-0.5 text-[11px] leading-none text-[#667781]">
                    {fmtTime(m.created_at)}
                    {out && <StatusTick m={m} />}
                  </div>
                )}
                {m.status === "failed" && m.error && <div className="mt-1 text-[11px] text-danger">{m.error}</div>}
              </div>
            </div>
          </div>
        );
      })}
      <div ref={endRef} />
      {viewing && (
        <MediaViewer
          items={messages.filter(isViewable)}
          startId={viewing}
          contactName={contactName}
          namePrefix={namePrefix}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}
