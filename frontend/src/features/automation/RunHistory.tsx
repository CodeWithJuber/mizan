/**
 * A schedule's or a watcher's last runs: when, how each ended (in words), and a link
 * to the chat that holds what it did (docs/automation.md, docs/muraqabah.md).
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { RunRow, RunTone } from "./runs";

const LINK =
  "inline-flex min-h-6 items-center rounded-sm text-xs font-medium text-brand underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50";

// Words on a light tint, and red only as text and outline (DESIGN.md: red text on a red
// tint fails contrast).
const TONE: Record<RunTone, string> = {
  success: "border-success/40 bg-success/10 text-foreground",
  warning: "border-warning/50 bg-warning/12 text-foreground",
  destructive: "border-destructive/60 bg-card text-destructive",
  muted: "border-border bg-muted text-muted-foreground",
};

function when(at: string): string {
  const date = new Date(at);
  if (Number.isNaN(date.getTime())) return at;
  return date.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function RunHistory({ load, label }: { load: () => Promise<RunRow[]>; label: string }) {
  const [rows, setRows] = useState<RunRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    load().then(
      (found) => live && setRows(found),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, [load, attempt]);

  const retry = () => {
    setFailed(false);
    setRows(null);
    setAttempt((n) => n + 1);
  };

  return (
    <section aria-label={label} className="mt-2 rounded-lg border border-border bg-muted/40 p-3" aria-live="polite">
      {failed ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>These runs could not be loaded. Check your connection, then try again.</span>
          <Button size="sm" variant="outline" onClick={retry}>
            Try again
          </Button>
        </div>
      ) : rows === null ? (
        <p className="text-xs text-muted-foreground">Loading runs…</p>
      ) : rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          No runs yet. Each run will show here when it ends, with a link to what it did.
        </p>
      ) : (
        <ol className="space-y-2">
          {rows.map((row) => (
            <li key={`${row.at}-${row.label}`} className="space-y-0.5 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <time dateTime={row.at} className="text-foreground">{when(row.at)}</time>
                <span className={cn("inline-flex h-5 shrink-0 items-center rounded-full border px-2 font-medium whitespace-nowrap", TONE[row.tone])}>
                  {row.label}
                </span>
                {row.agent && <span className="text-muted-foreground">by {row.agent}</span>}
                {row.chatId && (
                  <Link className={LINK} to={`/chat/${encodeURIComponent(row.chatId)}`}>
                    Open chat
                  </Link>
                )}
                {row.runRecord && (
                  <Link className={LINK} to={`/settings/oversight?run=${encodeURIComponent(row.runRecord)}`}>
                    Run record
                  </Link>
                )}
              </div>
              {row.detail && <p className="text-muted-foreground wrap-break-word">{row.detail}</p>}
              {row.note && <p className="text-muted-foreground wrap-break-word">{row.note}</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
