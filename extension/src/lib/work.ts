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

export class Work {
  mode: Mode = "idle";
  private lastAsked = 0;
  private idleTimer: ReturnType<typeof setTimeout> | undefined;
  private resumed: (() => void) | undefined;

  constructor(private readonly show: (mode: Mode) => void) {}

  private set(mode: Mode): void {
    if (this.mode === mode) return;
    this.mode = mode;
    this.show(mode);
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
  }

  /** A step finished: the bar stays while more may come, then goes. */
  done(): void {
    clearTimeout(this.idleTimer);
    if (this.mode !== "working") return;
    this.idleTimer = setTimeout(() => {
      if (this.mode === "working") this.set("idle");
    }, IDLE_AFTER_MS);
  }

  /** The person pressed Stop. */
  stop(): void {
    clearTimeout(this.idleTimer);
    this.lastAsked = Date.now();
    this.set("stopped");
  }

  /** The person typed or clicked in MIZAN's tab while it worked. */
  person(): void {
    if (this.mode !== "working") return;
    clearTimeout(this.idleTimer);
    this.set("paused");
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
