/**
 * Katib on the Oversight page: your recent runs, each replayed step by step (the
 * request, every tool call with its input and result, every model call, the answer)
 * and judged sound or flawed. Administrators also see the runs sampled for review
 * (only of people who chose review: on) and a scorecard per agent.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { AskAdmin } from "../components/AskAdmin";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";

export interface RunRow {
  id: string;
  session: string;
  agent: string;
  request: string;
  started: number;
  status: string | null;
  steps: number;
  verdict?: "sound" | "flawed" | null;
  note?: string | null;
  owner?: string;
}

export interface Step {
  seq: number;
  at: number;
  kind: "request" | "model" | "tool" | "answer";
  text?: string;
  tool?: string;
  input?: unknown;
  result?: unknown;
  receipt?: string | null;
  model?: string;
  usage?: Record<string, number>;
}

/** A run with its steps instead of their count, and whether the chain holds. */
type Replay = Omit<RunRow, "steps"> & { intact: boolean; steps: Step[] };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
  return body as T;
}

const seconds = (value: number) => new Date(value * 1000).toLocaleString();
const show = (value: unknown) => (typeof value === "string" ? value : JSON.stringify(value, null, 1));

/** Each step of a run: the request, tool calls with input and result, model calls, the answer. */
export function StepList({ steps }: { steps: Step[] }) {
  return (
    <ol className="space-y-1.5">
      {steps.map((step) => (
        <li key={step.seq} className="rounded-md border p-2 text-xs">
          <div className="font-medium">
            {step.seq + 1}. {step.kind === "tool" ? `Tool: ${step.tool}` : step.kind === "model" ? `Model: ${step.model}` : step.kind === "request" ? "Request" : "Answer"}
          </div>
          {step.text !== undefined && <p className="mt-1 whitespace-pre-wrap break-words">{step.text}</p>}
          {step.kind === "tool" && (
            <details className="mt-1">
              <summary className="cursor-pointer text-muted-foreground">Input and result{step.receipt ? ` · receipt ${step.receipt.slice(0, 12)}` : ""}</summary>
              <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all rounded bg-muted/50 p-2">{show(step.input)}</pre>
              <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all rounded bg-muted/50 p-2">{show(step.result)}</pre>
            </details>
          )}
          {step.kind === "model" && step.usage && (
            <p className="mt-1 text-muted-foreground">{Object.entries(step.usage).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>
          )}
        </li>
      ))}
    </ol>
  );
}

function RunReplay({ id, owner, onJudged }: { id: string; owner?: string; onJudged: () => void }) {
  const [note, setNote] = useState("");
  const path = owner ? `/admin/reviews/${encodeURIComponent(owner)}/${id}` : `/runs/${id}`;
  const run = useQuery({
    queryKey: ["oversight", "run", owner ?? "me", id],
    queryFn: () => call<Replay>(path),
  });
  const judge = (verdict: "sound" | "flawed") =>
    call(`${path}/verdict`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ verdict, note }),
    }).then(() => {
      addToast({ type: "success", title: verdict === "sound" ? "Marked sound" : "Marked flawed: MIZAN learns from it" });
      onJudged();
    }, (error: unknown) => addToast({ type: "error", title: "Not saved", description: error instanceof Error ? error.message : undefined }));

  if (run.isLoading) return <p className="text-sm text-muted-foreground">Loading…</p>;
  if (!run.data) return <p className="text-sm text-muted-foreground">This run is no longer kept.</p>;
  return (
    <div className="space-y-2">
      <p className={run.data.intact ? "text-xs text-muted-foreground" : "text-xs text-destructive"}>
        {run.data.intact ? "Record intact: every step is chained to the one before." : "Record changed after it was written: a step does not match its chain."}
      </p>
      <StepList steps={run.data.steps} />
      <div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor={`note-${id}`}>What was wrong, or why it is sound</label>
        <input id={`note-${id}`} className="input min-w-0 flex-1 text-sm" maxLength={500} value={note}
          placeholder="Note (what was wrong, or why it is fine)" onChange={(e) => setNote(e.target.value)} />
        <Button size="sm" variant="outline" onClick={() => void judge("sound")}>Sound</Button>
        <Button size="sm" variant="destructive" onClick={() => void judge("flawed")}>Flawed</Button>
        {!owner && <AskAdmin kind="run" refId={id} />}
      </div>
    </div>
  );
}

export function RunList({ rows, owner, onJudged }: { rows: RunRow[]; owner?: boolean; onJudged: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!rows.length) return <p className="text-sm text-muted-foreground">No runs here.</p>;
  return (
    <ul className="divide-y rounded-lg border">
      {rows.map((row) => (
        <li key={row.id} className="p-2 text-sm">
          <button type="button" className="focus-ring flex w-full flex-wrap items-center gap-2 rounded text-left"
            aria-expanded={open === row.id} onClick={() => setOpen(open === row.id ? null : row.id)}>
            <span className="min-w-0 flex-1 truncate">{row.request}</span>
            <span className="text-xs text-muted-foreground">
              {row.agent} · {row.steps} steps · {seconds(row.started)}{row.verdict ? ` · ${row.verdict}` : ""}
            </span>
          </button>
          {open === row.id && (
            <div className="mt-2">
              <RunReplay id={row.id} owner={owner ? row.owner : undefined} onJudged={onJudged} />
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

export function RunRecords({ admin }: { admin: boolean }) {
  const queryClient = useQueryClient();
  const reload = () => void queryClient.invalidateQueries({ queryKey: ["oversight"] });
  const mine = useQuery({ queryKey: ["oversight", "runs"], queryFn: () => call<{ runs: RunRow[] }>("/runs") });
  const reviews = useQuery({
    queryKey: ["oversight", "reviews"],
    queryFn: () => call<{ runs: RunRow[]; scorecard: Record<string, { sound: number; flawed: number }> }>("/admin/reviews"),
    enabled: admin,
  });
  return (
    <>
      <section className="card space-y-2 p-4" aria-labelledby="runs-title">
        <h2 id="runs-title" className="font-medium">Your recent runs</h2>
        <p className="text-sm text-muted-foreground">
          Every step of each run, kept for you (secrets covered), to replay and judge. A flawed run teaches MIZAN.
        </p>
        <RunList rows={mine.data?.runs ?? []} onJudged={reload} />
      </section>
      {admin && (
        <section className="card space-y-2 p-4" aria-labelledby="reviews-title">
          <h2 id="reviews-title" className="font-medium">Sampled for review (administrators)</h2>
          <p className="text-sm text-muted-foreground">
            A share of runs (MIZAN_REVIEW_RATE) of people who chose review: on.
          </p>
          <RunList rows={reviews.data?.runs ?? []} owner onJudged={reload} />
          {reviews.data && Object.keys(reviews.data.scorecard).length > 0 && (
            <table className="w-full text-sm">
              <caption className="sr-only">Verdicts per agent</caption>
              <thead><tr className="text-left text-muted-foreground"><th>Agent</th><th>Sound</th><th>Flawed</th></tr></thead>
              <tbody>
                {Object.entries(reviews.data.scorecard).map(([agent, counts]) => (
                  <tr key={agent}><td>{agent}</td><td>{counts.sound}</td><td>{counts.flawed}</td></tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}
    </>
  );
}
