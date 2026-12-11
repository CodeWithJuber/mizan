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

/** Why a cell is empty: a helper's value no page backs (no_source, not_verified), a
 * flagged page, scripture a helper gave (never kept), or, in a table about the deen,
 * a ruling, a column left for the person's own sources, or a reference MIZAN's own
 * Quran and hadith source could not give. On a shown cell, "reading": a yes or no that
 * is the helper's reading of its sentence, never checked by MIZAN. */
export type CellNote =
  | "no_source" | "flagged" | "not_verified" | "scripture" | "sources_not_loaded"
  | "ruling" | "deen" | "no_reference" | "too_long" | "not_in_source" | "reading";

/** Isnad's grades (tadbir/isnad.py). */
export type Grade = "sahih" | "hasan" | "daif" | "mawdu";

export interface HadithGrade {
  name: string;
  grade: string;
}

export interface Cell {
  value: unknown;
  found: boolean;
  source?: string;
  quote?: string;
  note?: CellNote;
  grade?: Grade;
  /** An ayah's or hadith's reference, when the cell was quoted from MIZAN's own source. */
  reference?: string;
  from_source?: "quran" | "hadith";
  grades?: HadithGrade[];
}

export interface Deen {
  kind: "deen" | "ruling";
  columns: Record<string, "text" | "ruling" | "deen">;
  message: string;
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
  /** Set when the table is about the deen: never looked up on the web. */
  deen?: Deen | null;
  /** Whether MIZAN's Quran and hadith sources are read now: without them no helper text is kept. */
  sources?: { ready: boolean; message: string };
  /** The columns that read as scripture, filled only from MIZAN's own sources (never a helper's). */
  scripture_columns?: { columns: { key: string; name: string; kind: string }[]; message: string };
  grades?: Partial<Record<Grade, number>>;
  /** Where the helpers' values stand (`store.CHECKS`). */
  checks?: Partial<Record<"words" | "reading" | "unverified" | "sources", number>>;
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

/** An empty cell's word: the same words as the CSV export (`_WIDE_CSV_NOTES`). */
const EMPTY_WORDS: Partial<Record<CellNote, string>> = {
  not_verified: "not verified",
  scripture: "not verified",
  sources_not_loaded: "not kept: MIZAN's Quran and hadith sources were not loaded",
  ruling: "ask a qualified scholar",
  deen: "not looked up on the web",
};

/** A cell as the table shows it: "not found" unless it came with a link and a sentence
 * (or from MIZAN's own Quran and hadith source); "not verified" when a helper gave a
 * value its page does not say. */
export function cellText(cell: Cell | undefined, type: ColumnType): string {
  if (!cell || !cell.found || cell.value === null || cell.value === undefined) {
    return (cell?.note && EMPTY_WORDS[cell.note]) || "not found";
  }
  if (type === "yes-no" || typeof cell.value === "boolean") return cell.value ? "Yes" : "No";
  if (type === "number" && typeof cell.value === "number") return cell.value.toLocaleString("en-US");
  return String(cell.value);
}

const WHY: Record<CellNote, string> = {
  flagged: "Left out: the page held words aimed at the AI",
  no_source: "Left out: no page the helper opened backs it",
  not_verified: "Not verified: the value is not on the page the helper opened, in a sentence about this item",
  scripture: "Not verified: Quran and hadith text comes only from MIZAN's own Quran and hadith sources, never a helper",
  sources_not_loaded: "Not kept: MIZAN's Quran and hadith sources are not loaded, so text from the web is not kept",
  ruling: "A ruling: ask a qualified scholar",
  deen: "About the deen: MIZAN does not look it up on the web; use your own sources",
  no_reference: "The item names no ayah or hadith reference to quote",
  too_long: "Too long to quote here, and a part is never shown as the whole",
  not_in_source: "That reference is not in MIZAN's source",
  reading: "The helper's reading of its page: MIZAN did not check it",
};

/** Why a cell is empty, in plain words (shown on hover and to screen readers). */
export function missingWhy(cell: Cell | undefined): string {
  return (cell?.note && WHY[cell.note]) || "The helper found no page that says it";
}

/** Where a shown cell's value stands: in the page's own words (MIZAN found it in a
 * sentence about the item), or the helper's reading of that sentence (a yes or no, not
 * checked); "" for MIZAN's own Quran and hadith source or an empty cell. */
export function cellCheck(cell: Cell | undefined): string {
  if (!cell?.found || cell.from_source) return "";
  if (cell.note === "reading") return "The helper's reading of this sentence, not checked";
  return cell.grade === "hasan" ? "In the page's own words" : "";
}

/** Where the run's values stand, in the server's own words (`run._checked`). */
export function checkWords(run: Pick<Run, "checks">): string {
  const words = run.checks?.words ?? 0;
  const reading = run.checks?.reading ?? 0;
  const unverified = run.checks?.unverified ?? 0;
  const sources = run.checks?.sources ?? 0;
  const said: string[] = [];
  if (words + reading + unverified) {
    const parts = [`${words} in their page's own words`];
    if (reading) parts.push(`${reading} the helper's reading of its page, not checked`);
    if (unverified) parts.push(`${unverified} not verified`);
    said.push(`Of ${words + reading + unverified} values: ${parts.join("; ")}.`);
  }
  if (sources) said.push(`${sources} quoted from MIZAN's own Quran and hadith sources.`);
  return said.join(" ");
}

/** A link to show: only a web page (http or https), never another scheme. */
export function link(url: string | undefined): string | undefined {
  if (!url) return undefined;
  try {
    const parsed = new URL(url.trim());
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? url.trim() : undefined;
  } catch {
    return undefined;
  }
}

/** Text in Arabic script, set right to left in the Arabic face. */
export function arabic(value: unknown): boolean {
  return typeof value === "string" && /[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]/.test(value);
}

/** A hadith's grades as its source gives them, each with who graded it. */
export function gradeWords(grades: HadithGrade[] | undefined): string {
  return (grades ?? [])
    .filter((item) => item.grade.trim())
    .map((item) => (item.name.trim() ? `${item.grade.trim()} (${item.name.trim()})` : item.grade.trim()))
    .join("; ");
}

/** What is said before Start when MIZAN's Quran and hadith sources are not read ("" when they are). */
export function sourcesWords(run: Pick<Run, "sources">): string {
  return run.sources && !run.sources.ready ? run.sources.message : "";
}

/** What is said before Start about the columns read as scripture ("" when there are none). */
export function scriptureColumnWords(run: Pick<Run, "scripture_columns">): string {
  return run.scripture_columns?.columns.length ? run.scripture_columns.message : "";
}

/** The message said before Start of a table about the deen ("" for any other). */
export function deenWords(run: Pick<Run, "deen">): string {
  return run.deen?.message ?? "";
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

/**
 * The estimate and the cap, said apart: the estimate is a guess ("About"), the cap is a
 * promise ("never more than"), whoever you are: an administrator has no spending limit
 * of their own, but the run's cap holds for them too.
 */
export function estimateWords(estimate: Estimate): string {
  const each = `${estimate.items} item${estimate.items === 1 ? "" : "s"} × ${money(estimate.per_item_usd)}`;
  const short = estimate.covered < estimate.items ? `, and that pays for about ${estimate.covered} of the ${estimate.items} items` : "";
  const left = estimate.remaining_usd === null ? "No spending limit of yours applies; this cap does." : `${money(estimate.remaining_usd)} left of your limit.`;
  return `About ${money(estimate.estimate_usd)} (${each}), a guess from what earlier rows cost. This run never costs more than ${money(estimate.cap_usd)}: it stops there, even if the guess was low${short}. ${left}`;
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

/** A failed request's detail object (its code, message and figures), else null. */
export function errorDetail(body: unknown): Record<string, unknown> | null {
  const detail = (body as { detail?: unknown } | null)?.detail;
  return detail && typeof detail === "object" && !Array.isArray(detail) ? (detail as Record<string, unknown>) : null;
}

/** The extra money a retry beyond the run's cap needs (409 `wide_retry_over_cap`), else
 * null: the person says yes to exactly this figure, and the server adds no more. */
export function retryExtra(detail: Record<string, unknown> | null): number | null {
  if (detail?.code !== "wide_retry_over_cap") return null;
  const extra = detail.extra_usd;
  return typeof extra === "number" && Number.isFinite(extra) && extra > 0 ? extra : null;
}
