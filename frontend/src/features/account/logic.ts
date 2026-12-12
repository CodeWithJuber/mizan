/**
 * The account screens' rules, kept apart from the screens (docs/accounts.md). The server
 * decides every rule; these only guide the person while they type and read the answers.
 */
import { ApiError } from "../../hooks/useApi";

export type SignupMode = "open" | "invite" | "closed";

export interface SignupInfo {
  mode: SignupMode;
  /** The server can send mail: offer the optional address and the reset link. */
  email: boolean;
  minLength: number;
}

const MODES: readonly SignupMode[] = ["open", "invite", "closed"];
export const DEFAULT_MIN_LENGTH = 10;
/** The server's own bound on a mail link's code (`TokenBody`). */
const MAX_LINK_CODE = 100;
/** Shorter names are too common a piece of text to forbid (`MIN_NAME_LENGTH`). */
const MIN_NAME_LENGTH = 4;

/** `GET /api/auth/signup`, or null when the answer cannot be read (never a guessed mode). */
export function parseSignupInfo(data: unknown): SignupInfo | null {
  if (!data || typeof data !== "object") return null;
  const { mode, email, min_length: minLength } = data as Record<string, unknown>;
  if (typeof mode !== "string" || !MODES.includes(mode as SignupMode)) return null;
  if (typeof email !== "boolean") return null;
  const length = typeof minLength === "number" && Number.isInteger(minLength) && minLength > 0 ? minLength : DEFAULT_MIN_LENGTH;
  return { mode: mode as SignupMode, email, minLength: length };
}

/** met / not yet / only the server can tell (the common-password list stays on the server). */
export type HintState = "met" | "unmet" | "server";

export interface PasswordHint {
  id: "length" | "simple" | "name";
  text: string;
  state: HintState;
}

/** The password rule as the person types, in the server's order (`accounts.check_password`). */
export function passwordHints(password: string, username: string, minLength = DEFAULT_MIN_LENGTH): PasswordHint[] {
  // Characters as the server counts them (code points), not UTF-16 units.
  const length = Array.from(password).length;
  const tooSimple = password.length > 0 && (/^\p{Nd}+$/u.test(password) || new Set(Array.from(password)).size === 1);
  const hints: PasswordHint[] = [
    { id: "length", text: `At least ${minLength} characters`, state: length >= minLength ? "met" : "unmet" },
    { id: "simple", text: "Not a common password, not only digits", state: tooSimple ? "unmet" : "server" },
  ];
  const name = username.trim().toLowerCase();
  if (Array.from(name).length >= MIN_NAME_LENGTH) {
    hints.push({ id: "name", text: "Not your username", state: password.toLowerCase().includes(name) ? "unmet" : "met" });
  }
  return hints;
}

export function passwordReady(hints: PasswordHint[]): boolean {
  return hints.every((hint) => hint.state !== "unmet");
}

export interface MailLink {
  kind: "confirm" | "reset";
  /** Empty when the link carries no usable code: the screen says it expired. */
  token: string;
}

/**
 * `/login?confirm=1#k=…` or `/login?reset=1#k=…`, the links the server mails: the code is in
 * the fragment, which a browser never sends, so no access log or Referer holds it. A link
 * mailed before that (`?confirm=1&k=…`, good for 30 minutes) is still read the old way.
 */
export function readMailLink(search: string, hash = ""): MailLink | null {
  const params = new URLSearchParams(search);
  const kind = params.get("confirm") === "1" ? "confirm" : params.get("reset") === "1" ? "reset" : null;
  if (!kind) return null;
  const fragment = new URLSearchParams(hash.startsWith("#") ? hash.slice(1) : hash).get("k");
  const code = (fragment ?? params.get("k") ?? "").trim();
  return { kind, token: code.length > 0 && code.length <= MAX_LINK_CODE ? code : "" };
}

