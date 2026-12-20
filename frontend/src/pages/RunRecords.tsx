/**
 * Katib on the Oversight page: your recent runs, each replayed step by step (the
 * request, every tool call with its input and result, every model call, the answer)
 * and judged sound or flawed, and (where debug mode is open) one of your runs sent again
 * through the harness as it is now, its tools answered from the record. Administrators
 * also see the runs sampled for review (only of people who chose review: on) and a
 * scorecard per agent.
 */
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { AskAdmin } from "../components/AskAdmin";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { createDraft } from "../features/skills/recorder";
import {
  grouped,
  highlights,
  pauses,
  rerunSummary,
  type Highlight,
  type RerunCall,
  type RerunResult,
  type RerunSide,
} from "../utils/replay";

export interface RunRow {
  id: string;
  session: string;
  agent: string;
  /** The agent's name; null when it is no longer here (an older list sends none). */
  agent_name?: string | null;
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
  /** A sub-agent's step: its id ("angle-2") and label (its objective). */
  by?: string;
  by_label?: string;
}

/** A run with its steps instead of their count, and whether the chain holds. */
type Replay = Omit<RunRow, "steps"> & { intact: boolean; steps: Step[] };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    // A refusal with a code (a rerun's 409) carries its message under detail.message.
    const said = typeof body.detail === "string" ? body.detail : body.detail?.message;
    throw new Error(typeof said === "string" ? said : `Request failed (${response.status})`);
  }
  return body as T;
}

const seconds = (value: number) => new Date(value * 1000).toLocaleString();
const show = (value: unknown) => (typeof value === "string" ? value : JSON.stringify(value, null, 1));

function StepItem({ step, marked, anchor }: { step: Step; marked?: Set<number>; anchor?: string }) {
  return (
    <li id={anchor ? `${anchor}-${step.seq}` : undefined}
      className={`rounded-md border p-2 text-xs ${marked?.has(step.seq) ? "border-destructive/60 bg-destructive/5" : ""}`}>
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
  );
}

/** Each step of a run: the request, tool calls with input and result, model calls, the
 * answer; a sub-agent's steps under its label, numbered as recorded. ``limit``: show only
 * the first steps in recorded order (playing); ``marked``: steps highlighted; ``anchor``: a
 * prefix for each step's element id, to jump to it. */
export function StepList({ steps, limit, marked, anchor }: { steps: Step[]; limit?: number; marked?: Set<number>; anchor?: string }) {
  return (
    <ol className="space-y-1.5">
      {grouped(steps.slice(0, limit ?? steps.length)).map((entry) =>
        entry.kind === "step" ? (
          <StepItem key={entry.step.seq} step={entry.step} marked={marked} anchor={anchor} />
        ) : (
          <li key={`by-${entry.by}`} className="rounded-md border border-dashed p-2 text-xs">
            <div className="font-medium">Sub-agent: <span className="break-words">{entry.label}</span></div>
            <ol className="mt-1.5 space-y-1.5 border-l pl-2" aria-label={`Steps of the sub-agent ${entry.label}`}>
              {entry.steps.map((step) => <StepItem key={step.seq} step={step} marked={marked} anchor={anchor} />)}
            </ol>
          </li>
        ))}
    </ol>
  );
}

const SPEEDS = [1, 2, 4, 8];
const SERIOUS = new Set(["error", "loop"]);

/** The steps, played at their recorded pace (1x–8x, long pauses cut short), with a bar of
 * the moments worth a look: failures, a repeated failure, denials, holds, long waits. */
