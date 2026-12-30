import { useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowsClockwise } from "@phosphor-icons/react";
import { errorMessage, getOsSync, syncOsNow } from "../lib/api";
import { formatDate } from "../lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, Spinner } from "./ui/primitives";
import { Button } from "./ui/button";

/** Owner (29 Dec 2026): this app and CELED OS exchange their data by themselves. Here it can be seen, and done at once. */
export default function OsSync({ canSync, onSynced }) {
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = () => getOsSync().then((s) => alive && setState(s)).catch(() => {});
    load();
    const t = setInterval(load, 60000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  const sync = async () => {
    setBusy(true);
    try {
      const s = await syncOsNow();
      setState(s);
      if (s.error || s.both_error) toast.error(s.error || s.both_error);
      else toast.success("Synced with CELED OS");
      onSynced?.();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (!state) return null;
  const uploads = `${state.waiting} upload${state.waiting === 1 ? "" : "s"}`;
  return (
    <Card data-testid="os-sync">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
        <div>
          <CardTitle>CELED OS sync</CardTitle>
          <CardDescription>Labels and packet scans go to CELED OS within a minute, SKU items after a change. Its own scans come every 10 minutes from 9 am to 9 pm, its new SKUs and photos every 3 hours.</CardDescription>
        </div>
        {canSync && state.connected && (
          <Button variant="outline" onClick={sync} disabled={busy} data-testid="os-sync-now">
            {busy ? <Spinner /> : <ArrowsClockwise size={16} />} Sync now
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-1 text-sm">
        {!state.connected ? (
          <p className="font-semibold text-danger">CELED OS is not connected. Open Labels in CELED OS and press Connect Label Studio.</p>
        ) : (
          <>
            <p data-testid="os-sync-labels">
              <b>Labels to CELED OS:</b> {state.waiting ? `${uploads} waiting, sent by itself` : "all sent"}
              {state.sent && `, last on ${formatDate(state.sent)}`}
            </p>
            {state.send_error && <p className="text-danger" role="alert">{state.send_error}</p>}
            <p data-testid="os-sync-scans">
              <b>Packet scans, both ways:</b> {state.scans_waiting ? `${state.scans_waiting} waiting, sent by itself` : "all sent"}
              {state.scans_took && `, last came from CELED OS on ${formatDate(state.scans_took)}`}
            </p>
            {state.scans_refused && <p className="text-danger" role="alert">{state.scans_refused}</p>}
            <p data-testid="os-sync-items">
              <b>SKU items to CELED OS:</b> {state.items_sent ? `last sent on ${formatDate(state.items_sent)}` : "not sent yet"}
            </p>
            {state.both_error && state.both_error !== state.error && <p className="text-danger" role="alert">{state.both_error}</p>}
            <p data-testid="os-sync-skus">
              <b>SKUs and photos from CELED OS:</b>{" "}
              {state.took ? `last came on ${formatDate(state.took)}${state.took_from === "pc" ? ", from the CELED OS on the PC" : ""}` : "none since this was added"}
              {state.next && `. Next try ${formatDate(state.next)}`}
            </p>
            {state.error && <p className="text-danger" role="alert" data-testid="os-sync-error">{state.error}</p>}
          </>
        )}
      </CardContent>
    </Card>
  );
}
