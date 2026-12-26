import { useEffect, useState } from "react";
import { toast } from "sonner";
import { DeviceMobile, FloppyDisk, Key, UserPlus } from "@phosphor-icons/react";
import { api, errorMessage } from "../../lib/api";
import { passwordProblem, useSession } from "../../lib/session";
import { Badge, Input, Label, Spinner, Switch } from "../../components/ui/primitives";
import { ConfirmDialog } from "../../components/ui/overlays";
import { Button } from "../../components/ui/button";
import PasswordInput from "../../components/PasswordInput";
import { FormError } from "../../components/AuthShell";
import SettingsCard from "./SettingsCard";

const Heading = ({ children }) => <div className="mb-2 mt-6 text-xs font-medium uppercase tracking-wide text-muted">{children}</div>;

function OnOff({ label, checked, onChange, disabled, testId }) {
  return (
    <label className="flex items-center justify-between gap-3 rounded-lg border border-line px-3 py-2 text-sm">
      {label}
      <Switch checked={checked} onCheckedChange={onChange} disabled={disabled} aria-label={label} data-testid={testId} />
    </label>
  );
}

function ShownOnce({ password, onHide }) {
  if (!password) return null;
  return (
    <div className="mt-3 rounded-lg bg-sand p-3 text-sm" data-testid="temporary-password">
      <p>Share this temporary password privately. They choose their own at the first login. It is shown only once.</p>
      <code className="select-all">{password}</code>
      <button type="button" className="ml-4 underline" onClick={onHide}>Hide</button>
    </div>
  );
}

function SetPassword({ id, email, busy, onSave, onGenerate }) {
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [change, setChange] = useState(false);
  const hint = passwordProblem(password, email) || (again && again !== password ? "The two passwords don't match." : "");
  return (
    <form onSubmit={async (e) => { e.preventDefault(); if (await onSave(password, change)) { setPassword(""); setAgain(""); } }}>
      <Label htmlFor={`${id}-password`}>Set a password</Label>
      <div className="mt-1.5 flex flex-wrap gap-2">
        <PasswordInput canShow={false} id={`${id}-password`} testId={`${id}-password-input`} autoComplete="new-password" placeholder="New password" value={password} onChange={setPassword} className="min-w-[180px] flex-1" />
        <PasswordInput canShow={false} id={`${id}-again`} testId={`${id}-password-again`} autoComplete="new-password" placeholder="Type it again" value={again} onChange={setAgain} className="min-w-[180px] flex-1" />
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button type="submit" disabled={busy || !password || again !== password || !!hint} data-testid={`${id}-password-save`}><FloppyDisk size={16} /> Save password</Button>
        <Button type="button" variant="outline" disabled={busy} onClick={onGenerate} data-testid={`${id}-password-generate`}><Key size={16} /> Generate one</Button>
      </div>
      {hint && <p className="mt-1 text-xs text-terracotta-700">{hint}</p>}
      <label className="mt-2 flex items-center gap-2 text-sm">
        <input type="checkbox" className="h-4 w-4 accent-forest" checked={change} onChange={(e) => setChange(e.target.checked)} /> Ask them to choose their own at the next login
      </label>
      <p className="mt-1 text-xs text-muted">A new password logs them out everywhere. Their phone code is still asked.</p>
    </form>
  );
}

