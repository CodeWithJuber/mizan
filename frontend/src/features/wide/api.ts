/** Calls to /api/wide (docs/wide-research.md); every route answers only for the run's owner. */
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";
import { errorCode, errorDetail, errorText, PAGE, type Column, type Estimate, type Row, type Run } from "./logic";

export class WideError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string | null,
    /** The server's detail with its figures (a retry's `extra_usd`). */
    readonly detail: Record<string, unknown> | null = null,
  ) {
    super(message);
  }
}

export async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body: unknown = await response.json().catch(() => ({}));
  if (!response.ok) throw new WideError(errorText(body, response.status), response.status, errorCode(body), errorDetail(body));
  return body as T;
}

export function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export interface RunPage {
  run: Run;
  rows: Row[];
  total: number;
}

export interface Planned {
  run: Run;
  rows: Row[];
  estimate: Estimate;
  dropped: number;
  found_by: "items" | "csv" | "words" | "search";
}

export const getRun = (id: string) => call<RunPage>(`/wide/${id}?limit=${PAGE}`);
export const listRuns = () => call<{ runs: Run[] }>("/wide?limit=50");
export const plan = (body: { request: string; csv?: string; items?: string[] }) => call<Planned>("/wide", json("POST", body));
export const edit = (id: string, body: { items?: string[]; columns?: Omit<Column, "key">[] }) =>
  call<Planned>(`/wide/${id}`, json("PATCH", body));
export const start = (id: string) => call<{ run: Run }>(`/wide/${id}/start`, { method: "POST" });
export const stop = (id: string) => call<{ run: Run }>(`/wide/${id}/stop`, { method: "POST" });
/** Failed and skipped rows again, within the run's own cap; `extra` is the money beyond
 * it the person said yes to (the 409 `wide_retry_over_cap` names it). */
export const retry = (id: string, extra?: number) =>
  call<{ run: Run; again: number }>(`/wide/${id}/retry`, extra === undefined ? { method: "POST" } : json("POST", { extra_usd: extra }));

/** The table as CSV, saved through the browser: each value with its link and sentence. */
export async function exportCsv(id: string): Promise<void> {
  const response = await authFetch(`${config.API_URL}/wide/${id}/export.csv`);
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => ({}));
    throw new WideError(errorText(body, response.status), response.status, errorCode(body));
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `wide-research-${id.slice(0, 8)}.csv`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
