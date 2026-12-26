import { useEffect, useState } from "react";
import { LockKey, LockKeyOpen } from "@phosphor-icons/react";
import { unlockSettings, errorMessage } from "../lib/api";
import { getUnlock, UNLOCK_EVENT } from "../lib/auth";
import { useSession } from "../lib/session";
import { Label, Spinner } from "./ui/primitives";
import { Button } from "./ui/button";
import { FormError } from "./AuthShell";
import { CodeInput } from "./CodeStep";

function useOpen() {
  const [open, setOpen] = useState(() => !!getUnlock());
  useEffect(() => {
    let timer;
    const look = () => {
      clearTimeout(timer);
      const u = getUnlock();
      setOpen(!!u);
      if (u) timer = setTimeout(look, u.until - Date.now() + 50);
    };
    look();
    window.addEventListener(UNLOCK_EVENT, look);
    return () => {
      clearTimeout(timer);
      window.removeEventListener(UNLOCK_EVENT, look);
    };
  }, []);
  return open;
}

/** A sensitive settings section: asks a fresh code, then stays open for 15 minutes. When the time is over the section is
 * only covered, so nothing typed in it is lost. */
export default function SettingsLock({ children }) {
  const { me } = useSession();
  const unlocked = useOpen();
  const open = !me?.two_step?.on || unlocked;
  const [seen, setSeen] = useState(open);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (open) setSeen(true);
  }, [open]);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await unlockSettings(code);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setCode("");
      setBusy(false);
    }
  };

  return (
    <>
      {!open && (
        <form onSubmit={submit} className="max-w-md rounded-xl border border-line bg-white p-6" data-testid="settings-lock">
          <div className="flex items-center gap-2 font-heading text-lg font-bold text-ink"><LockKey size={20} /> Locked</div>
          <p className="mb-4 mt-1 text-sm text-muted">Enter the code from your phone. These settings then stay open for 15 minutes.</p>
          <Label htmlFor="unlock-code">6-digit code</Label>
          <div className="mt-1.5 flex gap-2">
            <div className="flex-1"><CodeInput id="unlock-code" testId="unlock-code-input" value={code} onChange={setCode} /></div>
            <Button type="submit" disabled={busy || !code.trim()} data-testid="unlock-btn">{busy ? <Spinner /> : <LockKeyOpen size={16} />} Open</Button>
          </div>
          <FormError testId="unlock-error">{error}</FormError>
        </form>
      )}
      {(open || seen) && <div hidden={!open}>{children}</div>}
    </>
  );
}
