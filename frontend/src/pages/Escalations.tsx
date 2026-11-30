/**
 * Escalation: a person hands one held action, run or chat of theirs to an administrator
 * with a note ("Ask an admin"); opening it lets administrators see that one case. An
 * administrator answers once, with advice, and for a held action may deny it, never
 * allow it. The person reads the answer here and closes the case.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { StepList, type Step } from "./RunRecords";

type Kind = "held" | "run" | "chat";

interface Case {
  id: string;
  kind: Kind;
  ref: string;
  note: string;
  created: number;
  status: "open" | "answered" | "closed";
  answer?: string | null;
  action?: string | null;
  owner?: string;
  owner_name?: string;
}

interface CaseContext {
  held?: { tool: string; reason?: string; status?: string; created?: string; params: unknown };
  run?: { request: string; agent: string; intact: boolean; steps: Step[] } | null;
  messages?: { role: string; content: string; created_at?: string }[];
}

const KIND_WORDS: Record<Kind, string> = { held: "Held action", run: "Run", chat: "Chat" };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
  return body as T;
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const failed = (title: string) => (error: unknown) =>
  addToast({ type: "error", title, description: error instanceof Error ? error.message : undefined });

const seconds = (value: number) => new Date(value * 1000).toLocaleString();

/** The cases you handed up, and their answers. */
export function MyEscalations() {
  const queryClient = useQueryClient();
  const cases = useQuery({ queryKey: ["oversight", "escalations", "mine"], queryFn: () => call<{ cases: Case[] }>("/escalations") });
  const shown = (cases.data?.cases ?? []).filter((item) => item.status !== "closed");
  const close = (item: Case) =>
    call(`/escalations/${item.id}/close`, { method: "POST" }).then(
      () => void queryClient.invalidateQueries({ queryKey: ["oversight", "escalations"] }),
      failed("Not closed"),
    );
  return (
    <section className="card space-y-2 p-4" aria-labelledby="asked-title">
      <h2 id="asked-title" className="font-medium">Asked of an administrator</h2>
      <p className="text-sm text-muted-foreground">
        Use "Ask an admin" on a held action or one of your runs. An administrator sees that case only, answers once, and may deny a held action, never allow it.
      </p>
      {cases.isError && <p className="text-sm text-muted-foreground">Your questions could not be loaded. Try again.</p>}
      {shown.length ? (
        <ul className="divide-y rounded-lg border text-sm">
          {shown.map((item) => (
            <li key={item.id} className="space-y-1 p-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{KIND_WORDS[item.kind]}</span>
                <span className="text-xs text-muted-foreground">{seconds(item.created)} · {item.status === "open" ? "waiting for an answer" : "answered"}</span>
                <Button size="sm" variant="outline" className="ml-auto" onClick={() => void close(item)}>Close</Button>
              </div>
              {item.note && <p className="text-muted-foreground">You asked: {item.note}</p>}
              {item.answer && (
                <p>
                  <span className="font-medium">Answer:</span> {item.answer}
                  {item.action === "deny" && <span className="text-muted-foreground"> (the held action was denied)</span>}
                </p>
              )}
            </li>
          ))}
        </ul>
      ) : (
        !cases.isError && <p className="text-sm text-muted-foreground">No open questions.</p>
      )}
    </section>
  );
}

function CaseView({ item, onDone }: { item: Case; onDone: () => void }) {
  const [answer, setAnswer] = useState("");
  const shown = useQuery({
    queryKey: ["oversight", "escalations", "case", item.id],
    queryFn: () => call<Case & { context: CaseContext }>(`/admin/escalations/${item.id}`),
  });
  const reply = (deny: boolean) =>
    call(`/admin/escalations/${item.id}/answer`, post({ answer: answer.trim(), deny })).then(() => {
      addToast({ type: "success", title: deny ? "Answered and denied" : "Answered" });
      onDone();
    }, failed("Not answered"));
  const context = shown.data?.context;
  return (
    <div className="space-y-2">
      {shown.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {context?.held && (
        <div className="text-xs">
          <p><code>{context.held.tool}</code> · {context.held.status} · {context.held.reason}</p>
          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all rounded bg-muted/50 p-2">
            {JSON.stringify(context.held.params, null, 1)}
          </pre>
        </div>
      )}
      {context?.run && (
        <>
          <p className="text-xs text-muted-foreground">{context.run.agent} · {context.run.intact ? "record intact" : "record changed after it was written"}</p>
          <StepList steps={context.run.steps} />
        </>
      )}
      {context && !context.held && !context.run && !context.messages?.length && (
        <p className="text-sm text-muted-foreground">What this case was about is no longer kept.</p>
      )}
      {!!context?.messages?.length && (
        <ol className="max-h-72 space-y-1 overflow-auto text-xs">
          {context.messages.map((message, index) => (
            <li key={index} className="rounded-md border p-2">
              <span className="font-medium">{message.role}</span>
              <p className="mt-1 whitespace-pre-wrap break-words">{message.content}</p>
            </li>
          ))}
        </ol>
      )}
      <form className="space-y-2" onSubmit={(event) => { event.preventDefault(); void reply(false); }}>
        <label className="sr-only" htmlFor={`answer-${item.id}`}>Your answer</label>
        <textarea id={`answer-${item.id}`} className="input min-h-20 w-full text-sm" maxLength={2000} required value={answer}
          placeholder="Your answer to them" onChange={(e) => setAnswer(e.target.value)} />
        <div className="flex flex-wrap gap-2">
          <Button size="sm" type="submit" disabled={!answer.trim()}>Answer</Button>
          {item.kind === "held" && (
            <Button size="sm" variant="destructive" type="button" disabled={!answer.trim()} onClick={() => void reply(true)}>
              Answer and deny the action
            </Button>
          )}
        </div>
      </form>
    </div>
  );
}

/** Cases waiting for an administrator, oldest first. */
export function EscalationQueue() {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const cases = useQuery({ queryKey: ["oversight", "escalations", "queue"], queryFn: () => call<{ cases: Case[] }>("/admin/escalations") });
  const done = () => {
    setOpen(null);
    void queryClient.invalidateQueries({ queryKey: ["oversight", "escalations"] });
  };
  return (
    <section className="card space-y-2 p-4" aria-labelledby="escalations-title">
      <h2 id="escalations-title" className="font-medium">Questions from people (administrators)</h2>
      <p className="text-sm text-muted-foreground">
        Each shows only the case its person handed up, secrets covered. Answer once; a held action may be denied, never allowed.
      </p>
      {cases.data?.cases.length ? (
        <ul className="divide-y rounded-lg border">
          {cases.data.cases.map((item) => (
            <li key={item.id} className="p-2 text-sm">
              <button type="button" className="focus-ring flex w-full flex-wrap items-center gap-2 rounded text-left"
                aria-expanded={open === item.id} onClick={() => setOpen(open === item.id ? null : item.id)}>
                <span className="font-medium">{KIND_WORDS[item.kind]}</span>
                <span className="min-w-0 flex-1 truncate">{item.note || "(no note)"}</span>
                <span className="text-xs text-muted-foreground">{item.owner_name || item.owner} · {seconds(item.created)}</span>
              </button>
              {open === item.id && (
                <div className="mt-2">
                  <CaseView item={item} onDone={done} />
                </div>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">{cases.isError ? "The questions could not be loaded." : "No one is waiting for an answer."}</p>
      )}
    </section>
  );
}
