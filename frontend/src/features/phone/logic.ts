/**
 * Phone (docs/phone.md): the shapes `/api/phone*` returns and the pure helpers the
 * Settings → Phone page uses — money, Twilio statuses in words, call lengths and
 * costs, the link steps and the server's typed refusals.
 */
import { errorOf as typedError, type ApiError } from "../inbox/logic";
import type { PhonePreview } from "../../utils/agentActivity";

export interface Linked {
  number: string;
  display: string;
  linked: string;
}

export interface PhoneStatus {
  enabled: boolean;
  texts: boolean;
  calls: boolean;
  number: string;
  number_display: string;
  sms_usd: number | null;
  call_minute_usd: number | null;
  call_max_minutes: number;
  daily_limit: number;
  linked: Linked | null;
  code_waiting: boolean;
  used_today: number;
  name: string;
  name_suggested: string;
}

export interface Contact {
  id: string;
  name: string;
  number: string;
  display: string;
  created: string;
}

export interface SentText {
  id: string;
  kind: "code" | "out" | "reply";
  chat_id: string;
  number: string;
  display: string;
  name: string;
  body: string;
  segments: number;
  cost_usd: number;
  status: string;
  created: string;
}

export interface CallAnswer {
  step: number;
  question: string;
  answer: string;
  confidence: number | null;
  at: string;
}

export interface Call {
  id: string;
  chat_id: string;
  number: string;
  display: string;
  name: string;
  on_behalf: string;
  script: string;
  questions: string[];
  language: string;
  status: string;
  duration_s: number | null;
  reserved_usd: number;
  cost_usd: number;
  created: string;
  ended: string | null;
  answers?: CallAnswer[];
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

/** Dollars with the fractions of a cent a text costs kept, at least two decimals. */
export function money(usd: number | null | undefined): string {
  if (typeof usd !== "number" || !Number.isFinite(usd) || usd <= 0) return "$0.00";
  const [whole, fraction = ""] = usd.toFixed(4).split(".");
  return `$${whole}.${fraction.replace(/0+$/, "").padEnd(2, "0")}`;
}

// Twilio's message and call statuses (twilio.com/docs/messaging, /docs/voice/api/call-resource).
const WORDS: Record<string, string> = {
  accepted: "Accepted",
  queued: "Queued",
  sending: "Sending",
  sent: "Sent",
  delivered: "Delivered",
  undelivered: "Not delivered",
  failed: "Failed",
  received: "Received",
  initiated: "Calling",
  ringing: "Ringing",
  "in-progress": "On the call",
  completed: "Ended",
  busy: "Busy",
  "no-answer": "No answer",
  canceled: "Cancelled",
  unknown: "Not known yet",
};

export function statusWords(status: string): string {
  return WORDS[status] ?? status;
}

const GOOD = new Set(["delivered", "completed", "received"]);
const BAD = new Set(["undelivered", "failed", "busy", "no-answer", "canceled"]);

/** A status pill's tint: normal text on a light tint, with the words beside it. */
export function statusTone(status: string): string {
  if (GOOD.has(status)) return "bg-success/10 text-foreground";
  if (BAD.has(status)) return "bg-destructive/10 text-foreground";
  if (status === "unknown") return "bg-warning/15 text-foreground";
  return "bg-muted text-muted-foreground";
}

export function textKind(kind: SentText["kind"] | string): string {
  if (kind === "code") return "Link code";
  if (kind === "reply") return "Reply to your phone";
  return "Text";
}

export function duration(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "";
  const whole = Math.round(seconds);
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  if (!minutes) return `${rest} s`;
  return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
}

/** The digits of a typed or pasted code, six at most. */
export function digits(value: string): string {
  return value.replace(/\D/g, "").slice(0, 6);
}

export function codeReady(code: string): boolean {
  return /^\d{6}$/.test(code);
}

/** Where linking stands: ask for the number, then the code, then show the phone. */
export function linkStep(status: PhoneStatus, sentNow: boolean): "number" | "code" | "linked" {
  if (status.linked) return "linked";
  return sentNow || status.code_waiting ? "code" : "number";
}

/** What is not set up on this server, in a sentence with the next step (null: all on). */
export function readiness(status: PhoneStatus): string | null {
  if (!status.enabled || (!status.texts && !status.calls)) {
    return "Texts and calls are not set up on this server. An administrator turns them on under Settings → " +
      "Developer → System settings → Phone, with a Twilio account, its phone number and auth token.";
  }
  if (!status.calls) return "Calls are off on this server: MIZAN can text for you, not call.";
  if (!status.texts) return "Texts are off on this server: MIZAN can call for you, not text, and linking your phone needs a text.";
  return null;
}

export function priceLine(status: PhoneStatus): string {
  const parts: string[] = [];
  if (status.texts) parts.push(`A text costs ${money(status.sms_usd)} a part.`);
  if (status.calls) {
    const most = (status.call_minute_usd ?? 0) * status.call_max_minutes;
    parts.push(
      `A call costs ${money(status.call_minute_usd)} a minute, at most ${status.call_max_minutes} minutes (${money(most)}).`,
    );
  }
  return parts.join(" ");
}

/** Today's count against the daily limit (0 on the server means none at all). */
export function usageLine(status: PhoneStatus): string {
  return status.daily_limit > 0
    ? `Today: ${status.used_today} of ${status.daily_limit} texts and calls.`
    : "This server allows no texts or calls a day.";
}

const ENDED = new Set(["completed", "busy", "failed", "no-answer", "canceled"]);

/** What a call cost once it ended, or the most held while it runs. */
export function callCost(call: Pick<Call, "status" | "cost_usd" | "reserved_usd" | "duration_s">): string {
  if (ENDED.has(call.status)) {
    const length = call.duration_s && call.duration_s > 0 ? ` for ${duration(call.duration_s)}` : "";
    return `${money(call.cost_usd)}${length}`;
  }
  if (call.status === "unknown") return `Up to ${money(call.reserved_usd)} held: Twilio has not said how it ended`;
  return `Up to ${money(call.reserved_usd)} held while the call runs`;
}

export function heard(confidence: number | null | undefined): string {
  if (typeof confidence !== "number" || !Number.isFinite(confidence)) return "";
  return `heard with ${Math.round(Math.max(0, Math.min(1, confidence)) * 100)}% confidence`;
}

// The request fields a validation error can name, as the page labels them.
const FIELD_NAMES = new Map<string, string>([
  ["number", "Phone number"],
  ["region", "Country"],
  ["code", "Code"],
  ["name", "Name"],
]);

/** The server's error as one sentence; a validation error names the phone field. */
export function errorOf(body: unknown, status: number): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { loc?: unknown[]; msg?: unknown };
    const name = String(first.loc?.[first.loc.length - 1] ?? "");
    const field = FIELD_NAMES.get(name) ?? "A field";
    return { code: "invalid_request", message: `${field}: ${String(first.msg ?? "is not valid")}` };
  }
  return typedError(body, status);
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** An approval card's title for a text or a call: who it goes to, by name if given. */
export function cardTitle(phone: PhonePreview): string {
  return `${phone.kind === "phone_call" ? "Call" : "Text"} ${phone.name || phone.to}`;
}

