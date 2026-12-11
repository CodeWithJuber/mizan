/**
 * The network hold on MIZAN's tab: while MIZAN works there, every request the tab
 * makes that is not a GET is held (blocked by a session rule) and noted, so a click
 * that looked plain and then sends something sends nothing. It stays on for the whole
 * time MIZAN works (the bar is showing), not only during an action: a page may send a
 * moment after the click it answers. It is lifted only during an action the person was
 * asked about, and goes when MIZAN stops working (idle, paused or stopped), but never
 * in the middle of an action the person was not asked about.
 *
 * What a session rule cannot hold: a WebSocket's messages once it is open, requests a
 * service worker makes on its own (they belong to no tab), and a GET that changes
 * something. That is why the server asks about every click that is not a plain link.
 */

import { type Held, Refusal } from "./protocol";
import type { Mode } from "./work";

/** The methods the session rule holds (GET, HEAD and OPTIONS go through). */
const HELD = new Set(["POST", "PUT", "PATCH", "DELETE", "CONNECT"]);
const PASSES = new Set(["GET", "HEAD", "OPTIONS"]);

export interface Request {
  tabId: number;
  method: string;
  url: string;
}

export class NetHold {
  private tabId: number | undefined;
  private working = false;
  /** Actions under way that the person was not asked about. */
  private plain = 0;
  /** Actions under way that the person was asked about. */
  private asked = 0;
  private applied: number | undefined;
  private chain: Promise<void> = Promise.resolve();
  private noted: Held[] = [];

  /** `apply(tab)` puts the rule on that tab (replacing any other); `apply(undefined)`
   * takes it off. `first` (clearing a rule left from before) runs before any change. */
  constructor(
    private readonly apply: (tab: number | undefined) => Promise<void>,
    first?: Promise<unknown>,
  ) {
    if (first) this.chain = first.then(
      () => undefined,
      () => undefined,
    );
  }

  /** The tab the hold is on now, if any. */
  on(): number | undefined {
    return this.applied;
  }

  /** MIZAN's tab (undefined once it is closed). */
  async tab(id: number | undefined): Promise<void> {
    this.tabId = id;
    await this.quietly();
  }

  /** Whether MIZAN is working: the hold follows it. */
  async mode(mode: Mode): Promise<void> {
    this.working = mode === "working";
    await this.quietly();
  }

  /** An action starts. One the person was not asked about must be held, so a hold the
   * browser will not set refuses it before the page is touched. */
  async begin(tab: number, send: boolean): Promise<void> {
    this.tabId = tab;
    if (send) this.asked += 1;
    else this.plain += 1;
    let failed = false;
    try {
      await this.sync();
    } catch {
      failed = true;
    }
    if (!send && (failed || this.applied !== tab)) {
      this.plain -= 1;
      await this.quietly();
      throw new Refusal(
        "failed",
        "This browser would not hold what the page sends, so MIZAN did not act. Try again, or ask the person to do it.",
      );
    }
  }

  /** An action ended (done or refused). */
  async end(send: boolean): Promise<void> {
    if (send) this.asked = Math.max(0, this.asked - 1);
    else this.plain = Math.max(0, this.plain - 1);
    await this.quietly();
  }

  /** A request MIZAN's tab made; kept only if the hold really held it. */
  note(request: Request): void {
    if (this.applied === undefined || request.tabId !== this.applied) return;
    const method = request.method.toUpperCase();
    if (PASSES.has(method)) return;
    const shown = HELD.has(method) ? method : method.slice(0, 10);
    const url = request.url.slice(0, 300);
    if (this.noted.length < 10 && !this.noted.some((h) => h.method === shown && h.url === url)) {
      this.noted.push({ method: shown, url });
    }
  }

  /** What was held since this was last asked; said once. */
  take(): Held[] {
    const held = this.noted;
    this.noted = [];
    return held;
  }

  private wanted(): number | undefined {
    if (this.tabId === undefined) return undefined;
    if (this.plain > 0) return this.tabId;
    if (this.asked > 0) return undefined;
    return this.working ? this.tabId : undefined;
  }

  /** Bring the rule in line with what is wanted, one change at a time. */
  private sync(): Promise<void> {
    const run = async () => {
      const want = this.wanted();
      if (want === this.applied) return;
      if (want === undefined) {
        // Nothing is noted as held once the rule is coming off.
        this.applied = undefined;
        await this.apply(undefined);
      } else {
        await this.apply(want);
        this.applied = want;
      }
    };
    const next = this.chain.then(run, run);
    this.chain = next.catch(() => undefined);
    return next;
  }

  private async quietly(): Promise<void> {
    try {
      await this.sync();
    } catch (error) {
      // An action checks the hold itself (begin); here a failed change is only said.
      console.warn("MIZAN: the hold on MIZAN's tab could not be changed", error);
    }
  }
}
