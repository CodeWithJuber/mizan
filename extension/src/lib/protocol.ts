/**
 * The steps MIZAN sends on the device connection and the answers it reads
 * (docs/my-browser.md, "Steps and answers"). The server checks every step before it is
 * sent; the extension checks again here, in the person's browser, because the page may
 * have changed in between and because a step is outside input like any other.
 */

export const ACTIONS = [
  "inspect",
  "goto",
  "read",
  "screenshot",
  "wait",
  "click",
  "fill",
  "press",
] as const;
export type Action = (typeof ACTIONS)[number];

/** Steps that change the page: they carry what MIZAN checked (`expect`). */
export const ACTS = new Set<Action>(["click", "fill", "press"]);

export const KEYS = [
  "Enter",
  "Tab",
  "Escape",
  "ArrowDown",
  "ArrowUp",
  "Space",
  "Backspace",
] as const;
export type Key = (typeof KEYS)[number];

export const LIMITS = {
  url: 2000,
  value: 2000,
  text: 20000,
  elements: 300,
  waitMs: 10000,
  label: 200,
} as const;

/** What an element may be besides its tag and role; each one makes a link more than a
 * page to open (backend/devices/browser.py `_FLAGS`). */
export const FLAGS = [
  "password",
  "file",
  "download",
  "submits",
  "card",
  "form",
  "editable",
  "new_tab",
  "ping",
  "handler",
] as const;
export type Flag = (typeof FLAGS)[number];

/** What MIZAN decided an element is when it checked it. The page may change the
 * element between MIZAN's look and the act (another address, a new window, a form
 * around it), so the act is refused unless the live element is still this. */
export interface Kind {
  tag: string;
  role: string;
  type?: string;
  /** A link's address as the browser resolved it. */
  href?: string;
  flags: Flag[];
  /** A plain link: the only click that may go without asking after Always. */
  plain: boolean;
}

export interface Expect {
  site: string;
  label?: string;
  kind: Kind;
}

export interface Step {
  action: Action;
  url?: string;
  ref?: string;
  value?: string;
  key?: Key;
  ms?: number;
  max_chars?: number;
  max_elements?: number;
  expect?: Expect;
  send?: boolean;
}

/** What the extension says about one element; never a field's value. MIZAN reads the
 * element, not its words: only a plain link (an `a` whose `href` is a page of an
 * allowed site) or typing the person's own words goes without asking after Always. */
export interface Element {
  ref: string;
  role: string;
  label: string;
  /** The element's tag, lower case ("a", "button", "div"). */
  tag?: string;
  /** A link's address as the browser resolves it (only for an `a` with an `href`). */
  href?: string;
  /** It takes typing: a text field, a text area or an editable element. */
  editable?: true;
  /** A link that opens another window or tab (a `target` other than `_self`). */
  new_tab?: true;
  type?: string;
  password?: true;
  file?: true;
  download?: true;
  submits?: true;
  card?: true;
  form?: true;
  /** A link that reports its click to other addresses (a `ping` attribute). */
  ping?: true;
  /** It carries a script of the page's own in an `on…` attribute (`onclick`…). A
   * handler a page adds by script cannot be seen from the extension; what it sends is
   * held like any other request of the tab (lib/hold.ts). */
  handler?: true;
}

export interface Held {
  method: string;
  url: string;
}

/** The codes MIZAN reads in a refusal ("<code>: <words>"). */
export type RefusalCode =
  | "stopped"
  | "paused"
  | "not_allowed"
  | "no_element"
  | "secure_field"
  | "changed"
  | "cannot_type"
  | "no_tab"
  | "hidden"
  | "no_picture"
  | "bad_step"
  | "failed";

export class Refusal extends Error {
  readonly code: RefusalCode;

  constructor(code: RefusalCode, words: string) {
    super(words);
    this.code = code;
  }

  /** How the device connection carries it: `{"id", "ok": false, "error"}`. */
  get wire(): string {
    return `${this.code}: ${this.message}`;
  }
}

export function refuse(code: RefusalCode, words: string): never {
  throw new Refusal(code, words);
}
