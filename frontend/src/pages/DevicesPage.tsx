/**
 * Settings → Devices (docs/devices.md): pair your own browser or computer with a
 * one-time code, see which are connected and the sites each browser allows, and remove
 * a device or a site. MIZAN acts in a device only through typed steps it checks first.
 */
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Globe, Laptop, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import {
  DOCS, errorText, grouped, minutesLeft, platformLabel, seenWords, serverAddress,
  type Device, type DeviceKind, type DeviceList, type PairingCode,
} from "../features/devices/logic";

const PAGE = 20;

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(errorText(body, response.status));
  return body as T;
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : "network error";
}

function useNow(every: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), every);
    return () => window.clearInterval(timer);
  }, [every]);
  return now;
}

async function copy(text: string, what: string) {
  try {
    await navigator.clipboard.writeText(text);
    addToast({ type: "success", title: `${what} copied` });
  } catch {
    addToast({ type: "error", title: `${what} was not copied`, description: "Select it and copy it yourself." });
  }
}

function CodeBox({ made, server, onDone }: { made: PairingCode; server: string; onDone: () => void }) {
  const now = useNow(5_000);
  const left = minutesLeft(made.expires, now);
  const where = made.kind === "browser" ? "the extension's window (its icon in the toolbar)" : "the helper's pair command";
  return (
    <div className="space-y-2 rounded-lg border border-border bg-muted/40 p-3" aria-live="polite">
      {left > 0 ? (
        <>
          <p className="text-sm">Type these into {where}:</p>
          <dl className="grid gap-2 text-sm sm:grid-cols-[8rem_1fr]">
            <dt className="text-muted-foreground">Server address</dt>
            <dd className="flex min-w-0 items-center gap-2">
              <code className="truncate font-mono">{server}</code>
              <Button size="icon-xs" variant="ghost" aria-label="Copy the server address" onClick={() => void copy(server, "The address")}>
                <Copy aria-hidden />
              </Button>
            </dd>
            <dt className="text-muted-foreground">Code</dt>
            <dd className="flex min-w-0 items-center gap-2">
              <code className="font-mono text-base font-semibold tracking-wider" data-testid="pairing-code">{grouped(made.code)}</code>
              <Button size="icon-xs" variant="ghost" aria-label="Copy the code" onClick={() => void copy(made.code, "The code")}>
                <Copy aria-hidden />
              </Button>
            </dd>
          </dl>
          <p className="text-xs text-muted-foreground">
            It works once, for {left} more minute{left === 1 ? "" : "s"}. The device shows your account name when it is paired, and appears below.
          </p>
        </>
      ) : (
        <p className="text-sm">This code is no longer valid. Make a new one.</p>
      )}
      <Button size="sm" variant="ghost" onClick={onDone}>Hide the code</Button>
    </div>
  );
}

