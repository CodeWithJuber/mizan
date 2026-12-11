/** Pure checks the extension makes before it touches a page; no browser API here. */

import {
  ACTIONS,
  ACTS,
  type Action,
  type Expect,
  FLAGS,
  type Flag,
  KEYS,
  type Key,
  type Kind,
  LIMITS,
  type Element as Seen,
  type Step,
  refuse,
} from "./protocol";

/** A host name as a browser's URL parser gives it; an IPv4 address matches too (the
 * server's own rule, backend/devices/store.py `_HOST`). */
const HOST =
  /^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$/;
const IPV4 = /^\d{1,3}(?:\.\d{1,3}){3}$/;
const REF = /^e[0-9]{1,6}$/;
const LOOPBACK = new Set(["localhost", "127.0.0.1", "[::1]"]);

/** The site (host) of an http or https page, or "" for anything MIZAN may not use: a
 * browser page, a file, a script, a link with a name or password written in it. */
export function siteOf(url: string): string {
  if (typeof url !== "string" || !url || url.length > LIMITS.url) return "";
  // biome-ignore lint/suspicious/noControlCharactersInRegex: control characters are what we refuse
  if (/[\s\u0000-\u001f\u007f]/.test(url)) return "";
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return "";
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return "";
  if (parsed.username || parsed.password) return "";
  const host = parsed.hostname.toLowerCase().replace(/\.$/, "");
  return HOST.test(host) ? host : "";
}

/** The www twin a site is allowed with ("" for an address or a one-word name). */
export function twin(host: string): string {
  if (IPV4.test(host) || !host.includes(".")) return "";
  if (host.startsWith("www.")) {
    const bare = host.slice(4);
    return bare.includes(".") ? bare : "";
  }
  return `www.${host}`;
}

/** The permission patterns that allow one site (any port, http and https). */
export function patternsFor(host: string): string[] {
  const other = twin(host);
  return [`*://${host}/*`, ...(other ? [`*://${other}/*`] : [])];
}

/** The host one exact permission pattern names; "" for a wide one (every site, a
 * wildcard subdomain, `<all_urls>`), which never makes a site MIZAN may use. */