function Playback({ id, steps }: { id: string; steps: Step[] }) {
  const [shown, setShown] = useState<number | null>(null); // null: every step
  const [speed, setSpeed] = useState(2);
  const marks = useMemo(() => highlights(steps), [steps]);
  const waits = useMemo(() => pauses(steps, speed), [steps, speed]);
  const marked = useMemo(() => new Set(marks.filter((m) => SERIOUS.has(m.kind)).map((m) => m.seq)), [marks]);
  const playing = shown !== null && shown < steps.length;
  useEffect(() => {
    if (shown === null || shown >= steps.length) return;
    const timer = window.setTimeout(() => setShown(shown + 1), waits[shown] ?? 0);
    return () => window.clearTimeout(timer);
  }, [shown, steps.length, waits]);
  const jump = (mark: Highlight) => {
    setShown(null);
    window.setTimeout(() => document.getElementById(`step-${id}-${mark.seq}`)?.scrollIntoView({ block: "center", behavior: "smooth" }), 0);
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Button size="sm" variant="outline" onClick={() => setShown(playing ? null : 1)}>
          {playing ? "Show all" : "Play"}
        </Button>
        <label className="sr-only" htmlFor={`speed-${id}`}>Playback speed</label>
        <select id={`speed-${id}`} className="input w-auto py-1 text-xs" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
          {SPEEDS.map((value) => <option key={value} value={value}>{value}x</option>)}
        </select>
        {playing && <span className="text-muted-foreground" aria-live="polite">Step {shown} of {steps.length}</span>}
      </div>
      {marks.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label="Moments worth a look">
          {marks.map((mark, index) => (
            <li key={`${mark.seq}-${mark.kind}-${index}`}>
              <button type="button"
                className={`focus-ring rounded-full px-2 py-0.5 text-xs ${SERIOUS.has(mark.kind) ? "bg-destructive/10 text-destructive" : "bg-muted"}`}
                onClick={() => jump(mark)}>
                {mark.seq + 1}. {mark.label}
              </button>
            </li>
          ))}
        </ul>
      )}
      <StepList steps={steps} limit={shown ?? undefined} marked={marked} anchor={`step-${id}`} />
    </div>
  );
}

const STATUS: Record<string, string> = {
  complete: "Finished",
  failed: "Failed",
  raised: "Stopped by an error",
  timed_out: "Ran out of time",
  interrupted: "Interrupted",
  stopped: "Stopped by you",
};

function RerunColumn({ title, side, at }: { title: string; side: RerunSide; at: number | null }) {
  const usage = side.usage;
  return (
    <div className="min-w-0 space-y-1.5 rounded-md border p-2 text-xs">
      <h4 className="font-medium">{title}</h4>
      <p className="text-muted-foreground">
        {STATUS[side.status] ?? side.status}
        {side.error ? ` · ${side.error}` : ""}
        {usage ? ` · ${usage.model_calls ?? 0} model calls${usage.cost_usd != null ? ` · $${usage.cost_usd.toFixed(4)}` : ""}` : ""}
      </p>
      {side.tools.length ? (
        <ol className="space-y-1">
          {side.tools.map((call: RerunCall, index) => (
            <li key={`${index}-${call.params_sha256}`}
              className={`flex flex-wrap items-center gap-1.5 rounded px-1.5 py-1 ${index === at ? "border border-warning/60" : ""}`}>
              <span>{index + 1}. {call.tool}</span>
              {!call.ok && <span className="text-muted-foreground">failed</span>}
              {call.served === true && <Badge variant="secondary">from the record</Badge>}
              {call.served === false && <Badge variant="outline" className="border-warning/60">refused: not recorded</Badge>}
              {index === at && <span className="text-muted-foreground">first difference</span>}
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-muted-foreground">No tool calls.</p>
      )}
      <p className="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded bg-muted/50 p-2">
        {side.answer || "No answer."}
      </p>
    </div>
  );
}

/** One of your runs sent again through the harness as it is now: its tools are answered
 * from this record (a call it does not hold is refused, never run) and its model calls
 * are real and charged to you. Shown where debug mode is open, as the server checks. */
function Rerun({ id }: { id: string }) {
  const rerun = useMutation({
    mutationFn: () =>
      call<RerunResult>(`/runs/${id}/rerun`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }),
      }),
  });
  const result = rerun.data;
  return (
    <div className="space-y-2 rounded-md border border-dashed p-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" disabled={rerun.isPending} onClick={() => rerun.mutate()}>
          {rerun.isPending ? "Rerunning…" : result ? "Rerun again" : "Rerun with the current harness"}
        </Button>
        <p className="min-w-0 flex-1 text-xs text-muted-foreground">
          Sends this request through MIZAN as it is now. No tool runs: each call gets the result
          this record kept, and a call it did not keep is refused. Model calls are charged.
        </p>
      </div>
      <p className="sr-only" aria-live="polite">
        {rerun.isPending ? "Rerunning" : result ? rerunSummary(result) : rerun.isError ? "The rerun failed" : ""}
      </p>
      {rerun.isError && (
        <p className="text-xs text-destructive">
          Not rerun: {rerun.error instanceof Error ? rerun.error.message : "the server did not answer"}. Try
          again, or rerun a newer run.
        </p>
      )}
      {result && (
        <div className="space-y-2">
          <p className="text-xs">{rerunSummary(result)}</p>
          <div className="grid gap-2 md:grid-cols-2">
            <RerunColumn title="As recorded" side={result.before} at={result.diverged_at} />
            <RerunColumn title="Now" side={result.after} at={result.diverged_at} />
          </div>
        </div>
      )}
    </div>
  );
}

