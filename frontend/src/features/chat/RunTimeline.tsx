/**
 * One place for what MIZAN is doing on a reply: thinking, tool steps (with
 * diffs), the plan, skills and approval prompts. While a reply runs it is open,
 * showing the newest steps; afterwards it folds into how the run ended
 * ("Done · 12s · 5 steps", "Stopped by you · …") above the answer. The plan stays
 * outside the fold.
 */
import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Check, ChevronRight, CircleDashed, CircleSlash, Eye, FolderPlus, Hand, ListTodo, LoaderCircle, ShieldAlert, Sparkles, Square, X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { DiffView, type ApprovalDecision } from "../../components/AgentActivity";
import {
  type AgentActivity, type ApprovalRequest, type ApprovalScope, type ExactPart, type ToolCall, approvalHeadline, approvalParts,
  latestNote, toolLabel,
} from "../../utils/agentActivity";
import { useScrollStop } from "../../hooks/useScrollStop";
import { OUTCOME_LABELS, type RunOutcome } from "./runOutcome";
import { phaseLabel } from "../../utils/chatRecovery.ts";
import type { ThinkingTrace } from "../../types/ruh";
import type { RunProgress } from "./ChatProvider";
import { ElicitationPrompt } from "./ElicitationPrompt";
import { ComposedAddressPrompt } from "./ComposedAddressPrompt";
import { cardRows, cardTitle, reasonBesides } from "../phone/logic";
import type { ElicitationAction } from "../../utils/elicitation";

function seconds(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

function useElapsed(startedAt: number | undefined): number {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!startedAt) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [startedAt]);
  return startedAt ? now - startedAt : 0;
}

/** Characters of the exact parameters a fold shows. */
const FOLD_ROOM = 4000;
const count = (n: number) => n.toLocaleString("en-US");

function inputPreview(input: unknown): string {
  if (input == null) return "";
  try {
    const text = JSON.stringify(input, null, 2);
    return text.length > FOLD_ROOM
      ? `${text.slice(0, FOLD_ROOM)}…\nCut here: ${count(text.length - FOLD_ROOM)} more characters not shown.`
      : text;
  } catch {
    return String(input);
  }
}

/** One step. `live`: the run still works; a step left running in a finished run was cut
 *  off (a Stop, a lost connection) and no longer spins. */
