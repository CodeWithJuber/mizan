/**
 * Writing (docs/writing.md): the person's own documents, in Markdown, and the
 * AI actions on a selection. Every call goes to `/api/writing*`; the server
 * checks the owner on each one and never changes a document by itself.
 */
import { config } from "../../config";
import { apiErrorMessage } from "../../hooks/useApi";
import { authFetch } from "../../utils/authFetch";
import type { AlteredQuote } from "./quotes";

export interface WritingDoc {
  id: string;
  title: string;
  markdown: string;
  created: string;
  /** UTC ISO time of the last save: the If-Match of the next one. */
  updated: string;
  source: { chat_id: string; message_id: string } | null;
}

export interface WritingListItem {
  id: string;
  title: string;
  updated: string;
}

export interface WritingList {
  documents: WritingListItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface WritingVersion {
  id: string;
  created: string;
  chars: number;
  preview: string;
}

export type WritingAction = "continue" | "rewrite" | "shorten" | "explain" | "cite";

/** What a source said about one claim of the passage (cite). */
export interface WritingSource {
  claim: string;
  verdict: "supported" | "contradicted";
  url: string;
  title: string;
  quote: string;
  source: string;
}

export interface WritingFindings {
  sidq?: unknown;
  ahl?: unknown;
  amanah?: unknown;
  /** The answer reached its length limit. */
  truncated?: boolean;
}

export interface WritingSuggestion {
  suggestion: string;
  findings: WritingFindings;
  sources: WritingSource[];
}

/** A refusal with the server's code (`edited_elsewhere`, `too_large`, `budget_exhausted`, …). */
export class WritingError extends Error {
  readonly status: number;
  readonly code: string;
  /** `edited_elsewhere`: when the newer text was saved. */
  readonly updated?: string;

  constructor(status: number, code: string, message: string, updated?: string) {
    super(message);
    this.name = "WritingError";
    this.status = status;
    this.code = code;
    this.updated = updated;
  }
}

/** The server's error envelope as one WritingError: `detail` is our `{code, message}` or a sentence. */
export function writingError(status: number, body: unknown): WritingError {
  const data = body && typeof body === "object" ? (body as Record<string, unknown>) : {};
  const detail = data.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const { code, message, updated } = detail as Record<string, unknown>;
    return new WritingError(
      status,
      typeof code === "string" ? code : "error",
      typeof message === "string" && message ? message : `Request failed (${status})`,
      typeof updated === "string" ? updated : undefined,
    );
  }
  const error = data.error && typeof data.error === "object" ? (data.error as Record<string, unknown>) : {};
  return new WritingError(
    status,
    typeof error.code === "string" ? error.code : "error",
    apiErrorMessage(data) || `Request failed (${status})`,
  );
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authFetch(`${config.API_URL}/writing${path}`, init);
  const body: unknown = await response.json().catch(() => ({}));
  if (!response.ok) throw writingError(response.status, body);
  return body as T;
}

function json(method: string, body: unknown, headers: Record<string, string> = {}): RequestInit {
  return { method, headers: { "Content-Type": "application/json", ...headers }, body: JSON.stringify(body) };
}

export const writingApi = {
  list: (limit = 50, offset = 0) => call<WritingList>(`?limit=${limit}&offset=${offset}`),
  create: (title = "", markdown = "") => call<WritingDoc>("", json("POST", { title, markdown })),
  get: (id: string) => call<WritingDoc>(`/${encodeURIComponent(id)}`),
  /** Saves only when the document is still the one read at `expected` (409 `edited_elsewhere` otherwise). */
  save: (id: string, expected: string, change: { title?: string; markdown?: string }) =>
    call<WritingDoc>(`/${encodeURIComponent(id)}`, json("PATCH", change, { "If-Match": expected })),
  remove: (id: string) => call<{ removed: boolean }>(`/${encodeURIComponent(id)}`, { method: "DELETE" }),
  versions: (id: string) => call<{ versions: WritingVersion[] }>(`/${encodeURIComponent(id)}/versions`),
  restore: (id: string, versionId: string) =>
    call<WritingDoc>(`/${encodeURIComponent(id)}/versions/${encodeURIComponent(versionId)}/restore`, { method: "POST" }),
  assist: (id: string, request: { action: WritingAction; selection: string; before?: string; after?: string }) =>
    call<WritingSuggestion>(`/${encodeURIComponent(id)}/assist`, json("POST", request)),
  /** Quotations that differ from the source: listed, never changed. */
  quotes: (id: string) => call<{ altered: AlteredQuote[]; unchecked?: string[] }>(`/${encodeURIComponent(id)}/quotes`),
  ayah: (ref: string) => call<{ markdown: string; reference: string }>("/insert/quran", json("POST", { ref })),
  fromChat: (chatId: string, messageId: string) =>
    call<WritingDoc>("/from-chat", json("POST", { chat_id: chatId, message_id: messageId })),
};

/** An answer a Deep research run wrote (its usage carries `research` with sources): it can be saved as a document. */
export function hasResearch(meta: object | undefined): boolean {
  const research = meta && "research" in meta ? (meta as { research?: unknown }).research : undefined;
  return Boolean(research && typeof research === "object" && Array.isArray((research as { sources?: unknown }).sources));
}

/** The forms a document downloads in: Markdown as stored, sanitised HTML, Word, PDF. */
export type ExportFormat = "md" | "html" | "docx" | "pdf";

/** Download the document in one of its forms, under the name the server gives. */
export async function exportDocument(id: string, format: ExportFormat, title: string): Promise<void> {
  const response = await authFetch(`${config.API_URL}/writing/${encodeURIComponent(id)}/export?format=${format}`);
  if (!response.ok) throw writingError(response.status, await response.json().catch(() => ({})));
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = downloadName(response.headers.get("Content-Disposition"), title, format);
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** The UTF-8 name from Content-Disposition (`filename*=`), else the plain one, else the title. */
export function downloadName(disposition: string | null, title: string, format: ExportFormat): string {
  const encoded = disposition?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  if (encoded) {
    try {
      return decodeURIComponent(encoded);
    } catch {
      // A malformed name: fall through to the plain one.
    }
  }
  const plain = disposition?.match(/filename="([^"]+)"/i)?.[1];
  return plain || `${title.trim() || "document"}.${format}`;
}
