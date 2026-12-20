/**
 * Standup: every run of your agents live, like a team's standup (GET /api/standup).
 * Each tile says what the agent is doing now and for how long; its border says whether
 * it needs you, is blocked, waits on a sub-agent, works, has stalled or is done. Status
 * comes from rules on the server, never from a model. Below: your runs of the last 12
 * hours, each replayable. Administrators also see everyone's runs, without their words.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { useIsAdmin } from "../app/auth";
import { RunList, type RunRow } from "./RunRecords";

type Status = "needs_you" | "blocked" | "waiting" | "working" | "stalled" | "done";

interface LiveRun {
  id: string;
  parent: string | null;
  agent: string;
  status: Status;
  outcome: string | null;
  seconds: number;
  quiet_seconds: number;
  tools: number;
  errors: number;
  tokens: { input: number; output: number };
  doing: { tool: string; seconds: number; about?: string } | null;
  request?: string;
  session?: string;
  paused?: string | null;
  record?: string | null;
  owner_name?: string;
}

interface ExternalSession {
  id: string;
  source: "claude-code" | "codex";
  project: string;
  title: string;
  status: Status | "idle";
  tool: string;
  about: string;
  tool_seconds: number;
  quiet_seconds: number;
  subagents: number;
  subagents_live: number;
}

interface Computer {
  machine: string;
  seconds_ago: number;
  sessions: ExternalSession[];
}

interface Standup {
  now: number;
  live: LiveRun[];
  counts: Partial<Record<Status, number>>;
  recent?: RunRow[];
  external?: Computer[];
}

const SOURCE: Record<ExternalSession["source"], string> = { "claude-code": "Claude Code", codex: "Codex" };

const WORDS: Record<Status, string> = {
  needs_you: "Needs you",
  blocked: "Blocked",
  waiting: "Waiting on a sub-agent",
  working: "Working",
  stalled: "Stalled",
  done: "Done",
};

// The status border and label colour, from the theme's tokens.
const TONE: Record<Status, string> = {
  needs_you: "border-l-primary",
  blocked: "border-l-destructive",
  waiting: "border-l-info",
  working: "border-l-success",
  stalled: "border-l-warning",
  done: "border-l-border",
};
const ORDER: Status[] = ["needs_you", "blocked", "stalled", "working", "waiting", "done"];
// The label: filled for what needs a person, tinted when blocked, plain otherwise.
const CHIP: Partial<Record<Status, string>> = {
  needs_you: "bg-primary text-primary-foreground",
  blocked: "bg-destructive/10 text-destructive",
};

async function get<T>(path: string): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
  return body as T;
}

function duration(seconds: number) {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

/** Seconds since the data arrived (``from``, ms), so timers tick between refreshes. */
function useTick(from: number) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return from ? Math.max(0, (now - from) / 1000) : 0;
}

function Activity({ run, tick }: { run: LiveRun; tick: number }) {
  if (run.status === "done") {
    return <span>{run.outcome === "complete" ? "Finished" : `Ended: ${run.outcome ?? "unknown"}`}</span>;
  }
  if (run.status === "blocked" && run.paused) return <span>{run.paused}</span>;
  if (run.doing) {
    return (
      <span>
        <code className="text-xs">{run.doing.tool}</code>
        {run.doing.about ? ` · ${run.doing.about}` : ""} · {duration(run.doing.seconds + tick)}
      </span>
    );
  }
  if (run.status === "stalled") return <span>No progress for {duration(run.quiet_seconds + tick)}</span>;
  return <span>Thinking</span>;
}

