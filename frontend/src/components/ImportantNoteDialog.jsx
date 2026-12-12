import { useState } from "react";
import { toast } from "sonner";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "./ui/overlays";
import { Textarea, Spinner } from "./ui/primitives";
import { Button } from "./ui/button";
import { setChatState, errorMessage } from "../lib/api";

const MAX = 300; // the server's limit

/** The team's note on an Important chat ("refund pending"). Never sent to the customer. */
export default function ImportantNoteDialog({ chat, who, onClose, onSaved }) {
  const [note, setNote] = useState(chat.important_note || "");
  const [busy, setBusy] = useState(false);

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      onSaved(await setChatState(chat.number_label, chat.customer_phone, { important_note: note }));
      toast.success(note.trim() ? "Note saved" : "Note removed");
      onClose();
    } catch (err) {
      toast.error(errorMessage(err, "Couldn't save the note"));
      setBusy(false);
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Note for {who}</DialogTitle>
          <DialogDescription>Why this chat is important. Your team sees it; the customer never does.</DialogDescription>
        </DialogHeader>
        <form onSubmit={save} className="space-y-4">
          <Textarea
            autoFocus
            rows={3}
            maxLength={MAX}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="For example: refund pending, check courier on Monday"
            aria-label="Note"
            data-testid="important-note-input"
          />
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
            <Button type="submit" disabled={busy} data-testid="important-note-save">{busy && <Spinner />} Save note</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
