/**
 * Run history for a schedule or a watcher (docs/automation.md, docs/muraqabah.md):
 * the server's rows put into one shape the page shows.
 */

export type RunTone = "success" | "warning" | "destructive" | "muted";

export interface RunRow {
  at: string;
  /** The outcome in words, never colour alone. */
  label: string;
  tone: RunTone;
  detail: string | null;
  note: string | null;
  agent: string | null;
  /** The chat the run's answer or notice is in. */
  chatId: string | null;
  runRecord: string | null;
}

const OUTCOMES: Record<string, { label: string; tone: RunTone }> = {
  done: { label: "Done", tone: "success" },
  notice: { label: "Sent a notice", tone: "success" },
  quiet: { label: "Nothing to say", tone: "muted" },
  held: { label: "Waiting for you", tone: "warning" },
  failed: { label: "Failed", tone: "destructive" },
  // Not run, the detail says why: its run before was still going, it was switched off
  // while it waited, or the server stopped first (docs/automation.md, Runs at once).
  skipped: { label: "Skipped", tone: "muted" },
};

const NOTICE_STATUS: Record<string, string> = {
  pending: "waiting to be sent",
  held: "held for salah",
  digest: "in tonight's digest",
  delivered: "delivered",
  opened: "marked useful",
  dismissed: "marked not now",
};

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

function outcome(value: unknown) {
  const key = typeof value === "string" ? value : "";
  return OUTCOMES[key] ?? { label: key || "Unknown", tone: "muted" as const };
}

/** A scheduled job's runs (`GET /api/automation/jobs/{id}/runs`). */
export function jobRuns(data: unknown): RunRow[] {
  const runs = (data as { runs?: unknown })?.runs;
  if (!Array.isArray(runs)) return [];
  return runs.flatMap((run) => {
    if (!run || typeof run !== "object") return [];
    const row = run as Record<string, unknown>;
    const at = text(row.at);
    if (!at) return [];
    // Its chat was erased (Mahw): no link, and the history says so.
    const erased = row.chat_erased === true;
    const detail = [text(row.detail), erased ? "Its chat was erased." : null].filter(Boolean).join(" ");
    return [{
      at,
      ...outcome(row.outcome),
      detail: detail || null,
      note: text(row.note),
      agent: text(row.agent),
      chatId: erased ? null : text(row.chat_id),
      runRecord: text(row.run_record),
    }];
  });
}

/** A watcher's firings (`GET /api/muraqabah/watchers/{id}/runs`); their notices are in
 * the person's Muraqabah chat. */
export function watcherRuns(data: unknown): RunRow[] {
  const body = (data ?? {}) as { runs?: unknown; session_id?: unknown };
  if (!Array.isArray(body.runs)) return [];
  const chat = text(body.session_id);
  return body.runs.flatMap((run) => {
    if (!run || typeof run !== "object") return [];
    const row = run as Record<string, unknown>;
    const at = text(row.at);
    if (!at) return [];
    const status = text(row.notice_status);
    return [{
      at,
      ...outcome(row.outcome),
      detail: status ? `Its notice: ${NOTICE_STATUS[status] ?? status}` : null,
      note: text(row.note),
      agent: null,
      chatId: text(row.notice_id) ? chat : null,
      runRecord: null,
    }];
  });
}
