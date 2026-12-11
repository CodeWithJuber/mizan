/**
 * Wide research (docs/wide-research.md): one helper per item fills one row of a table.
 * The table's state on the page: a reducer that merges what the server sends (a page
 * of rows each poll, a run from Start, Stop or Retry) so a late answer never undoes a
 * newer one, and the words the page shows for each state.
 */

export type RunState = "proposed" | "queued" | "running" | "done" | "stopped" | "capped" | "failed";
export type RowStatus = "waiting" | "working" | "done" | "failed" | "skipped";
export type ColumnType = "text" | "number" | "date" | "url" | "yes-no";

export const COLUMN_TYPES: ColumnType[] = ["text", "number", "date", "url", "yes-no"];
export const ROW_STATUSES: RowStatus[] = ["waiting", "working", "done", "failed", "skipped"];
/** The server's page size for a run's rows (MIZAN_WIDE_MAX_ITEMS is at most 100). */
export const PAGE = 200;

export interface Column {
  key?: string;
  name: string;
  type: ColumnType;
  description: string;
}

export interface Cell {
  value: unknown;
  found: boolean;
  source?: string;
  quote?: string;
  note?: "no_source" | "flagged";
}

/** Where an item came from: the person's own words, their file, or outside text (a search). */
export type Origin = "person" | "file" | "found";

export interface Row {
  idx: number;
  name: string;
  context: string;
  origin: Origin;
  status: RowStatus;
  cells: Record<string, Cell> | null;
  error: string | null;
  cost_usd: number;
  attempts: number;
  updated: number;
}

export interface Estimate {
  items: number;
  per_item_usd: number;
  estimate_usd: number;
  cap_usd: number;
  remaining_usd: number | null;
  /** How many items the cap pays for at the learned cost of one row. */
  covered: number;
  refused: boolean;
  reason?: string;
}

export interface Run {
  id: string;
  chat_id: string | null;
  request: string;
  columns: Column[];
  state: RunState;
  model: string;
  cost_usd: number;
  cap_usd: number;
  estimate: Estimate | null;
  generation: number;
  stopped_by: string | null;
  error: string | null;
  notified: boolean;
  created: number;
  updated: number;
  counts: Record<RowStatus, number>;
  total: number;
}

export interface Table {
  run: Run | null;
  rows: Row[];
}

export type TableAction =
  | { type: "page"; run: Run; rows: Row[] }
  | { type: "run"; run: Run }
  | { type: "reset" };

export const EMPTY: Table = { run: null, rows: [] };

/** Merge what the server sent. Rows are keyed by their place in the list; a row (or a
 * run) older than the one held is ignored, so a slow poll cannot undo a newer answer.
 * Another run, or the same run edited before Start (its rows replaced), starts afresh. */
export function tableReducer(state: Table, action: TableAction): Table {
  if (action.type === "reset") return EMPTY;
  const held = state.run;
  const other = !held || held.id !== action.run.id;
  if (action.type === "run") {
    if (other) return { run: action.run, rows: [] };
    return action.run.updated >= held.updated ? { ...state, run: action.run } : state;
  }
  const run = other || action.run.updated >= held.updated ? action.run : held;
  if (other || action.run.state === "proposed") {
    return { run, rows: [...action.rows].sort((a, b) => a.idx - b.idx) };
  }
  const byIdx = new Map(state.rows.map((row) => [row.idx, row]));
  for (const row of action.rows) {
    const kept = byIdx.get(row.idx);
    if (!kept || row.updated >= kept.updated) byIdx.set(row.idx, row);
  }
  return { run, rows: [...byIdx.values()].sort((a, b) => a.idx - b.idx) };
}

/** Ask again only while helpers may still be working. */
export function active(run: Pick<Run, "state"> | null | undefined): boolean {
  return run?.state === "queued" || run?.state === "running";
}

export function canStop(run: Pick<Run, "state"> | null | undefined): boolean {
  return active(run);
}

/** Failed and skipped rows can be tried again once the run has started. */
export function retryable(run: Pick<Run, "state" | "counts"> | null | undefined): number {
  if (!run || run.state === "proposed") return 0;
  return (run.counts.failed ?? 0) + (run.counts.skipped ?? 0);
}

/** Rows that have an answer, found or not. */
export function finished(run: Pick<Run, "counts">): number {
  return (run.counts.done ?? 0) + (run.counts.failed ?? 0) + (run.counts.skipped ?? 0);
}