function RunReplay({ id, owner, onJudged }: { id: string; owner?: string; onJudged: () => void }) {
  const [note, setNote] = useState("");
  const navigate = useNavigate();
  const path = owner ? `/admin/reviews/${encodeURIComponent(owner)}/${id}` : `/runs/${id}`;
  const run = useQuery({
    queryKey: ["oversight", "run", owner ?? "me", id],
    queryFn: () => call<Replay>(path),
  });
  // A rerun is open as debug mode is (MIZAN_DEBUG_MODE), and only for your own runs.
  const debug = useQuery({
    queryKey: ["oversight", "debug-status"],
    queryFn: () => call<{ enabled: boolean }>("/debug/status"),
    enabled: !owner,
    staleTime: 5 * 60_000,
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

  // Tadwin (docs/skill-recorder.md): a run that finished well becomes a skill draft,
  // reviewed on the Skills page before it is ever used.
  const record = useMutation({
    mutationFn: () => createDraft(id),
    onSuccess: (draft) => navigate(`/settings/skills?tab=drafts&draft=${encodeURIComponent(draft.id)}`),
    onError: (error: unknown) =>
      addToast({ type: "error", title: "Not saved as a skill", description: error instanceof Error ? error.message : undefined }),
  });

  if (run.isLoading) return <p className="text-sm text-muted-foreground">Loading…</p>;
  if (!run.data) return <p className="text-sm text-muted-foreground">This run is no longer kept.</p>;
  return (
    <div className="space-y-2">
      <p className={run.data.intact ? "text-xs text-muted-foreground" : "text-xs text-destructive"}>
        {run.data.intact ? "Record intact: every step is chained to the one before." : "Record changed after it was written: a step does not match its chain."}
      </p>
      <Playback id={id} steps={run.data.steps} />
      <div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor={`note-${id}`}>What was wrong, or why it is sound</label>
        <input id={`note-${id}`} className="input min-w-0 flex-1 text-sm" maxLength={500} value={note}
          placeholder="Note (what was wrong, or why it is fine)" onChange={(e) => setNote(e.target.value)} />
        <Button size="sm" variant="outline" onClick={() => void judge("sound")}>Sound</Button>
        <Button size="sm" variant="destructive" onClick={() => void judge("flawed")}>Flawed</Button>
        {!owner && <AskAdmin kind="run" refId={id} />}
        {!owner && run.data.status === "complete" && (
          <Button size="sm" variant="outline" disabled={record.isPending} onClick={() => record.mutate()}>
            {record.isPending ? "Making a draft…" : "Save as skill"}
          </Button>
        )}
        {!owner && run.data.status === "interrupted" && run.data.session && (
          <Button size="sm" onClick={() => navigate(`/chat/${encodeURIComponent(run.data.session)}?continue=${id}`)}>
            Continue in its chat
          </Button>
        )}
      </div>
      {!owner && debug.data?.enabled && <Rerun id={id} />}
    </div>
  );
}

function agentLabel(row: RunRow): string {
  if (row.agent_name === null) return "An agent no longer here";
  return row.agent_name || row.agent;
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
              {agentLabel(row)} · {row.steps} steps · {seconds(row.started)}{row.status === "interrupted" ? " · interrupted" : ""}{row.verdict ? ` · ${row.verdict}` : ""}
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
  // ?run=<id>: an answer's "Open this run's record" link (a Katib record id, 32 hex).
  const [params] = useSearchParams();
  const asked = params.get("run") ?? "";
  const linked = /^[0-9a-f]{32}$/.test(asked) ? asked : "";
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
      {linked && (
        <section className="card space-y-2 p-4" aria-labelledby="linked-run-title">
          <h2 id="linked-run-title" className="font-medium">This run</h2>
          <p className="text-sm text-muted-foreground">The run an answer links to, step by step.</p>
          <RunReplay id={linked} onJudged={reload} />
        </section>
      )}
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
            A random share of the runs of people who agreed to have their runs reviewed. The share is the{" "}
            <span title="MIZAN_REVIEW_RATE">review rate</span> in Settings → Developer → System settings.
          </p>
          <RunList rows={reviews.data?.runs ?? []} owner onJudged={reload} />
          {Object.keys(reviews.data?.scorecard ?? {}).length > 0 && (
            <table className="w-full text-sm">
              <caption className="sr-only">Verdicts per agent</caption>
              <thead><tr className="text-left text-muted-foreground"><th>Agent</th><th>Sound</th><th>Flawed</th></tr></thead>
              <tbody>
                {Object.entries(reviews.data?.scorecard ?? {}).map(([agent, counts]) => (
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
