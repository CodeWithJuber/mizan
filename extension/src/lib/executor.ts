/**
 * One step from MIZAN, carried out in MIZAN's own tab. Every browser call goes through
 * `Env`, so the rules here are tested without a browser: only allowed sites, the act
 * refused when the tab moved since MIZAN checked it, what the page tries to send held
 * (for as long as MIZAN works in the tab, lib/hold.ts) unless the person was asked, what
 * was held said on the next step, and nothing of a page on another site sent back.
 */

import { parseStep, siteOf } from "./checks";
import { type Element, type Held, type Key, type Kind, LIMITS, refuse, type Step } from "./protocol";
import type { Work } from "./work";

export interface Tab {
  id: number;
  windowId: number;
  /** "" when the browser does not let the extension see it (no permission there). */
  url: string;
  title: string;
  active: boolean;
}

/** What the background asks the page script in MIZAN's tab. */
export type PageRequest =
  | { do: "inspect"; ref?: string }
  | { do: "read"; max_chars: number; max_elements: number }
  | {
      do: "act";
      action: "click" | "fill" | "press";
      ref?: string;
      value?: string;
      key?: Key;
      label?: string;
      /** What MIZAN decided the element is; the page script compares it with the live one. */
      kind?: Kind;
      send: boolean;
    };

export interface Env {
  /** The sites MIZAN may use now (listed and granted; never MIZAN's own server). */
  sites(): Promise<string[]>;
  /** MIZAN's own tab, if it is open. */
  tab(): Promise<Tab | null>;
  /** Open a link in MIZAN's own tab (making the tab if needed) and wait for the page. */
  open(url: string): Promise<Tab>;
  /** Wait a moment for the page in MIZAN's tab to settle, then say where it is. */
  settle(tab: Tab): Promise<Tab | null>;
  /** Ask the page script; a refusal from it is thrown as a `Refusal`. */
  page(tab: Tab, request: PageRequest): Promise<Record<string, unknown>>;
  /** The visible part of the tab, as a data: URL. */
  capture(tab: Tab): Promise<string>;
  bar(tab: Tab, state: "hidden" | "shown"): Promise<void>;
  /** An action the person was not asked about starts (on) or ends (off): every request
   * from the tab that is not a GET is held during it. A hold that cannot be set throws. */
  hold(tab: Tab, on: boolean): Promise<void>;
  /** An action the person was asked about starts (on) or ends (off): the hold, on while
   * MIZAN works in the tab, is lifted during it. */
  lift(tab: Tab, on: boolean): Promise<void>;
  /** The requests held since this was last asked (said once). */
  held(): Held[];
  sleep(ms: number): Promise<void>;
}

type Answer = Record<string, unknown>;

/** Whether a message to the page failed because no page script listened (so it may be
 * injected and asked again), not because the page went away while it answered. */
export function unreached(error: unknown): boolean {
  const words = error instanceof Error ? error.message : "";
  return /Receiving end does not exist|Could not establish connection/i.test(words);
}

/** The page went away while it answered. An action had already happened (a click that
 * navigated): it is done, and is never sent to the new page again. What it tried to
 * send was held by the network hold, which the executor adds. */
export function lostAnswer(request: PageRequest): Record<string, unknown> {
  if (request.do === "act") return { held: [] };
  refuse("changed", "The page changed while MIZAN read it: read the page again.");
}

async function onAllowedSite(env: Env): Promise<{ tab: Tab; site: string }> {
  const tab = await env.tab();
  if (!tab) refuse("no_tab", "MIZAN has no tab open in this browser yet: open a page first (goto).");
  const site = siteOf(tab.url);
  if (!site || !(await env.sites()).includes(site)) {
    refuse("not_allowed", "MIZAN's tab is not on a site allowed in the extension.");
  }
  return { tab, site };
}

function where(tab: Tab): Answer {
  return { url: tab.url, title: tab.title.slice(0, LIMITS.label) };
}

/** `answer` with what was held, when anything was. */
function withHeld(answer: Answer, ...lists: unknown[]): Answer {
  const held = heldList(...lists);
  return held.length ? { ...answer, held } : answer;
}

function heldList(...lists: unknown[]): Held[] {
  const seen = new Set<string>();
  const out: Held[] = [];
  for (const list of lists) {
    if (!Array.isArray(list)) continue;
    for (const item of list) {
      if (!item || typeof item !== "object") continue;
      const method = String((item as Held).method ?? "").toUpperCase().slice(0, 10);
      const url = String((item as Held).url ?? "").slice(0, 300);
      const key = `${method} ${url}`;
      if (!method || seen.has(key)) continue;
      seen.add(key);
      out.push({ method, url });
    }
  }
  return out.slice(0, 10);
}