const ROW_WORDS: Record<RowStatus, string> = {
  waiting: "Waiting",
  working: "Working",
  done: "Done",
  failed: "Failed",
  skipped: "Skipped",
};

export function rowWords(status: RowStatus): string {
  return ROW_WORDS[status] ?? status;
}

export function rowTone(status: RowStatus): string {
  if (status === "done") return "bg-success/12 text-foreground";
  if (status === "failed") return "border border-destructive/40 text-destructive";
  if (status === "working") return "bg-info/12 text-foreground";
  return "bg-muted text-muted-foreground";
}

export function runWords(run: Pick<Run, "state" | "stopped_by">): string {
  switch (run.state) {
    case "proposed":
      return "Waiting for you to start it";
    case "queued":
      return "Queued";
    case "running":
      return "Working";
    case "done":
      return "Finished";
    case "stopped":
      return "Stopped by you";
    case "capped":
      return run.stopped_by === "budget" ? "Stopped: your spending limit was reached" : "Stopped at the run's cost cap";
    case "failed":
      return "Could not run";
    default:
      return run.state;
  }
}

/** A cell as the table shows it: "not found" unless it came with a link and a sentence. */
export function cellText(cell: Cell | undefined, type: ColumnType): string {
  if (!cell || !cell.found || cell.value === null || cell.value === undefined) return "not found";
  if (type === "yes-no" || typeof cell.value === "boolean") return cell.value ? "Yes" : "No";
  if (type === "number" && typeof cell.value === "number") return cell.value.toLocaleString("en-US");
  return String(cell.value);
}

/** Why a cell is empty, in plain words (shown on hover and to screen readers). */
export function missingWhy(cell: Cell | undefined): string {
  if (cell?.note === "flagged") return "Left out: the page held words aimed at the AI";
  if (cell?.note === "no_source") return "Left out: no page the helper opened backs it";
  return "The helper found no page that says it";
}

/** A link's host, to show a source briefly; the link itself if it is not one. */
export function host(url: string | undefined): string {
  if (!url) return "";
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

export function money(usd: number | null | undefined): string {
  if (usd === null || usd === undefined || !Number.isFinite(usd)) return "no limit";
  return `$${usd.toFixed(2)}`;
}

/** The estimate in one sentence a person reads before Start. */
export function estimateWords(estimate: Estimate): string {
  const each = `${estimate.items} item${estimate.items === 1 ? "" : "s"} × ${money(estimate.per_item_usd)}`;
  const left = estimate.remaining_usd === null ? "no spending limit applies" : `${money(estimate.remaining_usd)} left`;
  const short = estimate.covered < estimate.items ? `, enough for about ${estimate.covered} of them` : "";
  return `About ${money(estimate.estimate_usd)} (${each}); this run stops at ${money(estimate.cap_usd)}${short}; ${left}.`;
}

/** The items a search found rather than the person named, in one plain sentence ("" when none). */
export function foundWords(rows: Pick<Row, "origin">[]): string {
  const found = rows.filter((row) => row.origin === "found").length;
  if (found === 0) return "";
  return found === 1
    ? "1 item was found by a search, not named by you: check it before you start."
    : `${found} items were found by a search, not named by you: check them before you start.`;
}

/** One item per line, as the person typed them; empty lines and repeats dropped. */
export function itemsFrom(text: string): string[] {
  const seen = new Set<string>();
  const items: string[] = [];
  for (const line of text.split(/\r?\n/)) {
    const name = line.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, "").trim();
    const key = name.toLowerCase();
    if (!name || seen.has(key)) continue;
    seen.add(key);
    items.push(name);
  }
  return items;
}

/** The columns the server takes back (it gives the keys). */
export function columnsOut(columns: Column[]): Omit<Column, "key">[] {
  return columns.map(({ name, type, description }) => ({ name: name.trim(), type, description: description.trim() }));
}

/** The message of a failed request: the server's own words, else the status. */
export function errorText(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && typeof (detail as { message?: unknown }).message === "string") {
    return (detail as { message: string }).message;
  }
  return `Request failed (${status})`;
}

export function errorCode(body: unknown): string | null {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === "object" && typeof (detail as { code?: unknown }).code === "string") {
    return (detail as { code: string }).code;
  }
  return null;
}
