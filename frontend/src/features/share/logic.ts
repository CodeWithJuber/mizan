/**
 * Share links' pure rules: the code in a page address, the link to copy, and the
 * plain words the dialog, the list and the public page show.
 */
import type { ExpiryDays, Share, SharedStep, ShareKind } from "./api";

/** 128 random bits as URL-safe base64, as the server makes them. */
const CODE = /^[A-Za-z0-9_-]{22}$/;

/** The code of a share page address (`/s/<code>`), or null for any other page. */
export function shareCode(pathname: string): string | null {
  const match = /^\/s\/([^/]+)\/?$/.exec(pathname);
  return match && CODE.test(match[1]) ? match[1] : null;
}

/** The address to copy and send: this server's origin and the page path. */
export function shareUrl(origin: string, code: string): string {
  return `${origin.replace(/\/+$/, "")}/s/${code}`;
}

export const EXPIRY_CHOICES: { value: string; days: ExpiryDays; label: string }[] = [
  { value: "1", days: 1, label: "1 day" },
  { value: "7", days: 7, label: "7 days" },
  { value: "30", days: 30, label: "30 days" },
  { value: "never", days: null, label: "Never" },
];

export function expiryDays(value: string): ExpiryDays {
  const choice = EXPIRY_CHOICES.find((item) => item.value === value);
  return choice ? choice.days : 7; // "never" is null: not the default
}

function day(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString(undefined, { dateStyle: "medium" });
}

/** "Stops opening on 9 Dec 2026", "Turned off on …" (expired), "Never stops opening". */
export function expiryWords(share: Pick<Share, "expires" | "expired">): string {
  if (!share.expires) return "Never stops opening";
  return share.expired ? `Expired on ${day(share.expires)}` : `Stops opening on ${day(share.expires)}`;
}

export function viewsWords(views: number): string {
  return views === 1 ? "1 view" : `${views} views`;
}

const KIND_WORDS: Record<ShareKind, string> = { chat: "Chat", message: "One answer", file: "File" };

export function kindWords(kind: ShareKind): string {
  return KIND_WORDS[kind] ?? "Chat";
}

/** "Searched the web (2)"; a failed step says so. */
export function stepLine(step: SharedStep): string {
  const times = step.count > 1 ? ` (${step.count})` : "";
  return `${step.label}${times}${step.ok ? "" : ", did not succeed"}`;
}

/** A file's size in plain words. */
export function sizeWords(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** "Snapshot taken on 9 Dec 2026, 10:42": the public page's header line. */
export function takenWords(iso: string | null | undefined): string {
  const date = iso ? new Date(iso) : null;
  if (!date || Number.isNaN(date.getTime())) return "Shared snapshot";
  return `Shared snapshot taken on ${date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}`;
}

/** Only a web address is shown as a link on the public page. */
export function webLink(url: string | undefined): string | undefined {
  return url && /^https?:\/\//i.test(url) ? url : undefined;
}

/** What the share dialog says when the copy hides values (Satr, and the codes of private
 * links such as a dev-server preview); "" when it hides none. */
export function hiddenWords(count: number | undefined): string {
  if (!count) return "";
  return count === 1
    ? "1 value that looks like a key, a code or a private link is hidden in this copy: it reads [redacted…]."
    : `${count} values that look like keys, codes or private links are hidden in this copy: they read [redacted…].`;
}
