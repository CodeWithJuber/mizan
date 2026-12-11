/**
 * What the page script does inside MIZAN's tab: read the page's words and name its
 * elements (never a field's value), and click, type and press as a person would. No
 * extension API here, so it is tested against a real DOM (jsdom).
 */

import { sameKind, sameLabel } from "../lib/checks";
import type { PageRequest } from "../lib/executor";
import { type Element as Described, type Held, type Key, LIMITS, refuse } from "../lib/protocol";

const CHANGED = "The page changed since MIZAN checked this element, so nothing was done: read the page again.";

const SKIP = new Set([
  "SCRIPT",
  "STYLE",
  "NOSCRIPT",
  "TEMPLATE",
  "TEXTAREA",
  "SELECT",
  "OPTION",
  "INPUT",
  "IFRAME",
  "OBJECT",
  "EMBED",
  "CANVAS",
  "svg",
  "SVG",
]);
const BLOCK = new Set([
  "ADDRESS",
  "ARTICLE",
  "ASIDE",
  "BLOCKQUOTE",
  "BR",
  "DD",
  "DETAILS",
  "DIALOG",
  "DIV",
  "DL",
  "DT",
  "FIELDSET",
  "FIGCAPTION",
  "FIGURE",
  "FOOTER",
  "FORM",
  "H1",
  "H2",
  "H3",
  "H4",
  "H5",
  "H6",
  "HEADER",
  "HR",
  "LI",
  "MAIN",
  "NAV",
  "OL",
  "P",
  "PRE",
  "SECTION",
  "SUMMARY",
  "TABLE",
  "TD",
  "TH",
  "TR",
  "UL",
]);
const ROLES = new Set([
  "button",
  "link",
  "checkbox",
  "radio",
  "tab",
  "menuitem",
  "menuitemcheckbox",
  "menuitemradio",
  "option",
  "switch",
  "combobox",
  "textbox",
  "searchbox",
  "slider",
  "spinbutton",
  "treeitem",
]);
const TEXT_INPUTS = new Set(["text", "search", "email", "url", "tel", "number", "password", ""]);
const SECRET = /\b(current-password|new-password|one-time-code)\b/i;
const CARD =
  /^cc-|\bcc-?(num|number|csc|cvc|exp)|card.?(num|number|code)|\bcvv\b|\bcvc\b|\bcsc\b|security.?code|expir/i;

