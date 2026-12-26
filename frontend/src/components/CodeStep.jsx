import { useState } from "react";
import { ArrowLeft, DeviceMobile, SignIn } from "@phosphor-icons/react";
import { loginCode, errorMessage } from "../lib/api";
import { Input, Label, Spinner } from "./ui/primitives";
import { Button } from "./ui/button";
import AuthShell, { FormError } from "./AuthShell";

export function CodeInput({ id, value, onChange, testId, autoFocus = true }) {
  return (
    <div className="relative">
      <DeviceMobile size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
      <Input id={id} data-testid={testId} value={value} onChange={(e) => onChange(e.target.value)} autoComplete="one-time-code"
        autoCapitalize="none" spellCheck={false} maxLength={20} autoFocus={autoFocus} className="pl-9 font-mono tracking-widest" />
    </div>
  );
}

export function TrustBox({ checked, onChange }) {
  return (
    <label className="mt-4 flex items-start gap-2.5 text-sm text-ink">
      <input type="checkbox" className="mt-0.5 h-4 w-4 accent-forest" checked={checked} onChange={(e) => onChange(e.target.checked)} data-testid="trust-device" />
      <span>
        Trust this device for 30 days
        <span className="block text-xs text-muted">Only on your own phone or computer. Without it you are logged out after a day.</span>
      </span>
    </label>
  );
}

/** Second step of the login: the 6-digit code from the phone, or a backup code. */
export default function CodeStep({ ticket, email, onDone, onBack }) {
  const [code, setCode] = useState("");
  const [trust, setTrust] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    if (!code.trim()) return setError("Enter the 6-digit code");
    setBusy(true);
    setError("");
    try {
      await loginCode(ticket, code, trust, email);
      onDone();
    } catch (err) {
      if (err?.response?.status === 401) return onBack(errorMessage(err));
      setCode("");
      setError(err?.response ? errorMessage(err) : "Can't reach the server. Check your internet connection and try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell subtitle="Enter the code from your phone">
      <form onSubmit={submit} data-testid="code-form">
        <div className="space-y-1.5">
          <Label htmlFor="login-code">6-digit code</Label>
          <CodeInput id="login-code" testId="login-code-input" value={code} onChange={setCode} />
          <p className="text-xs text-muted">Open your authenticator app and type the code shown for Custom Label. Phone lost? Type one of your backup codes here.</p>
        </div>
        <TrustBox checked={trust} onChange={setTrust} />
        <FormError testId="code-error">{error}</FormError>
        <Button type="submit" disabled={busy} className="mt-5 w-full" data-testid="code-submit-btn">
          {busy ? <Spinner /> : <SignIn size={16} />} Log in
        </Button>
        <Button type="button" variant="ghost" className="mt-2 w-full" onClick={() => onBack("")} data-testid="code-back-btn">
          <ArrowLeft size={16} /> Back
        </Button>
      </form>
    </AuthShell>
  );
}
