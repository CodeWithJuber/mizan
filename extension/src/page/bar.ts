/**
 * The bar MIZAN shows at the bottom of its tab while it works, with **Stop** (and
 * **Continue** after a pause). It lives in a closed shadow root, so the page can neither
 * read nor restyle it, and only a person's own click counts (a page's script cannot
 * press Continue for them: its events are not trusted).
 */

export type BarMode = "idle" | "working" | "paused" | "stopped" | "recording";

export interface BarActions {
  stop(): void;
  go(): void;
  finish(): void;
}

const STYLE = `
:host { all: initial; position: fixed; left: 0; right: 0; bottom: 0; z-index: 2147483647; }
.bar { box-sizing: border-box; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px;
  padding: 8px 16px; min-height: 48px; background: oklch(0.195 0 0); color: oklch(0.95 0 0);
  border-top: 2px solid oklch(0.79 0.13 86); font: 14px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif; }
.name { color: oklch(0.83 0.12 88); font-weight: 600; }
.words { flex: 1 1 12rem; }
.buttons { display: flex; gap: 8px; margin-left: auto; }
button { font: inherit; font-weight: 500; min-height: 32px; min-width: 72px; padding: 4px 14px;
  border-radius: 8px; cursor: pointer; }
button[hidden] { display: none; }
.stop { background: transparent; color: oklch(0.78 0.15 22); border: 1px solid oklch(0.78 0.15 22); }
.go { background: oklch(0.79 0.13 86); color: oklch(0.2 0.035 75); border: 1px solid oklch(0.79 0.13 86); }
button:focus-visible { outline: 2px solid oklch(0.83 0.12 88); outline-offset: 2px; }
`;

const WORDS: Record<Exclude<BarMode, "idle">, string> = {
  working: "is working in this tab.",
  paused: "paused because you are using this page. Press Continue when it may go on.",
  stopped: "stopped. It will not use this tab until you let it continue.",
  recording: "is recording what you do here. What you type is never recorded.",
};

export class Bar {
  readonly host: HTMLElement;
  mode: BarMode = "idle";
  private tucked = false;
  private readonly words: HTMLElement;
  private readonly stopButton: HTMLButtonElement;
  private readonly goButton: HTMLButtonElement;
  private readonly finishButton: HTMLButtonElement;

  constructor(
    private readonly doc: Document,
    actions: BarActions,
  ) {
    this.host = doc.createElement("mizan-bar");
    const root = this.host.attachShadow({ mode: "closed" });
    const style = doc.createElement("style");
    style.textContent = STYLE;
    const bar = doc.createElement("div");
    bar.className = "bar";
    bar.setAttribute("role", "region");
    bar.setAttribute("aria-label", "MIZAN");
    const status = doc.createElement("div");
    status.className = "words";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    const name = doc.createElement("span");
    name.className = "name";
    name.textContent = "MIZAN ";
    this.words = doc.createElement("span");
    status.append(name, this.words);
    const buttons = doc.createElement("div");
    buttons.className = "buttons";
    const make = (cls: string, text: string, act: () => void) => {
      const button = doc.createElement("button");
      button.type = "button";
      button.className = cls;
      button.textContent = text;
      button.addEventListener("click", (event) => {
        if (event.isTrusted) act();
      });
      return button;
    };
    this.stopButton = make("stop", "Stop", () => actions.stop());
    this.finishButton = make("go", "Finish recording", () => actions.finish());
    this.goButton = make("go", "Continue", () => actions.go());
    buttons.append(this.stopButton, this.finishButton, this.goButton);
    bar.append(status, buttons);
    root.append(style, bar);
  }

  /** Whether an event happened on the bar (not the person using the page). */
  owns(event: Event): boolean {
    return event.composedPath().includes(this.host);
  }

  show(mode: BarMode): void {
    this.mode = mode;
    this.render();
  }

  /** Out of sight for a moment (while a screenshot is taken), then back. */
  tuck(hidden: boolean): void {
    this.tucked = hidden;
    this.render();
  }

  private render(): void {
    if (this.mode === "idle" || this.tucked) {
      this.host.remove();
      return;
    }
    this.words.textContent = WORDS[this.mode];
    this.stopButton.hidden = this.mode !== "working" && this.mode !== "paused";
    this.goButton.hidden = this.mode !== "paused" && this.mode !== "stopped";
    this.goButton.textContent = this.mode === "stopped" ? "Let MIZAN continue" : "Continue";
    this.finishButton.hidden = this.mode !== "recording";
    if (!this.host.isConnected) this.doc.documentElement.append(this.host);
  }
}
