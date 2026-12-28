import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { FileText, Paperclip, PaperPlaneRight, X } from "@phosphor-icons/react";
import { Spinner, Textarea } from "../../components/ui/primitives";
import { Button } from "../../components/ui/button";
import { fmtSize } from "../../components/MessageMedia";

/** Where the team writes to the customer: text, a photo or a file, or a template once WhatsApp's 24 hours are over. */
export default function ReplyForm({ contact, number, lateReply, text, setText, file, setFile, sending, send, setTplFor }) {
  const [filePreview, setFilePreview] = useState("");
  const fileInput = useRef(null);

  useEffect(() => {
    if (!file || !file.type.startsWith("image/")) return setFilePreview("");
    const url = URL.createObjectURL(file);
    setFilePreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  const canReply = number.can_send && (contact.window_open || lateReply);

  const pickFile = (f) => {
    if (!f) return;
    const limit = f.type.startsWith("image/") ? 5 : 16;
    if (f.size > limit * 1024 * 1024) return toast.error(`That file is ${fmtSize(f.size)}. WhatsApp allows up to ${limit} MB for this type.`);
    setFile(f);
  };

  return (
    <form onSubmit={send} className="bg-[#F0F2F5] px-3 py-2.5" data-testid="reply-form">
      {!number.can_send ? (
        <p className="text-xs text-muted" data-testid="cannot-send-note">
          {number.exists
            ? "This number is paused or not set up for sending. Check Settings → WhatsApp numbers."
            : `Chat history only: ${number.label} isn't connected to WhatsApp yet, so you can read this chat but not reply here.`}
        </p>
      ) : lateReply ? (
        <div className="flex flex-wrap items-center justify-between gap-2" data-testid="late-reply-note">
          <p className="text-xs text-muted">
            The 24-hour window has closed, so your reply will be sent as the <b>{number.late_reply}</b> template (small Meta fee), with the
            customer's name and order filled in. Photos and files need an open window.
          </p>
          <Button size="sm" variant="outline" onClick={() => setTplFor({ order: null, confirmation: false })} type="button" data-testid="open-template-btn">
            <FileText size={14} /> Other template
          </Button>
        </div>
      ) : !contact.window_open ? (
        <div className="flex flex-wrap items-center justify-between gap-2" data-testid="window-closed-note">
          <p className="text-xs text-muted">
            Typed replies only work within 24 hours of the customer's last message. Send an approved template, or set one up for late
            replies: open Send template, set a blank to "Your message" and tick "Use for replies after 24 hours".
          </p>
          <Button size="sm" onClick={() => setTplFor({ order: null, confirmation: false })} type="button" data-testid="open-template-btn">
            <FileText size={14} /> Send template
          </Button>
        </div>
      ) : null}
      {file && (
        <div className="mb-2 flex items-center gap-3 rounded-lg border border-line bg-cream/60 p-2" data-testid="attachment-chip">
          {filePreview ? (
            <img src={filePreview} alt="" className="h-12 w-12 rounded object-cover" />
          ) : (
            <FileText size={28} className="text-forest" />
          )}
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-medium">{file.name}</div>
            <div className="text-xs text-muted">
              {fmtSize(file.size)} · {file.type.startsWith("audio/") ? "voice notes and audio can't have a caption" : "the text box is the caption"}
            </div>
          </div>
          <button type="button" className="rounded-md p-1 text-muted hover:bg-sand" onClick={() => setFile(null)} aria-label="Remove attachment" data-testid="attachment-remove">
            <X size={16} />
          </button>
        </div>
      )}
      <div className="mt-1 flex items-end gap-2">
        <input
          ref={fileInput}
          type="file"
          className="hidden"
          accept="image/jpeg,image/png,video/mp4,video/3gpp,audio/aac,audio/mp4,audio/mpeg,audio/amr,audio/ogg,application/pdf,text/plain,.doc,.docx,.xls,.xlsx,.ppt,.pptx"
          onChange={(e) => {
            pickFile(e.target.files?.[0]);
            e.target.value = "";
          }}
          data-testid="attach-input"
        />
        {canReply && !lateReply && (
          <button type="button" className="mb-1 rounded-full p-2 text-[#54656F] hover:bg-black/5" onClick={() => fileInput.current?.click()} title="Attach a photo or file" aria-label="Attach a photo or file" data-testid="attach-btn">
            <Paperclip size={22} />
          </button>
        )}
        <Textarea
          data-testid="reply-input"
          rows={1}
          onPaste={(e) => {
            const f = [...(e.clipboardData?.files || [])][0];
            if (f && canReply) {
              e.preventDefault();
              pickFile(f);
            }
          }}
          placeholder={
            canReply
              ? file
                ? "Add a caption (optional)…"
                : lateReply
                  ? `Type a reply… (sent as the "${number.late_reply}" template)`
                  : "Type a reply… (Enter to send, Shift+Enter for a new line)"
              : "Replies are disabled for this chat"
          }
          disabled={!canReply || sending}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
          className="max-h-40 min-h-[42px] resize-none rounded-lg border-0 bg-white px-3 py-2.5 text-[15px] shadow-none focus-visible:ring-1"
        />
        {canReply && (
          <button
            type="button"
            className="mb-1 rounded-full p-2 text-[#54656F] hover:bg-black/5"
            onClick={() => setTplFor({ order: null, confirmation: false })}
            title="Send a template"
            aria-label="Send a template"
            data-testid="template-btn"
          >
            <FileText size={22} />
          </button>
        )}
        <button
          type="submit"
          disabled={!canReply || sending || (!text.trim() && !file)}
          className="grid h-[42px] w-[42px] shrink-0 place-items-center rounded-full bg-forest text-white transition-opacity hover:opacity-90 disabled:opacity-40"
          data-testid="reply-send-btn"
          aria-label="Send"
        >
          {sending ? <Spinner /> : <PaperPlaneRight size={20} weight="fill" />}
        </button>
      </div>
    </form>
  );
}