function AccessCard({ kind, title, description }) {
  const url = `/${kind}`;
  const [data, setData] = useState(null);
  const [once, setOnce] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ name: "", email: "", password: "", again: "" });
  useEffect(() => {
    api.get(url).then((r) => setData(r.data)).catch((e) => setError(errorMessage(e)));
  }, [url]);

  const run = async (work, done) => {
    setBusy(true);
    setError("");
    try {
      await work();
      if (done) toast.success(done);
      return true;
    } catch (e) {
      setError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const flip = (key, enabled) => run(async () => setData((await api.patch(url, { key, enabled })).data));
  const generate = () => run(async () => {
    setOnce((await api.post(`${url}/temporary-password`)).data.password);
    setData((await api.get(url)).data);
  });
  const add = (e) => {
    e.preventDefault();
    run(async () => {
      const { again, ...login } = form;
      setOnce((await api.post(url, login)).data.password);
      setData((await api.get(url)).data);
    }, "Developer login added");
  };

  if (!data) return <SettingsCard title={title} description={description}>{error ? <FormError>{error}</FormError> : <Spinner />}</SettingsCard>;
  if (data.exists === false) {
    const set = (k) => (e) => setForm({ ...form, [k]: e.target ? e.target.value : e });
    return (
      <SettingsCard title={title} description={description} testId={`${kind}-card`}>
        <form onSubmit={add} className="grid gap-4 sm:grid-cols-2" data-testid="developer-add-form">
          <div className="space-y-1.5"><Label htmlFor="dev-name">Name</Label><Input id="dev-name" value={form.name} onChange={set("name")} maxLength={60} data-testid="developer-name-input" /></div>
          <div className="space-y-1.5"><Label htmlFor="dev-email">Gmail</Label><Input id="dev-email" type="email" value={form.email} onChange={set("email")} data-testid="developer-email-input" /></div>
          <div className="space-y-1.5"><Label htmlFor="dev-pass">Password (empty: make one)</Label><PasswordInput canShow={false} id="dev-pass" testId="developer-new-password" autoComplete="new-password" value={form.password} onChange={set("password")} /></div>
          <div className="space-y-1.5"><Label htmlFor="dev-again">Type it again</Label><PasswordInput canShow={false} id="dev-again" testId="developer-password-again" autoComplete="new-password" value={form.again} onChange={set("again")} /></div>
          <div className="sm:col-span-2">
            {(passwordProblem(form.password, form.email) || (form.again && form.again !== form.password)) && (
              <p className="mb-2 text-xs text-terracotta-700">{passwordProblem(form.password, form.email) || "The two passwords don't match."}</p>
            )}
            <FormError>{error}</FormError>
            <Button type="submit" disabled={busy || !form.name.trim() || !form.email.trim() || form.again !== form.password || !!passwordProblem(form.password, form.email)} data-testid="developer-add-btn"><UserPlus size={16} /> Add the developer login</Button>
          </div>
        </form>
      </SettingsCard>
    );
  }

  const shown = (key) => !data.hidden.includes(key);
  const pages = (list) => (
    <div className="grid gap-2 sm:grid-cols-2">
      {Object.entries(list).map(([key, label]) => (
        <OnOff key={key} label={label} checked={shown(key)} disabled={busy} onChange={(on) => flip(`show:${key}`, on)} testId={`${kind}-show-${key}`} />
      ))}
    </div>
  );
  return (
    <SettingsCard title={title} description={description} testId={`${kind}-card`}>
      <div className="flex flex-wrap items-center gap-3">
        <span className="font-medium text-ink">{data.username || data.email}</span>
        <Badge variant={data.two_step ? undefined : "danger"}>{data.two_step ? "Phone connected" : "No phone connected yet"}</Badge>
      </div>
      <div className="mt-3 max-w-sm"><OnOff label="Can log in" checked={data.enabled} disabled={busy} onChange={(on) => flip("enabled", on)} testId={`${kind}-enabled`} /></div>
      <FormError testId={`${kind}-error`}>{error}</FormError>

      <Heading>Password and phone</Heading>
      <SetPassword id={kind} email={data.username || data.email} busy={busy} onGenerate={generate}
        onSave={(password, must_change) => run(async () => setData((await api.post(`${url}/password`, { password, must_change })).data), "Password saved")} />
      <ShownOnce password={once} onHide={() => setOnce("")} />
      <div className="mt-3">
        <ConfirmDialog testId={`${kind}-reset-code`} title="Reset their phone code?"
          description="Use this when their phone and backup codes are lost. They are logged out, and connect a new phone at the next login. Set a new password too if someone else may know it."
          confirmLabel="Reset" onConfirm={() => run(async () => setData((await api.post(`${url}/reset-code`)).data), "Phone code reset")}
          trigger={<Button type="button" variant="outline" disabled={busy || !data.two_step}><DeviceMobile size={16} /> Phone lost: reset the code</Button>} />
      </div>

      <Heading>Pages in the menu</Heading>
      {pages(data.pages)}
      <Heading>Inside Settings</Heading>
      {pages(data.settings_pages)}
      <p className="mt-2 text-xs text-muted">Changes work right away. "Account" (their own password and phone) always stays.</p>

      {data.options && (
        <>
          <Heading>What they may do on those pages</Heading>
          <div className="grid gap-2 sm:grid-cols-2">
            {Object.entries(data.options).map(([key, label]) => (
              <OnOff key={key} label={label} checked={data.permissions.includes(key)} disabled={busy} onChange={(on) => flip(key, on)} testId={`${kind}-may-${key}`} />
            ))}
          </div>
        </>
      )}
    </SettingsCard>
  );
}

export default function EmployeeTab() {
  const { me } = useSession();
  return (
    <div className="grid gap-6">
      <AccessCard kind="employee" title="Staff login" description="Your team's login. They see only the pages that are on here." />
      {me?.role === "owner" && <AccessCard kind="developer" title="Developer login" description="For the person who looks after the app. They can never change the Owner's login. Only you see this." />}
    </div>
  );
}
