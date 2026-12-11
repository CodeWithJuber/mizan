/**
 * Whether MIZAN is working in its tab, and the person's two controls: **Stop** (every
 * step is refused until they let MIZAN go on, or until MIZAN has not asked for two
 * minutes) and the pause that comes when they type or click in MIZAN's tab (the next
 * step waits for **Continue**, then is refused so the model asks them).
 */

import { type Action, refuse } from "./protocol";

export type Mode = "idle" | "working" | "paused" | "stopped";

export const IDLE_AFTER_MS = 30_000;
export const PAUSE_WAIT_MS = 90_000;
/** MIZAN's own look before an action is waited on for 15 s by the server. */
export const INSPECT_WAIT_MS = 10_000;
export const STOP_FORGET_MS = 120_000;

const MODES: readonly Mode[] = ["idle", "working", "paused", "stopped"];

/** What the next service worker needs if the browser restarts this one: the mode and
 * when it was last true (a step admitted or finished, Stop, a pause). */
export interface Saved {
  mode: Mode;
  at: number;
}

export class Work {
  mode: Mode = "idle";
  private lastAsked = 0;
  private idleTimer: ReturnType<typeof setTimeout> | undefined;
  private resumed: (() => void) | undefined;

  /** `keep` is told the mode at every change and every step (background.ts keeps it in
   * session storage), so a restarted worker holds MIZAN's tab again and keeps a Stop. */
  constructor(
    private readonly show: (mode: Mode) => void,
    private readonly keep: (saved: Saved) => void = () => undefined,
  ) {}

  private set(mode: Mode): void {
    if (this.mode === mode) return;
    this.mode = mode;
    this.show(mode);
  }

  private note(): void {
    this.keep({ mode: this.mode, at: Date.now() });
  }

  /** A new worker picks up what the old one kept, only while it has decided nothing
   * itself: working until the bar would have gone, a pause or a Stop until a Stop would
   * have been forgotten. Anything unreadable, or from the future, starts idle. */
  restore(saved: unknown): void {
    if (this.mode !== "idle" || typeof saved !== "object" || saved === null) return;
    const { mode, at } = saved as Partial<Record<keyof Saved, unknown>>;
    if (typeof mode !== "string" || !MODES.includes(mode as Mode)) return;
    if (typeof at !== "number" || !Number.isFinite(at)) return;
    const age = Date.now() - at;
    if (age < 0) return;
    if (mode === "working" && age < IDLE_AFTER_MS) {
      this.set("working");
      this.idleTimer = setTimeout(() => {
        if (this.mode === "working") this.set("idle");
      }, IDLE_AFTER_MS - age);
    } else if ((mode === "stopped" || mode === "paused") && age <= STOP_FORGET_MS) {
      this.lastAsked = at;
      this.set(mode);
    }
  }

  /** Let one step in, or refuse it (stopped, or paused with no Continue in time). */
  async admit(action: Action): Promise<void> {
    clearTimeout(this.idleTimer);
    const now = Date.now();
    if (this.mode === "stopped" && now - this.lastAsked > STOP_FORGET_MS) this.set("idle");
    this.lastAsked = now;
    if (this.mode === "stopped") {
      refuse(
        "stopped",
        "The person pressed Stop in their browser. Do not use it again in this answer; ask them first.",
      );
    }
    if (this.mode === "paused") {
      const limit = action === "inspect" ? INSPECT_WAIT_MS : PAUSE_WAIT_MS;
      const resumed = new Promise<boolean>((resolve) => {
        this.resumed = () => resolve(true);
      });
      let timer: ReturnType<typeof setTimeout> | undefined;
      const late = new Promise<boolean>((resolve) => {
        timer = setTimeout(() => resolve(false), limit);
      });
      const went = await Promise.race([resumed, late]);
      clearTimeout(timer);
      this.resumed = undefined;
      if (!went) {
        refuse(
          "paused",
          "The person is using the page and has not pressed Continue. Ask them before going on.",
        );
      }
    }
    this.set("working");
    this.note();
  }

  /** A step finished: the bar stays while more may come, then goes. */
  done(): void {
    clearTimeout(this.idleTimer);
    if (this.mode !== "working") return;
    this.note();
    this.idleTimer = setTimeout(() => {
      if (this.mode === "working") this.set("idle");
    }, IDLE_AFTER_MS);
  }

  /** The person pressed Stop. */
  stop(): void {
    clearTimeout(this.idleTimer);
    this.lastAsked = Date.now();
    this.set("stopped");
    this.note();
  }

  /** The person typed or clicked in MIZAN's tab while it worked. */
  person(): void {
    if (this.mode !== "working") return;
    clearTimeout(this.idleTimer);
    this.set("paused");
    this.note();
  }

  /** The person pressed Continue (after a pause or a Stop). */
  resume(): void {
    if (this.mode !== "paused" && this.mode !== "stopped") return;
    const waiting = this.resumed;
    this.set("working");
    if (waiting) waiting();
    else this.done();
  }
}