export function hostOfPattern(pattern: string): string {
  const found = /^(?:\*|https?):\/\/([^/*]+)\/\*$/.exec(pattern);
  if (!found?.[1]) return "";
  const host = found[1].toLowerCase();
  return HOST.test(host) ? host : "";
}

/** Whether `host` is the MIZAN server itself: its host, that host's www twin, or this
 * computer (localhost, `*.localhost`, 127.x.x.x, 0.0.0.0). The server refuses its own
 * names too, for every name it answers on (backend/devices/store.py `is_own`). */
export function isOwnServer(host: string, serverHost: string): boolean {
  if (host === "localhost" || host.endsWith(".localhost") || host === "0.0.0.0") return true;
  if (IPV4.test(host) && host.startsWith("127.")) return true;
  if (!serverHost) return false;
  const other = twin(serverHost);
  return host === serverHost || (other !== "" && host === other);
}

/** The sites MIZAN may use: listed by the person in the extension AND granted by the
 * browser, never the MIZAN server's own (MIZAN must not click its own approvals). */
export function sitesFrom(listed: string[], granted: string[], serverHost: string): string[] {
  const allowed = new Set(granted.map(hostOfPattern).filter(Boolean));
  const kept = listed.filter((host) => HOST.test(host) && allowed.has(host) && !isOwnServer(host, serverHost));
  return [...new Set(kept)].sort();
}

/** The MIZAN server's origin from what the person typed. Plain http is accepted only
 * on this computer (a credential must never cross a network unencrypted). */
export function serverOrigin(address: string): string {
  let text = String(address ?? "").trim();
  if (!text) throw new Error("Type your MIZAN server's address, such as mizan.example.com.");
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(text)) text = `https://${text}`;
  let parsed: URL;
  try {
    parsed = new URL(text);
  } catch {
    throw new Error("That is not a web address: type it as mizan.example.com.");
  }
  if (parsed.username || parsed.password) {
    throw new Error("Type the address without a name or password in it.");
  }
  if (parsed.protocol === "http:" && !LOOPBACK.has(parsed.hostname)) {
    throw new Error("Use the https address of your MIZAN server.");
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    throw new Error("Use the https address of your MIZAN server.");
  }
  return parsed.origin;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function clamp(value: unknown, low: number, high: number, fallback: number): number {
  if (value === undefined) return fallback;
  if (typeof value !== "number" || !Number.isFinite(value) || value < low) {
    refuse("bad_step", "a number in this step is not one MIZAN sends");
  }
  return Math.min(Math.floor(value), high);
}

function text(value: unknown, limit: number): value is string {
  return typeof value === "string" && value.length <= limit;
}

function parseKind(value: unknown): Kind {
  if (
    !isRecord(value) ||
    !text(value.tag, 40) ||
    !text(value.role, 40) ||
    (value.type !== undefined && !text(value.type, 40)) ||
    (value.href !== undefined && !text(value.href, LIMITS.url)) ||
    !Array.isArray(value.flags) ||
    !value.flags.every((flag) => FLAGS.includes(flag as Flag)) ||
    typeof value.plain !== "boolean"
  ) {
    // A flag this extension does not know is one it cannot compare: no act on it.
    refuse("bad_step", "an action must say what MIZAN decided the element is");
  }
  return {
    tag: value.tag,
    role: value.role,
    ...(value.type !== undefined ? { type: value.type as string } : {}),
    ...(value.href !== undefined ? { href: value.href as string } : {}),
    flags: [...(value.flags as Flag[])],
    plain: value.plain,
  };
}

function parseExpect(value: unknown): Expect {
  if (!isRecord(value) || typeof value.site !== "string" || !HOST.test(value.site)) {
    refuse("bad_step", "an action must carry the site MIZAN checked");
  }
  const site = value.site;
  if (value.label !== undefined && !text(value.label, LIMITS.label)) {
    refuse("bad_step", "the element's name MIZAN checked is not readable");
  }
  return { site, ...(value.label !== undefined ? { label: value.label as string } : {}), kind: parseKind(value.kind) };
}

/** An element as MIZAN's checks compare it (backend/devices/browser.py `_kind`). */
export function kindOf(el: Seen): Omit<Kind, "plain"> {
  return {
    tag: el.tag ?? "",
    role: el.role,
    ...(el.type ? { type: el.type } : {}),
    ...(el.href ? { href: el.href } : {}),
    flags: FLAGS.filter((flag) => el[flag] === true),
  };
}

/** Whether the live element is still what MIZAN decided on: the same tag, role, type,
 * address and flags. A plain link must still look like one here too. */
export function sameKind(kind: Kind, now: Seen): boolean {
  const live = kindOf(now);
  const flags = (list: readonly string[]) => [...new Set(list)].sort().join(" ");
  if (
    live.tag !== kind.tag ||
    live.role !== kind.role ||
    (live.type ?? "") !== (kind.type ?? "") ||
    (live.href ?? "") !== (kind.href ?? "") ||
    flags(live.flags) !== flags(kind.flags)
  ) {
    return false;
  }
  return (
    !kind.plain ||
    (live.tag === "a" && live.role === "link" && /^https?:\/\//i.test(live.href ?? "") && live.flags.length === 0)
  );
}

/** A step from the connection as a typed value, or a `bad_step` refusal. */
export function parseStep(raw: unknown): Step {
  if (!isRecord(raw) || !ACTIONS.includes(raw.action as Action)) {
    refuse("bad_step", "MIZAN sent a step this extension does not know");
  }
  const action = raw.action as Action;
  const step: Step = { action };
  if (action === "goto") {
    if (typeof raw.url !== "string" || !raw.url || raw.url.length > LIMITS.url) {
      refuse("bad_step", "goto needs a link");
    }
    step.url = raw.url;
  }
  if (action === "read") {
    step.max_chars = clamp(raw.max_chars, 1, LIMITS.text, LIMITS.text);
    step.max_elements = clamp(raw.max_elements, 0, LIMITS.elements, LIMITS.elements);
  }
  if (action === "wait") step.ms = clamp(raw.ms, 0, LIMITS.waitMs, 1000);
  if (raw.ref !== undefined || action === "click" || action === "fill") {
    if (typeof raw.ref !== "string" || !REF.test(raw.ref)) {
      refuse("bad_step", "an element is named by a ref from the last read, such as e12");
    }
    step.ref = raw.ref;
  }
  if (action === "fill") {
    if (typeof raw.value !== "string" || !raw.value || raw.value.length > LIMITS.value) {
      refuse("bad_step", `the text to type must be 1 to ${LIMITS.value} characters`);
    }
    step.value = raw.value;
  }
  if (action === "press") {
    if (!KEYS.includes(raw.key as Key)) refuse("bad_step", "that key is not one MIZAN presses");
    step.key = raw.key as Key;
  }
  if (ACTS.has(action)) {
    step.expect = parseExpect(raw.expect);
    if (action !== "fill") {
      if (raw.send !== undefined && typeof raw.send !== "boolean") {
        refuse("bad_step", "send must be true or false");
      }
      step.send = raw.send === true;
    }
  }
  return step;
}

/** The same element name, ignoring spacing (a page may re-render whitespace). */
export function sameLabel(a: string, b: string): boolean {
  const norm = (text: string) => text.replace(/\s+/g, " ").trim();
  return norm(a) === norm(b);
}

/** The name and platform this browser pairs under, from its user agent (shown in
 * Settings → Devices; the platform fits the server's rule, `[a-z0-9-]`, 24 at most). */
export function whoAmI(userAgent: string): { name: string; platform: string } {
  const ua = String(userAgent ?? "");
  const browser =
    (/Edg\//.test(ua) && "Edge") ||
    (/OPR\//.test(ua) && "Opera") ||
    (/Vivaldi\//.test(ua) && "Vivaldi") ||
    (/Firefox\//.test(ua) && "Firefox") ||
    (/Chrome\//.test(ua) && "Chrome") ||
    (/Safari\//.test(ua) && "Safari") ||
    "Browser";
  const [os, platform] =
    (/Android/.test(ua) && ["Android", "android"]) ||
    (/iPhone|iPad|iPod/.test(ua) && ["iOS", "ios"]) ||
    (/CrOS/.test(ua) && ["ChromeOS", "chromeos"]) ||
    (/Windows/.test(ua) && ["Windows", "windows"]) ||
    (/Mac OS X|Macintosh/.test(ua) && ["macOS", "macos"]) ||
    (/Linux/.test(ua) && ["Linux", "linux"]) || ["", "other"];
  return { name: os ? `${browser} on ${os}` : browser, platform };
}