function Tile({ run, subs, tick }: { run: LiveRun; subs: LiveRun[]; tick: number }) {
  const live = run.status !== "done";
  return (
    <li className={`card space-y-2 border-l-4 p-3 ${TONE[run.status]}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{run.agent}</span>
        {run.owner_name && <span className="text-xs text-muted-foreground">for {run.owner_name}</span>}
        <span className={`ml-auto rounded-full px-2 py-0.5 text-xs ${CHIP[run.status] ?? "bg-muted"}`}>{WORDS[run.status]}</span>
      </div>
      {run.request && <p className="line-clamp-2 text-sm">{run.request}</p>}
      <p className="text-sm text-muted-foreground"><Activity run={run} tick={tick} /></p>
      <p className="text-xs text-muted-foreground">
        {duration(run.seconds + (live ? tick : 0))} · {run.tools} tool{run.tools === 1 ? "" : "s"}
        {run.errors ? ` (${run.errors} failed)` : ""} · {run.tokens.input + run.tokens.output} tokens
      </p>
      {run.status === "needs_you" && run.session && (
        <Link className="text-sm font-medium text-brand underline-offset-2 hover:underline" to={`/chat/${encodeURIComponent(run.session)}`}>
          Answer in the chat
        </Link>
      )}
      {subs.length > 0 && (
        <ul className="space-y-1 border-t pt-2" aria-label={`Sub-agents of ${run.agent}`}>
          {subs.map((child) => (
            <li key={child.id} className={`border-l-2 pl-2 text-xs ${TONE[child.status]}`}>
              <span className="font-medium">{child.agent}</span> · {WORDS[child.status]} ·{" "}
              <span className="text-muted-foreground"><Activity run={child} tick={tick} /></span>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

function Board({ data, tick }: { data: Standup; tick: number }) {
  const byParent = new Map<string, LiveRun[]>();
  for (const run of data.live) {
    if (run.parent) byParent.set(run.parent, [...(byParent.get(run.parent) ?? []), run]);
  }
  const ids = new Set(data.live.map((run) => run.id));
  // A sub-agent whose caller is not shown (another person's run) stands on its own.
  const roots = data.live
    .filter((run) => !run.parent || !ids.has(run.parent))
    .sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status));
  if (!roots.length) {
    return (
      <p className="text-sm text-muted-foreground">
        No agent is working now. Start a chat, or run a task from a shell with <code>mizan run</code>.
      </p>
    );
  }
  return (
    <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {roots.map((run) => (
        <Tile key={run.id} run={run} subs={byParent.get(run.id) ?? []} tick={tick} />
      ))}
    </ul>
  );
}

/** Your computer's Claude Code and Codex sessions (scripts/standup_reporter.py). */
function Computers({ computers, tick }: { computers: Computer[]; tick: number }) {
  if (!computers.length) {
    return (
      <p className="text-sm text-muted-foreground">
        To see your Claude Code and Codex sessions here, run <code>scripts/standup_reporter.py</code> on your computer
        with <code>MIZAN_URL</code> and <code>MIZAN_API_KEY</code> set. It sends statuses only, never what you wrote.
      </p>
    );
  }
  return (
    <div className="space-y-4">
      {computers.map((computer) => (
        <div key={computer.machine} className="space-y-2">
          <p className="text-xs text-muted-foreground">
            {computer.machine} · reported {duration(computer.seconds_ago + tick)} ago
          </p>
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {computer.sessions.map((session) => {
              const status = session.status === "idle" ? "done" : session.status;
              return (
                <li key={session.id} className={`card space-y-1 border-l-4 p-3 ${TONE[status]}`}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{SOURCE[session.source]}</span>
                    {session.project && <span className="text-xs text-muted-foreground">{session.project}</span>}
                    <span className={`ml-auto rounded-full px-2 py-0.5 text-xs ${CHIP[status] ?? "bg-muted"}`}>
                      {session.status === "idle" ? "Idle" : WORDS[status]}
                    </span>
                  </div>
                  {session.title && <p className="line-clamp-2 text-sm">{session.title}</p>}
                  <p className="text-sm text-muted-foreground">
                    {session.tool ? (
                      <>
                        <code className="text-xs">{session.tool}</code>
                        {session.about ? ` · ${session.about}` : ""} · {duration(session.tool_seconds + tick)}
                      </>
                    ) : session.status === "idle" ? (
                      "Waiting for your next message"
                    ) : (
                      `Quiet for ${duration(session.quiet_seconds + tick)}`
                    )}
                  </p>
                  {session.subagents > 0 && (
                    <p className="text-xs text-muted-foreground">
                      {session.subagents} sub-agent{session.subagents === 1 ? "" : "s"}, {session.subagents_live} working
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}

function Summary({ counts }: { counts: Standup["counts"] }) {
  const shown = ORDER.filter((status) => counts[status]);
  if (!shown.length) return null;
  return (
    <p className="text-sm text-muted-foreground" aria-live="polite">
      {shown.map((status) => `${counts[status]} ${WORDS[status].toLowerCase()}`).join(" · ")}
    </p>
  );
}

export default function StandupPage() {
  const admin = useIsAdmin();
  const queryClient = useQueryClient();
  const mine = useQuery({
    queryKey: ["standup", "mine"],
    queryFn: () => get<Standup>("/standup"),
    refetchInterval: 2000,
  });
  const everyone = useQuery({
    queryKey: ["standup", "everyone"],
    queryFn: () => get<Standup>("/admin/standup"),
    refetchInterval: 5000,
    enabled: admin,
  });
  const tick = useTick(mine.dataUpdatedAt);
  const tickAll = useTick(everyone.dataUpdatedAt);
  return (
    <div className="page-body mx-auto w-full max-w-6xl space-y-6">
      <header className="space-y-1">
        <h1 className="text-lg font-semibold">Standup</h1>
        <p className="text-sm text-muted-foreground">
          Every run of your agents, live: what each is doing and whether it needs you. Decided by rules, no model, no tokens.
        </p>
        {mine.data && <Summary counts={mine.data.counts} />}
      </header>

      <section aria-labelledby="live-title" className="space-y-3">
        <h2 id="live-title" className="font-medium">Now</h2>
        {mine.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
        {mine.isError && <p className="text-sm text-muted-foreground">The standup could not be loaded. It tries again every few seconds.</p>}
        {mine.data && <Board data={mine.data} tick={tick} />}
      </section>

      {/* How to report a computer is developer setup: only administrators see it before one reports (#128). */}
      {(admin || (mine.data?.external?.length ?? 0) > 0) && (
        <section aria-labelledby="computer-title" className="space-y-3">
          <h2 id="computer-title" className="font-medium">On your computer</h2>
          {mine.data && <Computers computers={mine.data.external ?? []} tick={tick} />}
        </section>
      )}

      <section aria-labelledby="recent-title" className="card space-y-2 p-4">
        <h2 id="recent-title" className="font-medium">Earlier today (12 hours)</h2>
        <p className="text-sm text-muted-foreground">Each run step by step, as its record keeps it. Open one to replay it.</p>
        <RunList rows={mine.data?.recent ?? []} onJudged={() => void queryClient.invalidateQueries({ queryKey: ["standup"] })} />
      </section>

      {admin && (
        <section aria-labelledby="everyone-title" className="card space-y-3 p-4">
          <h2 id="everyone-title" className="font-medium">Everyone (administrators)</h2>
          <p className="text-sm text-muted-foreground">Statuses, agents and tool names only: never what people asked.</p>
          {everyone.data && <Summary counts={everyone.data.counts} />}
          {everyone.data && <Board data={everyone.data} tick={tickAll} />}
        </section>
      )}
    </div>
  );
}
