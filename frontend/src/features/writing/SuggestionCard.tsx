/**
 * An AI suggestion shown in place before it touches the document: the word diff
 * (what goes, what comes), Accept and Reject, and what MIZAN checked on it in a
 * folded muted row. The server never applies it; only Accept does, here.
 */
import { Check, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { DiffPart } from "../connectors/diff";
import type { WritingAction, WritingSuggestion } from "./api";
import { Findings } from "./Findings";
import { ACTIONS, type Proposal } from "./suggest";

function DiffText({ parts }: { parts: DiffPart[] }) {
  return (
    <p dir="auto" className="max-h-72 overflow-y-auto whitespace-pre-wrap break-words rounded-md border border-border bg-background p-3 text-sm leading-relaxed">
      {parts.map((part, index) =>
        part.kind === "same" ? (
          <span key={index} className="text-muted-foreground">{part.text}</span>
        ) : part.kind === "del" ? (
          <del key={index} className="rounded-sm bg-destructive/12 text-foreground decoration-destructive/70">
            <span className="sr-only">removed: </span>{part.text}
          </del>
        ) : (
          <ins key={index} className="rounded-sm bg-success/15 text-foreground no-underline">
            <span className="sr-only">added: </span>{part.text}
          </ins>
        ))}
    </p>
  );
}

export interface Pending {
  action: WritingAction;
  from: number;
  to: number;
  selection: string;
  result?: WritingSuggestion;
  proposal?: Proposal;
  error?: string;
}

const labelOf = (action: WritingAction) => ACTIONS.find((item) => item.action === action)?.label ?? action;

export function SuggestionCard({ pending, onAccept, onReject }: {
  pending: Pending;
  onAccept: () => void;
  onReject: () => void;
}) {
  const { result, proposal, error } = pending;
  const where = proposal?.mode === "after" ? "after the passage" : "in place of the passage";
  return (
    <section aria-label="Suggestion" aria-busy={!result && !error} className="space-y-2 rounded-xl border border-border bg-card p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-medium">{labelOf(pending.action)}</h2>
        {!result && !error && <p className="text-xs text-muted-foreground" aria-live="polite">MIZAN is working on it…</p>}
      </div>
      {error && (
        <p role="alert" className="rounded-md border border-destructive/30 bg-destructive/8 px-3 py-2 text-sm text-foreground">{error}</p>
      )}
      {result && proposal && (
        <>
          {proposal.mode === "none" ? (
            <p className="text-sm text-muted-foreground">
              {pending.action === "cite" ? "No source settled a claim of this passage well enough to link it." : "Nothing to change in this passage."}
            </p>
          ) : (
            <>
              <p className="text-xs text-muted-foreground">Goes {where} when you accept it.</p>
              <DiffText parts={proposal.parts} />
            </>
          )}
          <Findings findings={result.findings} sources={result.sources} />
        </>
      )}
      <div className="flex flex-wrap gap-2">
        {result && proposal && proposal.mode !== "none" && (
          <Button size="sm" onClick={onAccept}><Check aria-hidden /> Accept</Button>
        )}
        <Button size="sm" variant="outline" onClick={onReject}>
          <X aria-hidden /> {result && proposal?.mode !== "none" ? "Reject" : "Close"}
        </Button>
      </div>
    </section>
  );
}