function clean(text: string | null | undefined, limit: number = LIMITS.label): string {
  return String(text ?? "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, limit);
}

function visible(el: Element): boolean {
  if (el.closest("[hidden]")) return false;
  const check = (el as HTMLElement).checkVisibility;
  return typeof check === "function" ? check.call(el, { visibilityProperty: true }) : true;
}

function editable(el: Element): boolean {
  const value = el.getAttribute("contenteditable");
  return value !== null && value !== "false";
}

function disabled(el: Element): boolean {
  return (el as HTMLButtonElement).disabled === true || el.getAttribute("aria-disabled") === "true";
}

export function actionable(el: Element): boolean {
  if (disabled(el)) return false;
  const tag = el.tagName;
  if (tag === "A") return el.hasAttribute("href");
  if (tag === "INPUT") return (el as HTMLInputElement).type !== "hidden";
  if (tag === "BUTTON" || tag === "SELECT" || tag === "TEXTAREA" || tag === "SUMMARY") return true;
  if (editable(el)) return true;
  const role = el.getAttribute("role")?.trim().split(/\s+/)[0] ?? "";
  return ROLES.has(role);
}

/** Every element under `root` in document order, open shadow roots included. */
function* elementsOf(root: ParentNode): Generator<Element> {
  for (const el of Array.from(root.children)) {
    yield el;
    const shadow = (el as HTMLElement).shadowRoot;
    if (shadow) yield* elementsOf(shadow);
    yield* elementsOf(el);
  }
}

function roleOf(el: Element): string {
  const explicit = el.getAttribute("role")?.trim().split(/\s+/)[0];
  if (explicit) return explicit.slice(0, 40);
  const tag = el.tagName;
  if (tag === "A") return "link";
  if (tag === "BUTTON" || tag === "SUMMARY") return "button";
  if (tag === "TEXTAREA") return "textbox";
  if (tag === "SELECT") return (el as HTMLSelectElement).multiple ? "listbox" : "combobox";
  if (tag === "INPUT") {
    const type = (el as HTMLInputElement).type;
    if (type === "checkbox" || type === "radio") return type;
    if (["button", "submit", "reset", "image", "file"].includes(type)) return "button";
    if (type === "range") return "slider";
    if (type === "number") return "spinbutton";
    if (type === "search") return "searchbox";
    return "textbox";
  }
  return editable(el) ? "textbox" : "generic";
}

function isField(el: Element): boolean {
  return el.tagName === "INPUT" || el.tagName === "SELECT" || el.tagName === "TEXTAREA";
}

/** A label's words without the words of a control inside it (a select's options). */
function labelWords(label: HTMLElement): string {
  const copy = label.cloneNode(true) as HTMLElement;
  for (const inner of Array.from(copy.querySelectorAll("input, select, textarea, [contenteditable]"))) {
    inner.remove();
  }
  return copy.textContent ?? "";
}

/** An element's name as a person reads it. A field's value or an editable area's
 * contents are never its name: those are what the person typed. */
export function labelOf(el: Element): string {
  const aria = clean(el.getAttribute("aria-label"));
  if (aria) return aria;
  const ids = el.getAttribute("aria-labelledby");
  if (ids) {
    const words = ids
      .split(/\s+/)
      .map((id) => el.ownerDocument.getElementById(id))
      .map((found) => (found ? labelWords(found as HTMLElement) : ""))
      .join(" ");
    if (clean(words)) return clean(words);
  }
  if (isField(el)) {
    const labels = (el as HTMLInputElement).labels;
    const fromLabels = clean(Array.from(labels ?? []).map(labelWords).join(" "));
    if (fromLabels) return fromLabels;
    const input = el as HTMLInputElement;
    if (el.tagName === "INPUT" && ["submit", "button", "reset"].includes(input.type)) {
      return clean(input.value) || clean(input.type);
    }
    if (el.tagName === "INPUT" && input.type === "image") return clean(input.alt);
    return (
      clean(el.getAttribute("placeholder")) ||
      clean(el.getAttribute("title")) ||
      clean(el.getAttribute("name"))
    );
  }
  if (editable(el)) {
    return (
      clean(el.getAttribute("aria-placeholder")) ||
      clean(el.getAttribute("data-placeholder")) ||
      clean(el.getAttribute("title"))
    );
  }
  const words = clean(el.textContent);
  if (words) return words;
  const image = el.querySelector("img[alt]");
  return clean(image?.getAttribute("alt")) || clean(el.getAttribute("title"));
}

/** The element a person's click landed on, as MIZAN would name it (for Record). */
export function actionableFrom(event: Event): Element | null {
  for (const node of event.composedPath()) {
    if (node instanceof Element && actionable(node)) return node;
  }
  return null;
}

function formOf(el: Element): HTMLFormElement | null {
  return (el as HTMLInputElement).form ?? el.closest("form");
}

/** What one element is, for MIZAN's checks. */
export function describe(el: Element, ref: string): Described {
  const found: Described = { ref, role: roleOf(el), label: labelOf(el), tag: el.tagName.toLowerCase().slice(0, 40) };
  const tag = el.tagName;
  const input = el as HTMLInputElement;
  if (tag === "A" && el.hasAttribute("href")) found.href = String((el as HTMLAnchorElement).href).slice(0, LIMITS.url);
  // A link that opens another window leaves MIZAN's tab, so its hold no longer covers it.
  const target = (el.getAttribute("target") ?? "").trim().toLowerCase();
  if (tag === "A" && target !== "" && target !== "_self") found.new_tab = true;
  if (textLike(el)) found.editable = true;
  if (tag === "INPUT" || tag === "BUTTON") found.type = clean(input.type, 40);
  const autocomplete = el.getAttribute("autocomplete") ?? "";
  if ((tag === "INPUT" && input.type === "password") || (isField(el) && SECRET.test(autocomplete))) {
    found.password = true;
  }
  if (tag === "INPUT" && input.type === "file") found.file = true;
  if (tag === "A" && el.hasAttribute("download")) found.download = true;
  // A click on such a link also posts to the `ping` addresses.
  if (tag === "A" && el.hasAttribute("ping")) found.ping = true;
  // The page's own script, written on the element. One a page adds from its script is
  // not visible from here (another world); what it sends is held (lib/hold.ts).
  if (Array.from(el.attributes).some((attr) => /^on[a-z]+$/.test(attr.name))) found.handler = true;
  const form = formOf(el);
  if (form) found.form = true;
  if (form && (tag === "BUTTON" || tag === "INPUT") && ["submit", "image"].includes(input.type)) {
    found.submits = true;
  }
  const naming = `${autocomplete} ${el.getAttribute("name") ?? ""} ${el.id}`;
  if (isField(el) && CARD.test(naming.trim())) found.card = true;
  return found;
}

/** Refs that stay with an element for the life of the page. */
export class Refs {
  private ids = new WeakMap<Element, string>();
  private found = new Map<string, WeakRef<Element>>();
  private next = 1;

  of(el: Element): string {
    let ref = this.ids.get(el);
    if (!ref) {
      ref = `e${this.next++}`;
      this.ids.set(el, ref);
      this.found.set(ref, new WeakRef(el));
    }
    return ref;
  }

  find(ref: string): Element | null {
    const el = this.found.get(ref)?.deref();
    return el?.isConnected ? el : null;
  }
}

/** The words a person sees, without fields, editable areas, scripts or hidden parts. */
function pageText(doc: Document, max: number): { text: string; truncated: boolean } {
  const parts: string[] = [];
  let size = 0;
  const budget = max * 2 + 1000;
  const walk = (node: Node) => {
    for (const child of Array.from(node.childNodes)) {
      if (size > budget) return;
      if (child.nodeType === 3) {
        const data = (child as Text).data;
        parts.push(data);
        size += data.length;
        continue;
      }
      if (child.nodeType !== 1) continue;
      const el = child as Element;
      if (SKIP.has(el.tagName) || editable(el) || !visible(el)) continue;
      const block = BLOCK.has(el.tagName);
      if (block) parts.push("\n");
      const shadow = (el as HTMLElement).shadowRoot;
      if (shadow) walk(shadow);
      walk(el);
      if (block) parts.push("\n");
    }
  };
  if (doc.body) walk(doc.body);
  const text = parts
    .join(" ")
    .replace(/[ \t\f\v\r]+/g, " ")
    .replace(/ *\n[\n ]*/g, "\n")
    .trim();
  return text.length > max ? { text: text.slice(0, max), truncated: true } : { text, truncated: false };
}

export function readPage(
  doc: Document,
  refs: Refs,
  maxChars: number,
  maxElements: number,
): { text: string; elements: Described[]; truncated?: true } {
  const { text, truncated } = pageText(doc, maxChars);
  const elements: Described[] = [];
  let more = false;
  for (const el of elementsOf(doc.body ?? doc.documentElement)) {
    if (!actionable(el) || !visible(el)) continue;
    if (elements.length >= maxElements) {
      more = true;
      break;
    }
    elements.push(describe(el, refs.of(el)));
  }
  return { text, elements, ...(truncated || more ? { truncated: true as const } : {}) };
}

export function inspect(doc: Document, refs: Refs, ref?: string): { element?: Described } {
  if (ref) {
    const el = refs.find(ref);
    if (!el || !visible(el)) refuse("no_element", "That element is not on the page now: read the page again.");
    return { element: describe(el, ref) };
  }
  const focused = doc.activeElement;
  if (!focused || focused === doc.body || !actionable(focused)) return {};
  return { element: describe(focused, refs.of(focused)) };
}

/** Holds a form the page would post while MIZAN works, unless the person was asked. */
export class Forms {
  /** On while MIZAN works in the tab (not when paused, stopped or idle). */
  holding = false;
  /** On during an action the person was asked about. */
  sending = false;
  held: Held[] = [];

  constructor(view: Window) {
    view.addEventListener(
      "submit",
      (event) => {
        if (!this.holding || this.sending) return;
        const form = event.target as HTMLFormElement;
        const submitter = (event as SubmitEvent).submitter as HTMLButtonElement | null;
        const method = (submitter?.getAttribute("formmethod") || form.method || "get").toLowerCase();
        if (method === "get" || method === "dialog") return;
        event.preventDefault();
        const action = submitter?.getAttribute("formaction") ? submitter.formAction : form.action;
        this.held.push({ method: method.toUpperCase(), url: String(action).slice(0, 300) });
      },
      true,
    );
  }
}

function setValue(el: Element, value: string): void {
  const doc = el.ownerDocument;
  const view = doc.defaultView as Window & typeof globalThis;
  (el as HTMLElement).focus();
  if (el.tagName === "SELECT") {
    const select = el as HTMLSelectElement;
    const wanted = clean(value).toLowerCase();
    const option = Array.from(select.options).find(
      (o) => o.value === value || clean(o.textContent).toLowerCase() === wanted,
    );
    if (!option) refuse("cannot_type", "That list has no such choice: read the page again.");
    select.value = option.value;
  } else if (el.tagName === "INPUT" || el.tagName === "TEXTAREA") {
    const input = el as HTMLInputElement;
    if (el.tagName === "INPUT" && !TEXT_INPUTS.has(input.type) && !["date", "time", "datetime-local", "month", "week", "color", "range"].includes(input.type)) {
      refuse("cannot_type", "That is not a field to type into; click it instead.");
    }
    if (input.readOnly) refuse("cannot_type", "That field cannot be typed into now.");
    // The prototype's setter, so frameworks that watch the value hear the change.
    const proto = el.tagName === "TEXTAREA" ? view.HTMLTextAreaElement.prototype : view.HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (setter) setter.call(el, value);
    else input.value = value;
  } else if (editable(el)) {
    const typed =
      typeof doc.execCommand === "function" &&
      (doc.getSelection()?.selectAllChildren(el), doc.execCommand("insertText", false, value));
    if (!typed) el.textContent = value;
  } else {
    refuse("cannot_type", "That is not a field to type into; click it instead.");
  }
  el.dispatchEvent(new view.InputEvent("input", { bubbles: true, composed: true, inputType: "insertText", data: value }));
  el.dispatchEvent(new view.Event("change", { bubbles: true }));
}

function clickOn(el: Element): void {
  const view = el.ownerDocument.defaultView as Window & typeof globalThis;
  (el as HTMLElement).scrollIntoView?.({ block: "center", inline: "center" });
  const init = { bubbles: true, cancelable: true, composed: true, button: 0 };
  if (typeof view.PointerEvent === "function") el.dispatchEvent(new view.PointerEvent("pointerdown", init));
  el.dispatchEvent(new view.MouseEvent("mousedown", init));
  (el as HTMLElement).focus?.();
  if (typeof view.PointerEvent === "function") el.dispatchEvent(new view.PointerEvent("pointerup", init));
  el.dispatchEvent(new view.MouseEvent("mouseup", init));
  if (typeof (el as HTMLElement).click === "function") (el as HTMLElement).click();
  else el.dispatchEvent(new view.MouseEvent("click", init));
}

const KEY_CODES: Record<Key, { key: string; code: string }> = {
  Enter: { key: "Enter", code: "Enter" },
  Tab: { key: "Tab", code: "Tab" },
  Escape: { key: "Escape", code: "Escape" },
  ArrowDown: { key: "ArrowDown", code: "ArrowDown" },
  ArrowUp: { key: "ArrowUp", code: "ArrowUp" },
  Space: { key: " ", code: "Space" },
  Backspace: { key: "Backspace", code: "Backspace" },
};

function tabbable(doc: Document): HTMLElement[] {
  return Array.from(
    doc.querySelectorAll<HTMLElement>(
      "a[href], button, input:not([type=hidden]), select, textarea, summary, [tabindex], [contenteditable]",
    ),
  ).filter((el) => !disabled(el) && el.tabIndex >= 0 && visible(el));
}

function textLike(el: Element): boolean {
  return (
    el.tagName === "TEXTAREA" ||
    (el.tagName === "INPUT" && TEXT_INPUTS.has((el as HTMLInputElement).type)) ||
    editable(el)
  );
}

/** A key, as a person would press it: the page hears the key first, and only if it
 * lets it through does the browser's own action follow (which a script cannot cause,
 * so it is done here: Enter submits a form field's form, Space presses a button). */
function pressOn(doc: Document, el: Element | null, key: Key): void {
  const view = doc.defaultView as Window & typeof globalThis;
  const target = (el ?? doc.activeElement ?? doc.body) as HTMLElement;
  if (el) (el as HTMLElement).focus?.();
  const init = { ...KEY_CODES[key], bubbles: true, cancelable: true, composed: true };
  const through = target.dispatchEvent(new view.KeyboardEvent("keydown", init));
  if (through) {
    if (key === "Enter") {
      const form = formOf(target);
      if (target.tagName === "INPUT" && textLike(target) && form) form.requestSubmit();
      else if (target.tagName === "TEXTAREA") setValue(target, `${(target as HTMLTextAreaElement).value}\n`);
      else if (["A", "BUTTON", "SUMMARY"].includes(target.tagName)) clickOn(target);
    } else if (key === "Space") {
      if (textLike(target)) setValue(target, `${(target as HTMLInputElement).value ?? ""} `);
      else clickOn(target);
    } else if (key === "Backspace" && textLike(target) && target.tagName !== "DIV") {
      setValue(target, String((target as HTMLInputElement).value ?? "").slice(0, -1));
    } else if (key === "Tab") {
      const order = tabbable(doc);
      const next = order[order.indexOf(target) + 1] ?? order[0];
      next?.focus();
    }
  }
  target.dispatchEvent(new view.KeyboardEvent("keyup", init));
}

/** One request from the background: what MIZAN reads, or one action. */
export function perform(
  doc: Document,
  refs: Refs,
  forms: Forms,
  request: PageRequest,
): Record<string, unknown> {
  if (request.do === "inspect") return inspect(doc, refs, request.ref);
  if (request.do === "read") {
    // What the page tried to post since the last step is said once, here.
    const page: Record<string, unknown> = readPage(doc, refs, request.max_chars, request.max_elements);
    if (forms.held.length) page.held = forms.held;
    forms.held = [];
    return page;
  }
  let el: Element | null = null;
  if (request.ref) {
    el = refs.find(request.ref);
    if (!el || !visible(el)) refuse("no_element", "That element is not on the page now: read the page again.");
  } else if (request.action !== "press") {
    refuse("no_element", "Name the element by its ref from the last read.");
  } else if (request.kind) {
    // A key with no ref goes to the focused element: the one MIZAN checked, still.
    const focused = doc.activeElement;
    if (!focused || focused === doc.body || !actionable(focused)) refuse("changed", CHANGED);
    el = focused;
  }
  if (el) {
    const now = describe(el, request.ref ?? "");
    if (request.label !== undefined && !sameLabel(now.label, request.label)) refuse("changed", CHANGED);
    // What MIZAN decided on, compared with the element now: a link whose address,
    // window, download, ping, script, role or form changed since is not clicked; the
    // server looks again and asks if it is no longer a plain link.
    if (request.kind && !sameKind(request.kind, now)) refuse("changed", CHANGED);
    if (request.action === "fill" && (now.password || now.file)) {
      refuse(
        "secure_field",
        now.password
          ? "That is a password field: MIZAN never types into one. Ask the person to type it."
          : "That is a file field: the person picks files themselves.",
      );
    }
  }
  // What was held before this action is kept: the answer says it.
  forms.sending = request.send;
  try {
    if (request.action === "fill") setValue(el as Element, request.value ?? "");
    else if (request.action === "click") clickOn(el as Element);
    else pressOn(doc, el, request.key ?? "Enter");
  } finally {
    forms.sending = false;
  }
  const held = forms.held;
  forms.held = [];
  return { held };
}

function quote(value: string): string {
  return `"${value.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
}

function unique(doc: Document, selector: string, el: Element): boolean {
  try {
    const all = doc.querySelectorAll(selector);
    return all.length === 1 && all[0] === el;
  } catch {
    return false;
  }
}

/** A CSS selector that finds this element again, for Record ("" when none fits in
 * 300 characters). Built from ids, names and labels, never from a value. */
export function selectorOf(el: Element): string {
  const doc = el.ownerDocument;
  const tag = el.tagName.toLowerCase();
  if (el.id && /^[A-Za-z][\w-]{0,80}$/.test(el.id) && unique(doc, `#${el.id}`, el)) return `#${el.id}`;
  for (const attr of ["name", "aria-label", "data-testid", "placeholder", "title", "href"]) {
    const value = el.getAttribute(attr);
    if (!value || value.length > 120) continue;
    const selector = `${tag}[${attr}=${quote(value)}]`;
    if (unique(doc, selector, el)) return selector;
  }
  const path: string[] = [];
  let node: Element | null = el;
  while (node && node !== doc.documentElement) {
    if (node.id && /^[A-Za-z][\w-]{0,80}$/.test(node.id) && unique(doc, `#${node.id}`, node)) {
      path.unshift(`#${node.id}`);
      break;
    }
    const name = node.tagName.toLowerCase();
    const parent: Element | null = node.parentElement;
    const same = parent ? Array.from(parent.children).filter((c) => c.tagName === node?.tagName) : [];
    path.unshift(same.length > 1 ? `${name}:nth-of-type(${same.indexOf(node) + 1})` : name);
    node = parent;
  }
  const selector = path.join(" > ");
  return selector.length <= 300 && unique(doc, selector, el) ? selector : "";
}
