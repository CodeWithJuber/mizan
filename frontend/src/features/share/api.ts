/**
 * Share links (docs/sharing.md): a read-only snapshot of a chat, one answer or a
 * file, opened by anyone who has the link. The owner's calls go to `/api/shares*`
 * (the server checks the owner on each); the public page reads `/api/public/share/<code>`
 * with no account. A link's code is returned once, when it is made.
 */
import { config } from "../../config";
import { apiErrorMessage } from "../../hooks/useApi";
import { authFetch } from "../../utils/authFetch";

export type ShareKind = "chat" | "message" | "file";
/** Days until the link stops opening; null: never. */
export type ExpiryDays = 1 | 7 | 30 | null;

/** A link as its owner sees it: never its code, never the snapshot's words. */
export interface Share {
  id: string;
  kind: ShareKind;
  chat_id: string;
  message_id: string | null;
  file_id: string | null;
  title: string;
  created: string;
  updated: string;
  expires: string | null;
  expired: boolean;
  views: number;
  messages: number;
}

export interface ShareList {
  shares: Share[];
  total: number;
  limit: number;
  offset: number;
}

export interface Made {
  share: Share;
  /** Shown this once; the server keeps only its SHA-256. */
  code: string;
  path: string;
}

export interface SharedStep {
  label: string;
  count: number;
  ok: boolean;
}

export interface SharedMessage {
  role: "user" | "assistant";
  text: string;
  at: string;
  images?: { sha: string; media_type: string }[];
  steps?: SharedStep[];
  sources?: { title: string; url: string }[];
  isnad?: unknown;
  sidq?: unknown;
  ahl?: unknown;
  /** Longer than a shared link holds: its end and its checks are left out. */
  cut?: boolean;
}

/** What a reader of the link sees. */
export interface SharedView {
  kind: ShareKind;
  title: string;
  /** When the snapshot was taken (UTC ISO). */
  taken: string | null;
  messages?: SharedMessage[];
  omitted?: number;
  file?: { name: string; kind: string; size: number };
  /** The preview only (never the public page): values hidden in this copy. */
  hidden?: number;
}

export interface ShareTarget {
  chatId: string;
  messageId?: string;
  fileId?: string;
}

/** A refusal with the server's code (`nothing_to_share`, `too_many_shares`, `not_found`, …). */
export class ShareError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ShareError";
    this.status = status;
    this.code = code;
  }
}

export function shareError(status: number, body: unknown): ShareError {
  const data = body && typeof body === "object" ? (body as Record<string, unknown>) : {};
  const detail = data.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const { code, message } = detail as Record<string, unknown>;
    return new ShareError(
      status,
      typeof code === "string" ? code : "error",
      typeof message === "string" && message ? message : `Request failed (${status})`,
    );
  }
  const error = data.error && typeof data.error === "object" ? (data.error as Record<string, unknown>) : {};
  return new ShareError(
    status,
    typeof error.code === "string" ? error.code : "error",
    apiErrorMessage(data) || `Request failed (${status})`,
  );
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authFetch(`${config.API_URL}/shares${path}`, init);
  const body: unknown = await response.json().catch(() => ({}));
  if (!response.ok) throw shareError(response.status, body);
  return body as T;
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

function target({ chatId, messageId, fileId }: ShareTarget) {
  return { chat_id: chatId, ...(messageId ? { message_id: messageId } : {}), ...(fileId ? { file_id: fileId } : {}) };
}

export const shareApi = {
  list: (limit = 20, offset = 0) => call<ShareList>(`?limit=${limit}&offset=${offset}`),
  preview: (what: ShareTarget) => call<SharedView>("/preview", json("POST", target(what))),
  create: (what: ShareTarget, expires: ExpiryDays) =>
    call<Made>("", json("POST", { ...target(what), expires_in_days: expires })),
  /** A new snapshot for the same link (`refresh`) and/or a new expiry counted from now. */
  update: (id: string, change: { refresh?: boolean; expires_in_days?: ExpiryDays }) =>
    call<Share>(`/${encodeURIComponent(id)}`, json("PATCH", change)),
  revoke: (id: string) => call<{ revoked: string }>(`/${encodeURIComponent(id)}`, { method: "DELETE" }),
};

/** The public side: no account, the code is the only credential. */
export const publicShare = {
  base: (code: string) => `${config.API_URL}/public/share/${encodeURIComponent(code)}`,
  image: (code: string, sha: string) => `${publicShare.base(code)}/images/${encodeURIComponent(sha)}`,
  file: (code: string) => `${publicShare.base(code)}/file`,
  async read(code: string): Promise<SharedView> {
    const response = await fetch(publicShare.base(code), { referrerPolicy: "no-referrer", credentials: "omit" });
    const body: unknown = await response.json().catch(() => ({}));
    if (!response.ok) throw shareError(response.status, body);
    return body as SharedView;
  },
};
