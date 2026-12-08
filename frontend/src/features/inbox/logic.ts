/**
 * Inbox (docs/inbox.md): the shapes the server returns and the pure helpers the page
 * uses — triage words and tones, provider hints for the account form, error sentences
 * from the server's typed codes, and the times a reminder is set for.
 */

export type Triage = "act" | "reply" | "read_later" | "ignore";
export const TRIAGES: Triage[] = ["act", "reply", "read_later", "ignore"];

export interface Account {
  id: string;
  address: string;
  username: string;
  imap_host: string;
  imap_port: number;
  smtp_host: string;
  smtp_port: number;
  created: number;
  last_poll: number | null;
  failures: number;
  last_error: string | null;
}

export interface Message {
  id: string;
  account: string;
  uid: number;
  message_id: string;
  sender: string;
  sender_address: string;
  reply_to: string;
  to: string;
  subject: string;
  date: string;
  snippet: string;
  size: number;
  automatic: boolean;
  listed: boolean;
  skipped: string | null;
  triage: Triage;
  triage_p: number;
  unsure: boolean;
  labelled_by: "mizan" | "you";
  summary: string | null;
  seen: boolean;
}

export type DraftStatus = "draft" | "sending" | "sent" | "failed" | "uncertain";

export interface Draft {
  id: string;
  account: string;
  message: string;
  to: string;
  subject: string;
  body: string;
  status: DraftStatus;
  error: string | null;
  created: number;
  updated: number;
  sent: number | null;
}

export interface AmanahSummary {
  ignored: number;
  kinds: string[];
}

const WORDS: Record<Triage, string> = {
  act: "To do",
  reply: "Reply",
  read_later: "Read later",
  ignore: "Ignore",
};

export function triageWords(triage: Triage): string {
  return WORDS[triage] ?? triage;
}

/** The chip's text: the label, who gave it, and whether MIZAN is unsure. */
export function triageLabel(message: Pick<Message, "triage" | "unsure" | "labelled_by">): string {
  const words = triageWords(message.triage);
  if (message.labelled_by === "you") return `${words} (yours)`;
  return message.unsure ? `${words} (unsure)` : words;
}

/** State colours with words, never colour alone; normal text on a light tint. */
export function triageTone(triage: Triage): string {
  switch (triage) {
    case "act":
      return "bg-warning/15 text-foreground";
    case "reply":
      return "bg-info/12 text-foreground";
    case "read_later":
      return "bg-success/10 text-foreground";
    default:
      return "bg-muted text-muted-foreground";
  }
}

export function percent(p: number): string {
  return `${Math.round(Math.max(0, Math.min(1, p)) * 100)}%`;
}

export interface Preset {
  name: string;
  imap_host: string;
  imap_port: number;
  smtp_host: string;
  smtp_port: number;
  hint: string;
}

export const PRESETS: Record<"gmail" | "outlook", Preset> = {
  gmail: {
    name: "Gmail",
    imap_host: "imap.gmail.com",
    imap_port: 993,
    smtp_host: "smtp.gmail.com",
    smtp_port: 465,
    hint: "Gmail takes an app password here (Google Account → Security → App passwords, with 2-Step Verification on), not your usual password. Or use the Gmail connector instead.",
  },
  outlook: {
    name: "Outlook",
    imap_host: "outlook.office365.com",
    imap_port: 993,
    smtp_host: "smtp.office365.com",
    smtp_port: 587,
    hint: "Outlook takes an app password here where your account allows one, not your usual password. If it does not, use the Outlook connector instead.",
  },
};

const GMAIL = new Set(["gmail.com", "googlemail.com"]);
const OUTLOOK = new Set(["outlook.com", "hotmail.com", "live.com", "msn.com"]);

/** The provider a known address belongs to (to fill the servers in for the person). */
export function presetFor(address: string): Preset | null {
  const domain = address.trim().toLowerCase().split("@")[1] ?? "";
  if (GMAIL.has(domain)) return PRESETS.gmail;
  if (OUTLOOK.has(domain)) return PRESETS.outlook;
  return null;
}

// The request fields a validation error can name, as the form labels them.
const FIELD_NAMES = new Map<string, string>([
  ["address", "Email address"],
  ["username", "User name"],
  ["imap_host", "IMAP server"],
  ["imap_port", "IMAP port"],
  ["smtp_host", "SMTP server"],
  ["smtp_port", "SMTP port"],
  ["app_password", "App password"],
  ["confirm_to", "Recipient"],
  ["when", "Time"],
  ["instructions", "Instructions"],
  ["body", "Reply text"],
  ["subject", "Subject"],
]);

