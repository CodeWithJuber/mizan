/**
 * The requests an answer offers as next steps (a fenced ```ask block, one per
 * line: `_LANGUAGE_ONLY_NOTE` in backend/agents/base.py), shown as buttons that
 * send the request, so the person never copies a command out of the text.
 */
import { ArrowUpRight } from "lucide-react";
import { useChatActions, useChatState } from "./ChatProvider";

const MAX_ASKS = 4;
const MAX_ASK_CHARS = 200;

/** The ask lines of a block: bullets, quotes and backticks stripped, duplicates and
 * overlong lines dropped. A block still streaming keeps only its finished lines. */
export function parseAsks(text: string, incomplete = false): string[] {
  const lines = text.split("\n");
  if (incomplete) lines.pop();
  const seen = new Set<string>();
  const asks: string[] = [];
  for (const line of lines) {
    const ask = line.trim().replace(/^[-*•]\s+|^\d+[.)]\s+/, "").replace(/^["'`“”]+|["'`“”]+$/g, "").trim();
    const key = ask.toLowerCase();
    if (!ask || ask.length > MAX_ASK_CHARS || seen.has(key)) continue;
    seen.add(key);
    asks.push(ask);
    if (asks.length === MAX_ASKS) break;
  }
  return asks;
}

const ASK_BLOCK = /```ask[^\n]*\n([\s\S]*?)(?:```|$)/;
const CHOICE = /^\s*\(?\s*([1-9])\s*[.)]?\s*$/;

/** A reply that is only a number ("1", "2)") chooses that line of the previous
 * answer's ask block; null when it is not such a reply or there is no such line. */
export function askFromReply(reply: string, previousAnswer: string | undefined): string | null {
  const choice = CHOICE.exec(reply)?.[1];
  const block = previousAnswer ? ASK_BLOCK.exec(previousAnswer)?.[1] : undefined;
  if (!choice || block === undefined) return null;
  return parseAsks(block)[Number(choice) - 1] ?? null;
}

export function AskCards({ asks }: { asks: string[] }) {
  const { sendMessage } = useChatActions();
  const { streaming } = useChatState();
  if (asks.length === 0) return null;
  return (
    <fieldset className="my-3 flex min-w-0 flex-col gap-2 border-0 p-0 sm:flex-row sm:flex-wrap" aria-label="Ask MIZAN next">
      {asks.map((ask) => (
        <button
          key={ask}
          type="button"
          disabled={streaming}
          onClick={() => void sendMessage(ask, { ask: true })}
          title={streaming ? "Wait for this answer to finish" : `Send: ${ask}`}
          className="group flex min-h-11 items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-left text-sm text-foreground transition-colors hover:border-primary/60 hover:bg-accent focus-ring disabled:cursor-not-allowed disabled:opacity-50 sm:max-w-full"
        >
          <span dir="auto" className="min-w-0 flex-1">{ask}</span>
          <ArrowUpRight aria-hidden="true" className="size-4 shrink-0 text-muted-foreground group-hover:text-brand" />
        </button>
      ))}
    </fieldset>
  );
}
