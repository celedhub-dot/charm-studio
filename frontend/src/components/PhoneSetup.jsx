import { useEffect, useState } from "react";
import { CheckCircle, Copy, DownloadSimple, QrCode } from "@phosphor-icons/react";
import { toast } from "sonner";
import { startTwoStep, confirmTwoStep, downloadBlob, errorMessage } from "../lib/api";
import { Label, Spinner } from "./ui/primitives";
import { Button } from "./ui/button";
import PasswordInput from "./PasswordInput";
import { FormError } from "./AuthShell";
import { CodeInput, TrustBox } from "./CodeStep";

export function BackupCodes({ codes, onDone }) {
  const [saved, setSaved] = useState(false);
  const text = `Custom Label backup codes\nEach code works once, if your phone is lost.\n\n${codes.join("\n")}\n`;
  const copy = () => navigator.clipboard.writeText(text).then(() => toast.success("Copied"), () => toast.error("Couldn't copy. Write them down instead."));
  return (
    <div data-testid="backup-codes">
      <p className="font-medium text-ink">Save your 10 backup codes</p>
      <p className="mt-1 text-sm text-muted">If you lose your phone, each code lets you in once. Print them or write them on paper. They are not shown again.</p>
      <ol className="my-4 grid grid-cols-2 gap-x-4 gap-y-1.5 rounded-xl border border-line bg-cream/60 p-4 font-mono text-sm">
        {codes.map((c) => <li key={c} className="select-all">{c}</li>)}
      </ol>
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" onClick={copy}><Copy size={16} /> Copy</Button>
        <Button type="button" variant="outline" onClick={() => downloadBlob(new Blob([text], { type: "text/plain" }), "custom-label-backup-codes.txt")}>
          <DownloadSimple size={16} /> Download
        </Button>
      </div>
      <label className="mt-4 flex items-center gap-2.5 text-sm">
        <input type="checkbox" className="h-4 w-4 accent-forest" checked={saved} onChange={(e) => setSaved(e.target.checked)} data-testid="backup-saved" /> I have saved them
      </label>
      <Button type="button" className="mt-4 w-full" disabled={!saved} onClick={onDone} data-testid="backup-done-btn"><CheckCircle size={16} /> Done</Button>
    </div>
  );
}

/** Connect an authenticator app: password (when already logged in), QR code, first code, backup codes. */
export default function PhoneSetup({ email, askPassword = false, onDone, onCancel }) {
  const [password, setPassword] = useState("");
  const [qr, setQr] = useState(null);
  const [code, setCode] = useState("");
  const [trust, setTrust] = useState(false);
  const [codes, setCodes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const run = async (work) => {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const start = () => run(async () => setQr(await startTwoStep(password)));
  useEffect(() => {
    if (!askPassword) start();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (codes) return <BackupCodes codes={codes} onDone={onDone} />;
  if (!qr) {
    if (!askPassword) return <div className="flex flex-col items-center gap-3 py-6 text-muted">{busy ? <Spinner /> : <><FormError>{error}</FormError><Button onClick={start}>Try again</Button></>}</div>;
    return (
      <form onSubmit={(e) => { e.preventDefault(); start(); }} className="max-w-sm" data-testid="phone-password-form">
        <div className="space-y-1.5">
          <Label htmlFor="phone-password">Your password</Label>
          <PasswordInput canShow={false} id="phone-password" testId="phone-password-input" autoFocus value={password} onChange={setPassword} />
        </div>
        <FormError testId="phone-error">{error}</FormError>
        <div className="mt-4 flex gap-2">
          <Button type="submit" disabled={busy || !password} data-testid="phone-start-btn">{busy ? <Spinner /> : <QrCode size={16} />} Show the QR code</Button>
          {onCancel && <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>}
        </div>
      </form>
    );
  }
  return (
    <form className="max-w-sm" data-testid="phone-code-form" onSubmit={(e) => {
      e.preventDefault();
      run(async () => setCodes((await confirmTwoStep(code, trust, email)).backup_codes));
    }}>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-ink">
        <li>Install <b>Google Authenticator</b> on your phone (Play Store or App Store).</li>
        <li>In it, tap <b>+</b>, then <b>Scan a QR code</b>, and scan this:</li>
      </ol>
      <img src={qr.qr} alt="QR code for your authenticator app" className="mx-auto my-4 h-48 w-48 rounded-xl border border-line bg-white" data-testid="phone-qr" />
      <details className="mb-4 text-xs text-muted">
        <summary className="cursor-pointer">Can't scan it?</summary>
        <p className="mt-1">Choose "Enter a setup key" and type this key (time based):</p>
        <code className="select-all break-all text-ink" data-testid="phone-key">{qr.key}</code>
      </details>
      <div className="space-y-1.5">
        <Label htmlFor="phone-code">3. Type the 6-digit code your phone shows</Label>
        <CodeInput id="phone-code" testId="phone-code-input" value={code} onChange={setCode} autoFocus={false} />
      </div>
      <TrustBox checked={trust} onChange={setTrust} />
      <FormError testId="phone-error">{error}</FormError>
      <div className="mt-4 flex gap-2">
        <Button type="submit" disabled={busy || !code.trim()} data-testid="phone-confirm-btn">{busy ? <Spinner /> : <CheckCircle size={16} />} Connect my phone</Button>
        {onCancel && <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>}
      </div>
    </form>
  );
}