export interface ApiError {
  code: string;
  message: string;
}

/**
 * The server's error as one sentence: a typed Inbox error ({code, message}), a
 * validation error naming its field, or the status when the body says nothing.
 */
export function errorOf(body: unknown, status: number): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const typed = detail as { code?: unknown; message?: unknown };
    if (typeof typed.message === "string") {
      return { code: typeof typed.code === "string" ? typed.code : "error", message: typed.message };
    }
  }
  if (typeof detail === "string") return { code: "error", message: detail };
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { loc?: unknown[]; msg?: unknown };
    const name = String(first.loc?.[first.loc.length - 1] ?? "");
    const field = FIELD_NAMES.get(name) ?? "A field";
    return { code: "invalid_request", message: `${field}: ${String(first.msg ?? "is not valid")}` };
  }
  if (status === 429) return { code: "rate_limited", message: "Too many requests at once: wait a moment and try again" };
  return { code: "error", message: `The request did not work (status ${status}): try again` };
}

/** Which account-form field an account error is about (to mark it invalid). */
export function fieldFor(code: string): "address" | "imap" | "smtp" | "password" | null {
  switch (code) {
    case "auth_failed":
      return "password";
    case "tls_required":
    case "invalid_host":
    case "host_refused":
    case "tls_failed":
    case "unreachable":
    case "timeout":
      return "imap";
    case "account_exists":
      return "address";
    default:
      return null;
  }
}

export function canEdit(draft: Pick<Draft, "status">): boolean {
  return draft.status === "draft" || draft.status === "failed";
}

export function draftStatusWords(draft: Pick<Draft, "status">): string {
  switch (draft.status) {
    case "draft":
      return "Draft";
    case "sending":
      return "Sending";
    case "sent":
      return "Sent";
    case "failed":
      return "Not sent";
    case "uncertain":
      return "May have been sent";
  }
}

/**
 * A reply goes to the mail's Reply-To when it has one, and whoever wrote the mail chose
 * that address: when it is not the sender's, the send confirmation says so.
 */
export function replyToNote(to: string, message: Pick<Message, "reply_to" | "sender_address">): string | null {
  const replyTo = message.reply_to.trim();
  const sender = message.sender_address.trim();
  const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
  if (!replyTo || !sender || same(replyTo, sender) || !same(to.trim(), replyTo)) return null;
  return `Replies go to ${replyTo}, not the sender ${sender}.`;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** A `datetime-local` value for tomorrow at 09:00, in the person's own time zone. */
export function tomorrowMorning(now: Date): string {
  const next = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 9, 0);
  return `${next.getFullYear()}-${pad(next.getMonth() + 1)}-${pad(next.getDate())}T09:00`;
}

/** A `datetime-local` value (the person's local time) as the UTC ISO time the API takes. */
export function remindAt(local: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(local)) return null;
  const moment = new Date(local);
  return Number.isNaN(moment.getTime()) ? null : moment.toISOString();
}

/** A message's date, short, in the person's own time zone. */
export function shortDate(iso: string, now: Date = new Date()): string {
  const date = new Date(iso);
  if (!iso || Number.isNaN(date.getTime())) return "";
  const sameDay = date.toDateString() === now.toDateString();
  return sameDay
    ? date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

// An account's last error code (inbox/errors.py) in a few words.
const ERROR_WORDS = new Map<string, string>([
  ["auth_failed", "the server refused the password"],
  ["tls_failed", "no secure connection"],
  ["timeout", "the server did not answer in time"],
  ["unreachable", "the server could not be reached"],
  ["host_refused", "the server's address is not allowed"],
  ["server_error", "the server answered with an error"],
  ["secrets_unreadable", "the saved password cannot be read"],
  ["too_large", "a message was too large"],
]);

/** What went wrong at an account's last check, in words. */
export function accountState(account: Pick<Account, "last_error" | "last_poll">): string {
  if (account.last_error) return `Last check failed: ${ERROR_WORDS.get(account.last_error) ?? "an error"}`;
  if (account.last_poll) return `Checked ${new Date(account.last_poll * 1000).toLocaleString()}`;
  return "Not checked yet";
}
