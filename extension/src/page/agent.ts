/**
 * The page script: injected only into MIZAN's own tab (on a site the person allowed)
 * and into a tab the person records in. It answers the background's requests, shows
 * the working bar, pauses MIZAN when the person uses the page, and, while recording,
 * notes where they click and type (never what they type).
 */

import { ext } from "../lib/api";
import type { PageRequest } from "../lib/executor";
import { Refusal } from "../lib/protocol";
import { Bar, type BarMode } from "./bar";
import { actionableFrom, describe, Forms, labelOf, perform, Refs, selectorOf } from "./dom";

const RECORDED_KEYS = new Set(["Enter", "Escape", "ArrowDown", "ArrowUp"]);
const SETTLE_MS = 300;

type Message =
  | { mizan: "step"; request: PageRequest }
  | { mizan: "mode"; mode: BarMode }
  | { mizan: "bar"; state: "hidden" | "shown" }
  | { mizan: "record"; on: boolean };

function tell(message: Record<string, unknown>): void {
  try {
    ext.runtime.sendMessage(message).catch(() => undefined);
  } catch {
    // The extension was reloaded: this old page script has no one to tell.
  }
}

function install(): void {
  const refs = new Refs();
  const forms = new Forms(window);
  let mode: BarMode = "idle";
  let recording = false;
  const bar = new Bar(document, {
    stop: () => tell({ mizan: "stop" }),
    go: () => tell({ mizan: "continue" }),
    finish: () => tell({ mizan: "record-done" }),
  });
  const show = () => bar.show(recording && mode === "idle" ? "recording" : mode);

  // The person typing or clicking in MIZAN's tab while it works pauses it.
  const person = (event: Event) => {
    if (!event.isTrusted || bar.owns(event)) return;
    if (mode === "working") tell({ mizan: "person" });
  };
  window.addEventListener("pointerdown", person, true);
  window.addEventListener("keydown", person, true);

  window.addEventListener(
    "click",
    (event) => {
      if (!recording || !event.isTrusted || bar.owns(event)) return;
      const el = actionableFrom(event);
      if (!el) return;
      const found = describe(el, "");
      if (found.password || found.file) return;
      tell({ mizan: "recorded", seen: { kind: "click", selector: selectorOf(el), label: labelOf(el) } });
    },
    true,
  );
  window.addEventListener(
    "change",
    (event) => {
      if (!recording || !event.isTrusted) return;
      const el = actionableFrom(event);
      if (!el) return;
      const found = describe(el, "");
      // A password or a file is never part of a recording; a field's value never is.
      if (found.password || found.file || found.role === "checkbox" || found.role === "radio") return;
      tell({ mizan: "recorded", seen: { kind: "fill", selector: selectorOf(el), label: labelOf(el) } });
    },
    true,
  );
  window.addEventListener(
    "keydown",
    (event) => {
      if (!recording || !event.isTrusted || bar.owns(event)) return;
      if (event.ctrlKey || event.metaKey || event.altKey || !RECORDED_KEYS.has(event.key)) return;
      tell({ mizan: "recorded", seen: { kind: "press", key: event.key } });
    },
    true,
  );

  ext.runtime.onMessage.addListener((raw: unknown, sender, respond) => {
    if (sender.id !== ext.runtime.id || !raw || typeof raw !== "object") return false;
    const message = raw as Message;
    if (message.mizan === "mode") {
      mode = message.mode;
      forms.holding = mode === "working";
      show();
      respond({ ok: true });
      return false;
    }
    if (message.mizan === "bar") {
      bar.tuck(message.state === "hidden");
      // Let the page paint without the bar before the picture is taken.
      requestAnimationFrame(() => setTimeout(() => respond({ ok: true }), 50));
      return true;
    }
    if (message.mizan === "record") {
      recording = message.on;
      show();
      respond({ ok: true });
      return false;
    }
    if (message.mizan !== "step") return false;
    void (async () => {
      try {
        const result = perform(document, refs, forms, message.request);
        if (message.request.do === "act") {
          // A page may submit a moment after the click: held too, unless the person
          // was asked about this action (then its late submit goes, as theirs would).
          forms.sending = message.request.send;
          try {
            await new Promise((resolve) => setTimeout(resolve, SETTLE_MS));
          } finally {
            forms.sending = false;
          }
          result.held = [...(result.held as unknown[]), ...forms.held];
          forms.held = [];
        }
        respond({ ok: true, result });
      } catch (error) {
        if (error instanceof Refusal) respond({ ok: false, code: error.code, words: error.message });
        else respond({ ok: false, code: "failed", words: "The page did not let MIZAN do this step." });
      }
    })();
    return true;
  });
}

const scope = globalThis as unknown as { __mizanAgent?: boolean };
if (!scope.__mizanAgent) {
  scope.__mizanAgent = true;
  install();
}