/** What the server's reason says besides the card's own words (they start "Text <number>"
 *  or "Call <number>", `service.text_card`/`calls.card`): a finding such as Amanah's is
 *  kept, the words the rows already show are not repeated. A reason that does not hold
 *  the card's words is kept whole, so the card never says less than the server did. */
export function reasonBesides(reason: string, phone: PhonePreview): string {
  const at = reason.indexOf(`${phone.kind === "phone_call" ? "Call" : "Text"} ${phone.to}`);
  return (at < 0 ? reason : reason.slice(0, at)).trim();
}

export interface CardRow {
  label: string;
  value: string;
  /** Kept as written, line breaks and all (the words of a text or a call). */
  block?: boolean;
}

const plural = (count: number, one: string) => `${count} ${one}${count === 1 ? "" : "s"}`;

/** What an approval card shows of a text or a call, row by row: the number, every word
 *  as it is sent or said, and the cost (a call's at its longest). */
export function cardRows(phone: PhonePreview): CardRow[] {
  const to = { label: "To", value: phone.name ? `${phone.to} (${phone.name})` : phone.to };
  if (phone.kind === "phone_text") {
    return [
      to,
      { label: "The text, as it is sent", value: phone.text, block: true },
      { label: "Cost", value: `${plural(phone.segments, "part")} · ${money(phone.costUsd)}` },
    ];
  }
  return [
    to,
    { label: "It says first", value: phone.disclosure, block: true },
    { label: "Then it says", value: phone.script, block: true },
    ...(phone.questions.length
      ? [{ label: "It asks", value: phone.questions.map((q, index) => `${index + 1}. ${q}`).join("\n"), block: true }]
      : []),
    {
      label: "Length and cost",
      value: `At most ${plural(phone.maxMinutes, "minute")} · up to ${money(phone.maxCostUsd)} (${money(phone.minuteUsd)} a minute)`,
    },
  ];
}