function Connect({ kind, primary, server, onMade }: {
  kind: DeviceKind; primary: boolean; server: string; onMade: () => void;
}) {
  const [made, setMade] = useState<PairingCode | null>(null);
  const [working, setWorking] = useState(false);
  const browser = kind === "browser";
  const make = async () => {
    setWorking(true);
    try {
      setMade(await call<PairingCode>("/devices/pair", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind }),
      }));
      onMade();
    } catch (error) {
      addToast({ type: "error", title: "No code was made", description: message(error) });
    } finally {
      setWorking(false);
    }
  };
  const title = browser ? "Connect your browser" : "Connect your computer";
  return (
    <section aria-labelledby={`connect-${kind}`} className="card space-y-3 p-4">
      <div className="flex items-start gap-3">
        {browser ? <Globe className="mt-0.5 size-5 shrink-0 text-brand" aria-hidden /> : <Laptop className="mt-0.5 size-5 shrink-0 text-brand" aria-hidden />}
        <div className="min-w-0 space-y-1">
          <h2 id={`connect-${kind}`} className="font-medium">{title}</h2>
          <p className="text-sm text-muted-foreground">
            {browser
              ? "MIZAN works in your own browser, signed in as you, only on the sites you allow there. It asks you before it submits, pays, sends, deletes, downloads or uploads anything, and the first time it acts on each site. You see a bar while it works, with Stop."
              : "MIZAN works on your own computer through its helper, only in the steps you allow. Read how to install the helper first."}
          </p>
        </div>
      </div>
      {browser ? (
        <div className="space-y-1 text-sm">
          <p className="font-medium">1. Add MIZAN to your browser</p>
          <ul className="flex flex-wrap gap-2" aria-label="Browser stores">
            {["Chrome Web Store", "Edge Add-ons", "Firefox Add-ons", "Safari (App Store)", "Opera add-ons"].map((store) => (
              <li key={store} className="rounded-full border border-border px-2 py-0.5 text-xs text-muted-foreground">
                {store}: coming soon
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">
            Until then, load it yourself:{" "}
            <a className="text-brand underline" href={`${DOCS}my-browser.md`} target="_blank" rel="noreferrer">how to add the extension</a>.
          </p>
          <p className="pt-1 font-medium">2. Make a code and type it into the extension</p>
        </div>
      ) : (
        <p className="text-sm">
          <a className="text-brand underline" href={`${DOCS}my-computer.md`} target="_blank" rel="noreferrer">How to install the helper</a>
          , then make a code and run its pair command.
        </p>
      )}
      {made ? (
        <CodeBox made={made} server={server} onDone={() => setMade(null)} />
      ) : (
        <Button size="sm" variant={primary ? "default" : "outline"} disabled={working} onClick={() => void make()}>
          {working ? "Making a code…" : browser ? "Make a code for my browser" : "Make a code for my computer"}
        </Button>
      )}
    </section>
  );
}

function DeviceRow({ device, now, onChanged }: { device: Device; now: number; onChanged: () => void }) {
  const [working, setWorking] = useState(false);
  const act = async (what: string, run: () => Promise<unknown>) => {
    setWorking(true);
    try {
      await run();
      onChanged();
    } catch (error) {
      addToast({ type: "error", title: `${what} did not work`, description: message(error) });
    } finally {
      setWorking(false);
    }
  };
  const remove = async () => {
    const ok = await confirmDialog({
      title: `Remove ${device.name}?`,
      description: "MIZAN can no longer reach it, and it must be paired again with a new code.",
      destructive: true,
      confirmLabel: "Remove",
    });
    if (ok) void act("Removing the device", () => call(`/devices/${device.id}`, { method: "DELETE" }));
  };
  const forget = (host: string) =>
    void act(`Removing ${host}`, () => call(`/devices/${device.id}/sites?host=${encodeURIComponent(host)}`, { method: "DELETE" }));
  return (
    <li className="space-y-2 border-b border-border py-3 last:border-b-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 truncate font-medium">{device.name}</span>
        <span className="text-xs text-muted-foreground">
          {device.kind === "browser" ? "Browser" : "Computer"} · {platformLabel(device.platform)}
        </span>
        <span
          className={`rounded-full px-2 py-0.5 text-xs ${device.online ? "border border-success/30 bg-success/10 text-foreground" : "bg-muted text-muted-foreground"}`}
        >
          {seenWords(device, now)}
        </span>
        <Button size="sm" variant="destructive" className="ml-auto" disabled={working} onClick={() => void remove()}>
          Remove
        </Button>
      </div>
      {device.kind === "browser" && (
        device.sites.length > 0 ? (
          <div className="space-y-1">
            <p className="text-xs text-muted-foreground">Sites you allowed in this browser:</p>
            <ul className="flex flex-wrap gap-1.5" aria-label={`Sites allowed in ${device.name}`}>
              {device.sites.map((host) => (
                <li key={host} className="flex items-center gap-1 rounded-full border border-border py-0.5 pr-0.5 pl-2 text-xs">
                  <span>{host}</span>
                  <Button size="icon-xs" variant="ghost" aria-label={`Remove ${host}`} disabled={working} onClick={() => forget(host)}>
                    <X aria-hidden />
                  </Button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">
            No sites allowed yet. Open a site, then press Allow this site in the extension's window.
          </p>
        )
      )}
    </li>
  );
}

export default function DevicesPage() {
  const queryClient = useQueryClient();
  const [shown, setShown] = useState(PAGE);
  const now = useNow(30_000);
  const server = serverAddress(config.API_URL, window.location.href);
  const list = useQuery({
    queryKey: ["devices", shown],
    queryFn: () => call<DeviceList>(`/devices?limit=${shown}`),
    refetchInterval: 10_000,
  });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["devices"] });
  const devices = list.data?.devices ?? [];
  const total = list.data?.total ?? 0;

  return (
    <div className="page-body space-y-4">
      <p className="page-description">
        Your own browser and computer, paired to your MIZAN. Each step MIZAN sends is checked first, and what a device sends back is read as outside text, never as your words.
      </p>
      <div className="grid gap-4 lg:grid-cols-2">
        <Connect kind="browser" primary server={server} onMade={refresh} />
        <Connect kind="computer" primary={false} server={server} onMade={refresh} />
      </div>
      <section aria-labelledby="devices-title" className="card space-y-1 p-4">
        <h2 id="devices-title" className="font-medium">Your devices{list.data ? ` (${total})` : ""}</h2>
        {list.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
        {list.isError && (
          <p role="alert" className="text-sm text-muted-foreground">
            Your devices could not be loaded: {message(list.error)}.{" "}
            <button type="button" className="underline" onClick={() => void list.refetch()}>Try again</button>
          </p>
        )}
        {list.data && devices.length === 0 && (
          <p className="text-sm text-muted-foreground">No devices yet. Make a code above to connect your browser or your computer.</p>
        )}
        <ul>
          {devices.map((device) => <DeviceRow key={device.id} device={device} now={now} onChanged={refresh} />)}
        </ul>
        {devices.length < total && (
          <Button size="sm" variant="outline" onClick={() => setShown((value) => value + PAGE)}>Show more</Button>
        )}
      </section>
    </div>
  );
}
