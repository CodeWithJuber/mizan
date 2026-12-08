/**
 * Compare (docs/compare.md): the shapes the server returns for a blind round and the
 * leaderboard, and the pure helpers the page uses to say what a vote did and to show a
 * model's score with its interval.
 */

export const LABELS = ["A", "B", "C", "D"] as const;
export const TIE = "tie";

export interface BlindResult {
  label: string;
  response: string;
}

export interface JudgeData {
  scores: Record<string, Record<string, number>>;
  consensus: string[];
  contested: string[];
  winner: string | null;
  reason: string;
}

export interface Reveal {
  mapping: Record<string, string>;
  user_choice: string | null;
  vote_recorded: boolean;
  reason: string | null;
  judge?: JudgeData | null;
  merged_answer?: string | null;
}

export interface Counts {
  model: string;
  rounds: number;
  wins: number;
  losses: number;
  ties: number;
}

export interface Standing extends Counts {
  /** log π, the strengths' logs summing to zero. */
  score: number;
  low: number;
  high: number;
}

export type Scope = "me" | "all";

export interface Board {
  models: Standing[];
  tie_param: number;
  rounds: number;
  unrated: Counts[];
  pseudo_count: boolean;
  scope: Scope;
}

const number = (value: unknown): number =>
  typeof value === "number" && Number.isFinite(value) ? value : 0;

function counts(row: Record<string, unknown>): Counts {
  return {
    model: String(row.model ?? ""),
    rounds: number(row.rounds),
    wins: number(row.wins),
    losses: number(row.losses),
    ties: number(row.ties),
  };
}

const rows = (value: unknown): Record<string, unknown>[] =>
  Array.isArray(value)
    ? value.filter((row): row is Record<string, unknown> => Boolean(row) && typeof row === "object")
    : [];

/** The server's leaderboard, read without trusting its shape. */
export function parseBoard(data: unknown): Board {
  const body = data && typeof data === "object" ? (data as Record<string, unknown>) : {};
  return {
    models: rows(body.models).map((row) => ({
      ...counts(row),
      score: number(row.score),
      low: number(row.low),
      high: number(row.high),
    })),
    tie_param: number(body.tie_param),
    rounds: number(body.rounds),
    unrated: rows(body.unrated).map(counts),
    pseudo_count: body.pseudo_count === true,
    scope: body.scope === "all" ? "all" : "me",
  };
}

/** Why a vote did not count, as the server names it. */
const REASONS: Record<string, string> = {
  no_choice: "you revealed the models without voting",
  model_unavailable: "a model did not answer, so the round compares nothing",
  store_unavailable: "the vote could not be saved on the server; the models are shown",
  no_owner: "no signed-in person to keep it for",
};

export function reasonText(reason: string | null | undefined): string {
  return (reason && REASONS[reason]) || "the server did not keep it";
}

/** What the reveal did with the vote: "Your vote: B (model-b)" or "Not counted: …". */
export function voteOutcome(reveal: Reveal): { counted: boolean; text: string } {
  const choice = reveal.user_choice;
  if (!reveal.vote_recorded || !choice) {
    return { counted: false, text: `Not counted: ${reasonText(reveal.reason)}` };
  }
  if (choice === TIE) return { counted: true, text: "Your vote: tie" };
  const model = reveal.mapping[choice];
  return { counted: true, text: model ? `Your vote: ${choice} (${model})` : `Your vote: ${choice}` };
}

/** The message of a typed error detail ({code, message}), when there is one. */
export function detailMessage(detail: unknown): string | null {
  if (!detail || typeof detail !== "object") return null;
  const message = (detail as { message?: unknown }).message;
  return typeof message === "string" && message ? message : null;
}

export function detailCode(detail: unknown): string | null {
  if (!detail || typeof detail !== "object") return null;
  const code = (detail as { code?: unknown }).code;
  return typeof code === "string" ? code : null;
}

/** A log score with its sign, minus written as "−": "+0.55", "−1.20", "0.00". */
export function signed(value: number): string {
  const text = Math.abs(value).toFixed(2);
  if (text === "0.00") return text;
  return value > 0 ? `+${text}` : `−${text}`;
}

export function intervalText(row: Pick<Standing, "low" | "high">): string {
  return `${signed(row.low)} to ${signed(row.high)}`;
}

export function recordText(row: Counts): string {
  return `${row.wins} / ${row.losses} / ${row.ties}`;
}

export interface ChartRow {
  model: string;
  score: number;
  /** [low, high]: recharts draws an array value as a floating bar. */
  range: [number, number];
}

export function chartRows(board: Board): ChartRow[] {
  return board.models.map((row) => ({
    model: row.model,
    score: row.score,
    range: [Math.min(row.low, row.high), Math.max(row.low, row.high)],
  }));
}

/** The x range that holds every interval and score, with a little room either side. */
export function chartDomain(chart: ChartRow[]): [number, number] {
  if (!chart.length) return [-1, 1];
  const values = chart.flatMap((row) => [row.score, ...row.range]);
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pad = Math.max(0.1, (hi - lo) * 0.05);
  const round = (value: number) => Math.round(value * 100) / 100;
  return [round(lo - pad), round(hi + pad)];
}

/** Where a score falls on its interval's bar, 0 at low and 1 at high (outside [0, 1] when
 * a percentile interval does not hold the fitted score). */
export function scoreAt(score: number, range: [number, number]): number {
  const [low, high] = range;
  return high > low ? (score - low) / (high - low) : 0.5;
}
