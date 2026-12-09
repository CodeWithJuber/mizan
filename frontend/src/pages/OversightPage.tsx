/**
 * Oversight: the human-in-the-loop controls in one place.
 *
 * Everyone: pause your own unattended runs (watchers, schedules), see what MIZAN held
 * for you and what expired undecided, and read the answers to what you asked an
 * administrator. Administrators also: pause everything, a person, an agent or every
 * unattended run (Waqf), resume what a circuit breaker paused, give the second decision
 * on dual-control actions, and answer people's questions (escalations).
 */
import { PageTitle } from "../app/PageTitle";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { useIsAdmin } from "../app/auth";
import { EscalationQueue, MyEscalations } from "./Escalations";
import { RunRecords } from "./RunRecords";

interface Pause {
  id: string;
  scope: string;
  target?: string;
  reason: string;
  at: string;
  auto?: boolean;
}

interface Held {
  id: string;
  tool: string;
  reason?: string;
  owner_id?: string;
  params: unknown;
  params_sha256: string;
  created: string;
  status?: string;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
  return body as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const failed = (title: string) => (error: unknown) =>
  addToast({ type: "error", title, description: error instanceof Error ? error.message : undefined });

const SCOPE_WORDS: Record<string, string> = {
  all: "Everything",
  user: "One person's runs",
  agent: "One agent",
  user_agent: "One person's copy of an agent",
  unattended: "Every unattended run",
  own_unattended: "Your unattended runs",
};

function when(value?: string) {
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleString() : "";
}

export default function OversightPage() {
  const admin = useIsAdmin();
  const queryClient = useQueryClient();
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["oversight"] });
  const mine = useQuery({ queryKey: ["oversight", "mine"], queryFn: () => call<{ pauses: Pause[] }>("/me/pause") });
  const held = useQuery({
    queryKey: ["oversight", "held"],
    queryFn: () => call<{ held: Held[]; expired: Held[]; backlog: { pending: number; oldest: string | null } }>("/chat/held"),
  });
  const ownPause = mine.data?.pauses.find((p) => p.scope === "own_unattended");

  return (
    <div className="page-body mx-auto w-full max-w-3xl space-y-6">
      <header>
        <PageTitle as="h1" term="Waqf" className="text-lg">Oversight</PageTitle>
        <p className="text-sm text-muted-foreground">
          What people decide, and how to stop MIZAN. A pause stops runs before their next step; only a person resumes them.
        </p>
      </header>

      <section className="card space-y-2 p-4" aria-labelledby="own-runs">
        <h2 id="own-runs" className="font-medium">Your runs</h2>
        {mine.data?.pauses.length ? (
          <ul className="space-y-1 text-sm">
            {mine.data.pauses.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{SCOPE_WORDS[p.scope] ?? p.scope}</span>
                <span className="text-muted-foreground">paused: {p.reason} · {when(p.at)}</span>
                {p.scope === "user_agent" && (
                  <Button size="sm" variant="outline" className="ml-auto"
                    onClick={() => call(`/me/pause/${p.id}`, { method: "DELETE" }).then(refresh, failed("Not resumed"))}>
                    I looked: resume it
                  </Button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">Nothing stops your runs.</p>
        )}
        {ownPause ? (
          <Button variant="outline" onClick={() => call(`/me/pause/${ownPause.id}`, { method: "DELETE" }).then(refresh, failed("Not resumed"))}>
            Resume my unattended runs
          </Button>
        ) : (
          <Button variant="outline" onClick={() => call("/me/pause", json("POST", { reason: "Paused by me" })).then(refresh, failed("Not paused"))}>
            Pause my watchers and schedules
          </Button>
        )}
      </section>

      <section className="card space-y-2 p-4" aria-labelledby="held-title">
        <h2 id="held-title" className="font-medium">Held for you</h2>
        <p className="text-sm text-muted-foreground">
          {held.data
            ? held.data.backlog.pending
              ? `${held.data.backlog.pending} waiting, the oldest since ${when(held.data.backlog.oldest ?? undefined)}. Decide them where they appear in your chats.`
              : "Nothing waits for your decision."
            : "Loading…"}
        </p>
        {!!held.data?.expired.length && (
          <details>
            <summary className="cursor-pointer text-sm">Expired undecided ({held.data.expired.length})</summary>
            <ul className="mt-1 space-y-1 text-xs text-muted-foreground">
              {held.data.expired.map((item) => (
                <li key={item.id}><code className="text-foreground">{item.tool}</code> · {item.reason} · {when(item.created)}</li>
              ))}
            </ul>
          </details>
        )}
      </section>

      <RunRecords admin={admin} />

      <MyEscalations />

      {admin && <EscalationQueue />}

      {admin && <AdminControls onChange={refresh} />}
    </div>
  );
}

function AdminControls({ onChange }: { onChange: () => void }) {
  const [scope, setScope] = useState("all");
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const pauses = useQuery({ queryKey: ["oversight", "pauses"], queryFn: () => call<{ pauses: Pause[] }>("/admin/pause") });
  const checks = useQuery({ queryKey: ["oversight", "checks"], queryFn: () => call<{ held: Held[] }>("/admin/held/checks") });
  const reload = () => {
    onChange();
    void pauses.refetch();
    void checks.refetch();
  };
  const needsTarget = scope === "user" || scope === "agent";

  const decide = (item: Held, decision: "allow" | "deny") =>
    call<{ status: string }>(`/admin/held/${item.id}`, json("POST", { decision, params_sha256: item.params_sha256 }))
      .then((done) => {
        addToast({ type: "success", title: done.status === "waiting" ? "Allowed: now waiting for its owner" : `Decided: ${done.status}` });
        reload();
      }, failed("Not decided"));

  return (
    <>
      <section className="card space-y-3 p-4" aria-labelledby="pause-title">
        <h2 id="pause-title" className="font-medium">Pause (administrators)</h2>
        <form
          className="grid gap-2 sm:grid-cols-[1fr_1fr_2fr_auto] sm:items-end"
          onSubmit={(event) => {
            event.preventDefault();
            call("/admin/pause", json("POST", { scope, target: needsTarget ? target.trim() : "", reason: reason.trim() }))
              .then(() => {
                setReason("");
                reload();
              }, failed("Not paused"));
          }}
        >
          <div className="space-y-1">
            <Label htmlFor="pause-scope">What</Label>
            <select id="pause-scope" className="input w-full" value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="all">Everything</option>
              <option value="unattended">Every unattended run</option>
              <option value="user">One person</option>
              <option value="agent">One agent</option>
            </select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="pause-target">{scope === "agent" ? "Agent id" : "User id"}</Label>
            <Input id="pause-target" disabled={!needsTarget} value={target} onChange={(e) => setTarget(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="pause-reason">Why</Label>
            <Input id="pause-reason" required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
          </div>
          <Button type="submit" variant="destructive" disabled={!reason.trim() || (needsTarget && !target.trim())}>Pause</Button>
        </form>
        {pauses.data?.pauses.length ? (
          <ul className="divide-y rounded-lg border text-sm">
            {pauses.data.pauses.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-2 p-2">
                <span className="font-medium">{SCOPE_WORDS[p.scope] ?? p.scope}{p.target ? ` · ${p.target}` : ""}</span>
                <span className="text-muted-foreground">{p.auto ? "circuit breaker: " : ""}{p.reason}</span>
                <Button size="sm" variant="outline" className="ml-auto"
                  onClick={() => call(`/admin/pause/${p.id}`, { method: "DELETE" }).then(reload, failed("Not resumed"))}>
                  Resume
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">Nothing is paused.</p>
        )}
      </section>

      <section className="card space-y-2 p-4" aria-labelledby="checks-title">
        <h2 id="checks-title" className="font-medium">Second decisions (dual control)</h2>
        <p className="text-sm text-muted-foreground">
          Actions of tools named in MIZAN_DUAL_CONTROL_TOOLS run only when their owner and a different administrator both allow them.
        </p>
        {checks.data?.held.length ? (
          <ul className="space-y-2">
            {checks.data.held.map((item) => (
              <li key={item.id} className="rounded-lg border p-2 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <code>{item.tool}</code>
                  <span className="text-muted-foreground">for {item.owner_id} · {when(item.created)} · fingerprint {item.params_sha256.slice(0, 12)}</span>
                  <span className="ml-auto flex gap-2">
                    <Button size="sm" onClick={() => void decide(item, "allow")}>Allow</Button>
                    <Button size="sm" variant="outline" onClick={() => void decide(item, "deny")}>Deny</Button>
                  </span>
                </div>
                <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-all rounded bg-muted/50 p-2 text-xs">
                  {JSON.stringify(item.params, null, 1)}
                </pre>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">Nothing waits for a second decision.</p>
        )}
      </section>
    </>
  );
}