async function goto(step: Step, env: Env): Promise<Answer> {
  const site = siteOf(step.url ?? "");
  if (!site || !(await env.sites()).includes(site)) {
    refuse("not_allowed", "That link is not on a site allowed in the extension.");
  }
  const tab = await env.open(step.url as string);
  const network = env.held();
  const landed = siteOf(tab.url);
  if (!landed || !(await env.sites()).includes(landed)) {
    // Neither the address nor the title of a page the person did not allow goes back.
    refuse("not_allowed", "The link led to a site that is not allowed in the extension.");
  }
  return withHeld(where(tab), network);
}

async function act(step: Step, env: Env, tab: Tab, site: string): Promise<Answer> {
  const expected = step.expect;
  if (!expected || expected.site !== site) {
    refuse("changed", `MIZAN's tab is now on ${site}, not the site MIZAN checked.`);
  }
  // Typing never lets the page send; a click or a key only when the person was asked.
  // Otherwise the hold is on during the action (and stays on while MIZAN works).
  const send = step.action !== "fill" && step.send === true;
  const request: PageRequest = {
    do: "act",
    action: step.action as "click" | "fill" | "press",
    send,
    ...(step.ref ? { ref: step.ref } : {}),
    ...(step.value !== undefined ? { value: step.value } : {}),
    ...(step.key ? { key: step.key } : {}),
    ...(expected.label !== undefined ? { label: expected.label } : {}),
    kind: expected.kind,
  };
  let done: Answer;
  let network: Held[] = [];
  if (send) await env.lift(tab, true);
  else await env.hold(tab, true);
  try {
    done = await env.page(tab, request);
    await env.settle(tab);
  } finally {
    network = env.held();
    if (send) await env.lift(tab, false);
    else await env.hold(tab, false);
  }
  const after = (await env.tab()) ?? tab;
  const landed = siteOf(after.url);
  const allowed = landed && (await env.sites()).includes(landed);
  return {
    ...(allowed ? where(after) : { url: "", title: "" }),
    held: heldList(done.held, network),
  };
}

/** Carry out one step, or throw a `Refusal` whose `wire` text MIZAN reads. */
export async function execute(raw: unknown, env: Env, work: Work): Promise<Answer> {
  const step = parseStep(raw);
  await work.admit(step.action);
  try {
    if (step.action === "goto") return await goto(step, env);
    const { tab, site } = await onAllowedSite(env);
    switch (step.action) {
      case "inspect": {
        const found = await env.page(tab, { do: "inspect", ...(step.ref ? { ref: step.ref } : {}) });
        return { ...where(tab), ...(found.element ? { element: found.element as Element } : {}) };
      }
      case "read": {
        const found = await env.page(tab, {
          do: "read",
          max_chars: step.max_chars ?? LIMITS.text,
          max_elements: step.max_elements ?? LIMITS.elements,
        });
        return withHeld(
          {
            ...where(tab),
            text: String(found.text ?? ""),
            elements: Array.isArray(found.elements) ? found.elements : [],
            ...(found.truncated === true ? { truncated: true } : {}),
          },
          found.held,
          env.held(),
        );
      }
      case "screenshot": {
        if (!tab.active) {
          refuse("hidden", "MIZAN's tab is not the one showing in its window; ask the person to look at it.");
        }
        await env.bar(tab, "hidden");
        let shot: string;
        try {
          shot = await env.capture(tab);
        } catch {
          // Chromium and Firefox give an extension a picture only with access to every
          // site (never asked for) or after the person pressed its button on that tab.
          refuse(
            "no_picture",
            "This browser lets MIZAN take a picture of a page only after the person presses the MIZAN button on that tab. Read the page instead, or ask them to press it once.",
          );
        } finally {
          await env.bar(tab, "shown");
        }
        const comma = shot.indexOf(",");
        return { url: tab.url, image: shot.slice(comma + 1), media_type: "image/jpeg" };
      }
      case "wait": {
        await env.sleep(step.ms ?? 1000);
        const after = (await env.settle(tab)) ?? tab;
        const landed = siteOf(after.url);
        const network = env.held();
        if (!landed || !(await env.sites()).includes(landed)) {
          refuse("not_allowed", "MIZAN's tab moved to a site that is not allowed in the extension.");
        }
        return withHeld(where(after), network);
      }
      default:
        return await act(step, env, tab, site);
    }
  } finally {
    work.done();
  }
}