/** The address without the code and the link's flag, so a reload or a shared screen shows neither. */
export function withoutLinkToken(search: string): string {
  const params = new URLSearchParams(search);
  for (const key of ["k", "confirm", "reset"]) params.delete(key);
  const rest = params.toString();
  return rest ? `?${rest}` : "";
}

const UNREADABLE = "The server's answer could not be read. Try again.";

/** `recovery_codes` from sign-up or a new set: strings only, at least one. */
export function readCodes(data: unknown): string[] {
  const codes = (data as { recovery_codes?: unknown } | null)?.recovery_codes;
  if (!Array.isArray(codes) || codes.length === 0 || !codes.every((code) => typeof code === "string" && code)) {
    throw new Error(UNREADABLE);
  }
  return codes as string[];
}

/** `token` from sign-up or a password change. */
export function readToken(data: unknown): string {
  const token = (data as { token?: unknown } | null)?.token;
  if (typeof token !== "string" || !token) throw new Error(UNREADABLE);
  return token;
}

export function recoveryCodesText(codes: string[], username?: string): string {
  const heading = username ? `MIZAN recovery codes for ${username}` : "MIZAN recovery codes";
  return [heading, "Each works once.", "", ...codes].join("\n");
}

/** Deleting needs the username typed exactly (spaces around it aside). */
export function deleteConfirmed(typed: string, username: string): boolean {
  return username.length > 0 && typed.trim() === username;
}

/** The server's shape check for an address (`EmailRequest.address`). */
export function looksLikeEmail(address: string): boolean {
  return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(address.trim());
}

const NETWORK = /failed to fetch|networkerror|load failed/i;
const GENERIC = /^Request failed \(\d+\)$/;

/** The server's own words when it gave some, else the caller's sentence. */
export function accountErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    return error.message && !GENERIC.test(error.message) ? error.message : fallback;
  }
  const message = error instanceof Error ? error.message : "";
  if (NETWORK.test(message)) return "Can't reach the server. Check your connection and try again.";
  return fallback;
}

/** Only an administrator who has not finished setup is sent to the setup wizard. */
export function welcomeTarget({ setupDone, loading, admin }: { setupDone: boolean; loading: boolean; admin: boolean }): "shell" | "welcome" | "wait" {
  if (setupDone) return "shell";
  if (loading) return "wait";
  return admin ? "welcome" : "shell";
}

/**
 * What the delete dialog says, in one place so a test can hold it to docs/accounts.md
 * ("What deleting your account erases", "Kept, and why", "Not erased, and why").
 */
export const DELETE_ERASES = [
  "Every chat, and what MIZAN learned from it",
  "Your agents, projects, watchers, scheduled jobs and queued tasks",
  "Your notes, memory, documents, writing, calendar, inbox accounts and images",
  "Your connectors, linked channels and saved keys",
  "Your recovery codes and email address",
];

/** Each thing that stays: in plain words, why, and the file docs/accounts.md names for it. */
export const DELETE_KEPT = [
  {
    what: "A record of what MIZAN did for your account: when, what kind of action, and how it ended.",
    why: "Signed checkpoints that were already published cover it, so it cannot be removed without breaking them. It holds no word you typed and no address you browsed.",
    doc: "sakk.db",
  },
  {
    what: "A record that an account was deleted, with counts only.",
    why: "Administrators can see that deletions happen and how big they were. It has no name, no words and no content.",
    doc: "mahw.db",
  },
  {
    what: "A line that keeps your old sign-in tokens refused.",
    why: "It holds your account id until the last of those tokens would have expired (a day by default), so nobody can use one after the account is gone.",
    doc: "revocations.json",
  },
];

/** What is outside MIZAN's reach, or cannot be told apart. */
export const DELETE_NOT_ERASED = [
  "Mail MIZAN already sent, and copies sent to other services such as Telegram.",
  "What a connector's own service holds, and backups of the server made before today.",
  "If you are an administrator: your notes and knowledge in the store administrators share, which cannot be told apart from the others'.",
];