function ToolStep({ call, live }: { call: ToolCall; live: boolean }) {
  const [open, setOpen] = useState(false);
  const expandable = Boolean(call.diff || call.summary || call.input);
  return (
    <li>
      <button
        type="button"
        onClick={() => expandable && setOpen((value) => !value)}
        aria-expanded={expandable ? open : undefined}
        className={cn(
          "flex min-h-7 w-full items-center gap-2 rounded-md px-1.5 py-1 text-left text-sm",
          expandable && "hover:bg-muted",
        )}
      >
        {call.status === "running" && live ? (
          <LoaderCircle className="size-3.5 shrink-0 animate-spin text-brand motion-reduce:animate-none" aria-label="running" />
        ) : call.status === "running" ? (
          <CircleSlash className="size-3.5 shrink-0 text-muted-foreground" aria-label="did not finish" />
        ) : call.status === "failed" ? (
          <X className="size-3.5 shrink-0 text-destructive" aria-label="failed" />
        ) : (
          <Check className="size-3.5 shrink-0 text-success" aria-label="done" />
        )}
        <span className="min-w-0 flex-1 truncate text-sm text-foreground/85" title={call.name}>{toolLabel(call)}</span>
        {call.durationMs != null && (
          <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
            {call.durationMs < 1000 ? `${call.durationMs}ms` : `${(call.durationMs / 1000).toFixed(1)}s`}
          </span>
        )}
        {expandable && (
          <ChevronRight className={cn("size-3.5 shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} />
        )}
      </button>
      {open && (
        <div className="mb-2 ml-6 mt-1 space-y-2">
          {call.diff && <DiffView diff={call.diff} />}
          {!call.diff && call.input != null && (
            <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/50 p-2 font-mono text-xs">
              {inputPreview(call.input)}
            </pre>
          )}
          {call.summary && (
            <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/50 p-2 font-mono text-xs text-muted-foreground">
              {call.summary}
            </pre>
          )}
        </div>
      )}
    </li>
  );
}

const WHERE: Record<NonNullable<ApprovalScope["where"]>["kind"], string> = {
  project: "In the project",
  host: "On",
  connector: "Through the connector",
  server: "On the server itself",
  scratch: "In your Scratch project",
};

/** A text's or a call's card: the number, every word as it is sent or said, the cost. */
function PhoneRows({ phone }: { phone: NonNullable<ApprovalRequest["phone"]> }) {
  return (
    <div role="group" aria-label="What would be sent" className="mt-1.5">
      <dl className="space-y-1.5">
        {cardRows(phone).map((row) => (
          <div key={row.label}>
            <dt className="text-xs text-muted-foreground">{row.label}</dt>
            <dd
              className={cn(
                "break-words text-sm text-foreground",
                row.block && "mt-0.5 max-h-40 overflow-auto whitespace-pre-wrap rounded-md border border-border bg-muted p-2",
              )}
            >
              {row.value}
            </dd>
          </div>
        ))}
      </dl>
      {phone.kind === "phone_call" && (
        <p className="mt-1.5 text-xs text-muted-foreground">The call is not recorded; spoken answers are written down for you.</p>
      )}
    </div>
  );
}

/** What the person allows, whole: wrapped, and scrolled in its box when long. Where the
 *  server cut a part before it reached the page, the box says so at that place. */
function ExactValue({ parts }: { parts: ExactPart[] }) {
  const box = useScrollStop<HTMLPreElement>(parts.map((part) => `${part.more ?? 0}:${part.text}`).join("\n"));
  return (
    <pre
      ref={box}
      role="group"
      aria-label="Exactly what it would run or act on"
      className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-all rounded-md border border-border bg-muted p-2 font-mono text-xs text-foreground focus-ring"
    >
      {parts.map((part, index) => (
        <Fragment key={index}>
          {index > 0 && "\n"}
          {part.text}
          {part.more ? (
            <span className="my-1 block border-y border-border py-0.5 font-sans font-medium">
              Cut here: {count(part.more)} more characters not shown.
            </span>
          ) : null}
        </Fragment>
      ))}
    </pre>
  );
}

const UNDO: Record<NonNullable<ApprovalScope["undo"]>, string> = {
  checkpoint: "You can undo this: Rewind puts the project's files back.",
  files_only: "Rewind puts the project's files back, but not what the command did outside them.",
  none: "MIZAN cannot take this back.",
};

export function ApprovalPrompt({
  approval,
  onDecision,
  onStop,
}: {
  approval: ApprovalRequest;
  onDecision?: (approvalId: string, decision: ApprovalDecision, reason?: string) => Promise<void> | void;
  /** Stops the whole run instead of answering this one action. */
  onStop?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [why, setWhy] = useState("");
  if (approval.composed) {
    return <ComposedAddressPrompt approval={approval} composed={approval.composed} onDecision={onDecision} onStop={onStop} />;
  }
  const input = (approval.input && typeof approval.input === "object" ? approval.input : {}) as Record<string, unknown>;
  const diff = approval.preview?.diff ?? (typeof input.diff === "string" ? input.diff : "");
  if (approval.decision) {
    return (
      <li className="flex items-center gap-2 px-1.5 text-xs text-muted-foreground">
        <ShieldAlert className="size-3.5" aria-hidden />
        <span title={approval.tool}>{approvalHeadline(approval.tool, approval.input)}</span>
        {approval.decision === "deny" ? "· declined" : approval.decision === "always" ? "· allowed for this chat"
          : approval.decision === "expired" ? "· expired" : "· allowed"}
      </li>
    );
  }
  const decide = async (decision: ApprovalDecision, reason?: string) => {
    if (!onDecision) return;
    setBusy(true);
    try {
      await onDecision(approval.approvalId, decision, reason);
    } finally {
      setBusy(false);
    }
  };
  const where = approval.scope?.where;
  const undo = approval.scope?.undo;
  const asked = approvalParts(approval.tool, approval.input, approval.cut, {
    changeShown: !!diff,
    projectNamed: where?.kind === "project",
  });
  // A phone card's rows already show the server's words; anything else it said stays.
  const said = approval.phone ? reasonBesides(approval.reason ?? "", approval.phone) : approval.reason;
  return (
    // The alert is inside the list item: a list may only hold list items (axe "list").
    <li>
      <div role="alert" className="rounded-lg border border-primary/60 bg-card p-3">
        <div className="flex items-start gap-2">
          <ShieldAlert className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden />
          <div className="min-w-0 flex-1">
            <p className="text-xs text-muted-foreground">MIZAN asks before it does this</p>
            <p className="mt-0.5 break-words text-sm font-medium" title={approval.tool}>
              {approval.phone ? cardTitle(approval.phone) : asked.title}
            </p>
            {approval.phone ? <PhoneRows phone={approval.phone} /> : asked.exact && <ExactValue parts={asked.exact} />}
            {asked.unshown ? (
              <p className="mt-1 text-xs font-medium text-foreground">
                Cut before it reached this page: {count(asked.unshown)} more characters of this request not shown.
              </p>
            ) : null}
            {(where || undo) && (
              <p className="mt-1 text-xs text-muted-foreground">
                {where && (
                  <span className="font-medium text-foreground">
                    {where.name ? `${WHERE[where.kind]} ${where.name}` : WHERE[where.kind]}
                  </span>
                )}
                {where && undo && " · "}
                {undo && <span className={cn(undo === "none" && "font-medium text-foreground")}>{UNDO[undo]}</span>}
              </p>
            )}
            {said && <p className="mt-1 text-xs text-muted-foreground">{said}</p>}
            {(approval.preview?.newFile || approval.preview?.truncated) && (
              <p className="mt-1.5 flex flex-wrap gap-1.5 text-xs">
                {approval.preview.newFile && (
                  <span className="rounded-full border border-info/40 bg-info/10 px-2 py-0.5 text-foreground">New file</span>
                )}
                {approval.preview.truncated && (
                  <span className="text-muted-foreground">The change is long; only its start is shown here.</span>
                )}
              </p>
            )}
            {diff && <div className="mt-2"><DiffView diff={diff} maxLines={120} /></div>}
            {asked.changeCut ? (
              <p className="mt-1 text-xs font-medium text-foreground">
                Cut here: {count(asked.changeCut)} more characters of the change not shown.
              </p>
            ) : null}
            <details className="mt-1.5">
              <summary className="inline-flex min-h-6 cursor-pointer items-center text-xs text-muted-foreground hover:text-foreground">
                Exact parameters
              </summary>
              <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words font-mono text-xs">
                {inputPreview(approval.input)}
              </pre>
            </details>
            {approval.quickAllows && !approval.alwaysAsks && (
              <p className="mt-2 text-xs text-muted-foreground">
                You allowed the last {approval.quickAllows} within seconds. If this is routine, use Always in this
                chat or a project rule, and keep these questions for what needs a look.
              </p>
            )}
            {onDecision && (
              <>
                <div className="mt-2.5 flex flex-wrap gap-2">
                  <Button size="sm" disabled={busy} onClick={() => decide("allow")}>Allow</Button>
                  {!approval.alwaysAsks && (
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => decide("always")}>
                      Always in this chat
                    </Button>
                  )}
                  <Button size="sm" variant="destructive" disabled={busy} onClick={() => decide("deny", why.trim())}>Deny</Button>
                  {onStop && (
                    <Button size="sm" variant="ghost" onClick={onStop}>
                      <Square className="size-3 fill-current" aria-hidden /> Stop the run
                    </Button>
                  )}
                </div>
                {approval.alwaysAsks && (
                  <p className="mt-1.5 text-xs text-muted-foreground">
                    MIZAN asks for this every time, in every mode, so there is no Always for it.
                  </p>
                )}
                <details className="mt-1.5">
                  <summary className="inline-flex min-h-6 cursor-pointer items-center text-xs text-muted-foreground hover:text-foreground">
                    Say why, with a Deny
                  </summary>
                  <label className="sr-only" htmlFor={`why-${approval.approvalId}`}>Why not (MIZAN reads this)</label>
                  <input
                    id={`why-${approval.approvalId}`}
                    className="input mt-1 w-full text-sm"
                    maxLength={500}
                    placeholder="Why not? MIZAN reads it and changes course"
                    value={why}
                    onChange={(event) => setWhy(event.target.value)}
                  />
                </details>
              </>
            )}
          </div>
        </div>
      </div>
    </li>
  );
}

const PHASES: Record<string, string> = {
  perception: "Reading",
  comprehension: "Understanding",
  reasoning: "Reasoning",
  memory: "Remembering",
  evaluation: "Weighing",
  generation: "Writing",
  reflection: "Checking",
};

/** Steps shown while folded to the newest ones; "Show all" lists every one. */
const RECENT_STEPS = 5;

const OUTCOME_ICONS: Record<RunOutcome, { icon: typeof Check; label: string; tone: string }> = {
  done: { icon: Check, label: "done", tone: "text-success" },
  stopped: { icon: Square, label: "stopped", tone: "text-muted-foreground" },
  interrupted: { icon: CircleSlash, label: "interrupted", tone: "text-muted-foreground" },
  failed: { icon: X, label: "failed", tone: "text-destructive" },
  review: { icon: Eye, label: "needs review", tone: "text-brand" },
  incomplete: { icon: CircleDashed, label: "incomplete", tone: "text-muted-foreground" },
  ended: { icon: CircleDashed, label: "ended", tone: "text-muted-foreground" },
};

interface Props {
  activity?: AgentActivity;
  trace?: ThinkingTrace;
  /** Present while the reply runs. */
  progress?: RunProgress | null;
  awaitingText?: boolean;
  /** How a finished run ended (absent: not known, so no check mark is claimed). */
  outcome?: RunOutcome;
  onDecision?: (approvalId: string, decision: ApprovalDecision, reason?: string) => Promise<void> | void;
  onElicitation?: (id: string, action: ElicitationAction, content?: Record<string, unknown>) => Promise<void> | void;
  /** Stops the run from an approval card. */
  onStop?: () => void;
  /** The chat this run belongs to: a project the run made opens beside it. */
  chatId?: string;
}

export function RunTimeline({ activity, trace, progress, awaitingText, outcome = "ended", onDecision, onElicitation, onStop, chatId }: Props) {
  const live = Boolean(progress);
  // Open while the run works, folded once it ends; a click decides after that.
  const [chosen, setChosen] = useState<boolean | null>(null);
  const [showAll, setShowAll] = useState(false);
  const open = chosen ?? live;
  const elapsed = useElapsed(progress?.startedAt);
  const tools = activity?.tools ?? [];
  const todos = activity?.todos ?? [];
  const skills = activity?.skills ?? [];
  const notes = activity?.notes ?? [];
  const approvals = activity?.approvals ?? [];
  const elicitations = activity?.elicitations ?? [];
  const steps = trace?.steps ?? [];
  const pending = approvals.filter((item) => !item.decision);
  const asking = elicitations.filter((item) => !item.decision);
  const running = tools.find((tool) => tool.status === "running");
  const stepCount = tools.length + steps.length;
  const hasDetail = stepCount > 0 || skills.length > 0 || notes.length > 0;
  const waiting = live && (pending.length > 0 || asking.length > 0);

  const made = activity?.project;
  if (!live && !hasDetail && !made && todos.length === 0 && approvals.length === 0 && elicitations.length === 0) return null;

  const label = live
    ? pending.length
      ? "Waiting for your approval"
      : asking.length
        ? "Waiting for your answer"
        : progress?.note
        ?? (running ? toolLabel(running) : latestNote(activity) ?? (steps.length && awaitingText
          ? `${PHASES[steps[steps.length - 1].phase] ?? "Thinking"}…`
          : awaitingText ? `${phaseLabel(progress?.phase)}…` : "Writing…"))
    : [
        OUTCOME_LABELS[outcome],
        trace?.duration_ms ? seconds(trace.duration_ms) : "",
        stepCount ? `${stepCount} step${stepCount === 1 ? "" : "s"}` : "",
        todos.length ? `plan ${todos.filter((todo) => todo.status === "completed").length}/${todos.length}` : "",
      ].filter(Boolean).join(" · ");
  const ending = OUTCOME_ICONS[outcome];
  const EndIcon = ending.icon;
  const shown = showAll ? tools : tools.slice(-RECENT_STEPS);

  return (
    <section aria-label={live ? "MIZAN is working" : "How MIZAN worked"} className="mb-2 text-sm">
      <button
        type="button"
        onClick={() => hasDetail && setChosen(!open)}
        aria-expanded={hasDetail ? open : undefined}
        className={cn(
          "inline-flex min-h-7 max-w-full items-center gap-2 rounded-md py-1 pr-2 text-left text-muted-foreground",
          hasDetail && "hover:text-foreground",
          waiting && "font-medium text-foreground",
        )}
      >
        {waiting ? (
          <Hand className="size-4 shrink-0 text-brand" aria-hidden />
        ) : live ? (
          <LoaderCircle className="size-4 shrink-0 animate-spin text-brand motion-reduce:animate-none" aria-hidden />
        ) : (
          <EndIcon className={cn("size-4 shrink-0", ending.tone)} aria-hidden aria-label={ending.label} />
        )}
        <span className="truncate">{label}</span>
        {live && <span className="shrink-0 tabular-nums text-xs">{seconds(elapsed)}</span>}
        {hasDetail && <ChevronRight className={cn("size-3.5 shrink-0 transition-transform", open && "rotate-90")} aria-hidden />}
      </button>
      <span className="sr-only" role="status" aria-live="polite">
        {waiting ? label : live ? "" : OUTCOME_LABELS[outcome]}
      </span>

      {made && (
        <p className="ml-2 mt-1 flex flex-wrap items-center gap-x-2 border-l pl-4 text-sm">
          <FolderPlus className="size-4 shrink-0 text-brand" aria-hidden />
          <span>Created project {made.name}</span>
          <span aria-hidden className="text-muted-foreground">·</span>
          <Link
            to={`/code/${encodeURIComponent(made.id)}${chatId ? `?chat=${encodeURIComponent(chatId)}` : ""}`}
            aria-label={`Open ${made.name}`}
            className="inline-flex min-h-6 items-center rounded font-medium text-brand underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Open
          </Link>
        </p>
      )}

      {todos.length > 0 && (
        <div className="ml-2 mt-1 border-l pl-4">
          <p className="mb-1 flex items-center gap-1 text-xs font-medium text-muted-foreground">
            <ListTodo className="size-3.5" aria-hidden /> Plan
          </p>
          <ul className="space-y-0.5">
            {todos.map((todo, index) => (
              <li
                key={index}
                className={cn(
                  "flex items-start gap-2",
                  todo.status === "completed" && "text-muted-foreground line-through",
                  todo.status === "in_progress" && "font-medium text-foreground",
                )}
              >
                <span className="mt-0.5 text-xs" aria-hidden>{todo.status === "completed" ? "☑" : todo.status === "in_progress" ? "◐" : "☐"}</span>
                <span>
                  <span className="sr-only">{todo.status === "completed" ? "Done: " : todo.status === "in_progress" ? "Now: " : "To do: "}</span>
                  {todo.content}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {open && hasDetail && (
        <div className="ml-2 mt-1 space-y-3 border-l pl-4">
          {skills.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {skills.map((name) => (
                <span key={name} className="inline-flex items-center gap-1 rounded-full bg-primary/12 px-2 py-0.5 text-xs text-foreground">
                  <Sparkles className="size-3 text-brand" aria-hidden /> {name}
                </span>
              ))}
            </div>
          )}
          {steps.length > 0 && (
            <ol className="space-y-1.5">
              {steps.map((step) => (
                <li key={step.id} className="text-sm">
                  <span className="mr-1.5 text-xs font-medium text-muted-foreground">
                    {PHASES[step.phase] ?? step.phase}
                  </span>
                  <span className="text-foreground/85">{step.content}</span>
                </li>
              ))}
            </ol>
          )}
          {/* While live the status line shows the newest note; the fold keeps the last few. */}
          {!live && notes.length > 0 && (
            <ul className="space-y-0.5" aria-label="Notes MIZAN wrote as it worked">
              {notes.slice(-3).map((note, index) => (
                <li key={index} className="text-sm text-muted-foreground">{note}</li>
              ))}
            </ul>
          )}
          {tools.length > 0 && (
            <>
              <ul className="space-y-0.5">{shown.map((call) => <ToolStep key={call.callId} call={call} live={live} />)}</ul>
              {tools.length > RECENT_STEPS && (
                <Button variant="ghost" size="xs" className="text-muted-foreground" onClick={() => setShowAll((value) => !value)}>
                  {showAll ? `Show the last ${RECENT_STEPS}` : `Show all ${tools.length} steps`}
                </Button>
              )}
            </>
          )}
        </div>
      )}

      {approvals.length > 0 && (live || approvals.some((item) => item.decision)) && (
        <ul className="mt-2 space-y-2">
          {approvals.map((approval) => (
            <ApprovalPrompt
              key={approval.approvalId}
              approval={approval}
              onDecision={live ? onDecision : undefined}
              onStop={live ? onStop : undefined}
            />
          ))}
        </ul>
      )}

      {elicitations.length > 0 && (live || elicitations.some((item) => item.decision)) && (
        <ul className="mt-2 space-y-2">
          {elicitations.map((request) => (
            <ElicitationPrompt key={request.id} request={request} onAnswer={live ? onElicitation : undefined} />
          ))}
        </ul>
      )}
    </section>
  );
}
