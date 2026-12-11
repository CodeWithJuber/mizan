import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type Env, execute, type PageRequest, type Tab } from "../src/lib/executor";
import { NetHold } from "../src/lib/hold";
import { Refusal } from "../src/lib/protocol";
import { IDLE_AFTER_MS, Work } from "../src/lib/work";

const SHOP = "shop.example.org";
const TAB = 7;

/** The background's wiring of the executor to the hold (background.ts `env`). */
function envWith(hold: NetHold, during: (req: PageRequest) => Record<string, unknown>): Env {
  const tab: Tab = { id: TAB, windowId: 1, url: `https://${SHOP}/cart`, title: "Cart", active: true };
  return {
    sites: async () => [SHOP],
    tab: async () => tab,
    open: async () => tab,
    settle: async () => tab,
    page: async (_tab, req) => during(req),
    capture: async () => "data:image/jpeg;base64,QUJD",
    bar: async () => undefined,
    hold: (t, on) => (on ? hold.begin(t.id, false) : hold.end(false)),
    lift: (t, on) => (on ? hold.begin(t.id, true) : hold.end(true)),
    held: () => hold.take(),
    sleep: async () => undefined,
  };
}

const ORDERS = { tag: "a", role: "link", href: `https://${SHOP}/orders`, flags: [], plain: true };
const link = { action: "click", ref: "e10", expect: { site: SHOP, label: "Your orders", kind: ORDERS }, send: false };
const POSTED = { tabId: TAB, method: "POST", url: `https://${SHOP}/api/later` };

describe("the hold on what MIZAN's tab sends", () => {
  let rules: (number | undefined)[];
  let hold: NetHold;
  let work: Work;

  beforeEach(() => {
    vi.useFakeTimers();
    rules = [];
    hold = new NetHold(async (tab) => {
      rules.push(tab);
    });
    work = new Work((mode) => void hold.mode(mode));
    hold.tab(TAB);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("stays on for the whole time MIZAN works, not a second after a link click", async () => {
    const env = envWith(hold, () => ({ held: [] }));
    await execute(link, env, work);
    expect(hold.on()).toBe(TAB);
    await vi.advanceTimersByTimeAsync(10_000);
    // Ten seconds on, a request the click set off is still held and said on the next read.
    expect(hold.on()).toBe(TAB);
    hold.note(POSTED);
    const read = await execute({ action: "read" }, envWith(hold, () => ({ text: "", elements: [] })), work);
    expect(read.held).toEqual([{ method: "POST", url: `https://${SHOP}/api/later` }]);
    // Once MIZAN has stopped working (the bar goes), the person is in charge again.
    await vi.advanceTimersByTimeAsync(IDLE_AFTER_MS + 1);
    expect(work.mode).toBe("idle");
    expect(hold.on()).toBeUndefined();
    expect(rules.at(-1)).toBeUndefined();
  });

  it("is lifted only during an action the person was asked about, then held again", async () => {
    let during: number | undefined = -1;
    const env = envWith(hold, () => {
      during = hold.on();
      return { held: [] };
    });
    await execute({ ...link, send: true }, env, work);
    expect(during).toBeUndefined();
    expect(hold.on()).toBe(TAB);
  });

  it("drops when the person pauses or stops MIZAN, but never in the middle of an action", async () => {
    let release: () => void = () => undefined;
    const env = envWith(hold, () => {
      work.stop(); // Stop pressed while the click is under way
      return { held: [] };
    });
    env.settle = async (tab) => {
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      return tab;
    };
    const acting = execute(link, env, work);
    await vi.advanceTimersByTimeAsync(0);
    expect(work.mode).toBe("stopped");
    expect(hold.on()).toBe(TAB); // what the click tries to send stays held
    release();
    await acting;
    expect(hold.on()).toBeUndefined();
    work.resume();
    await vi.advanceTimersByTimeAsync(0);
    expect(hold.on()).toBe(TAB);
    work.person();
    await vi.advanceTimersByTimeAsync(0);
    expect(hold.on()).toBeUndefined();
  });

  it("notes only what it really held, in MIZAN's tab", async () => {
    hold.note(POSTED); // idle: nothing is held, so nothing is said
    await execute(link, envWith(hold, () => ({ held: [] })), work);
    hold.note({ ...POSTED, tabId: 99 });
    hold.note({ ...POSTED, method: "GET" });
    hold.note(POSTED);
    hold.note(POSTED);
    expect(hold.take()).toEqual([{ method: "POST", url: `https://${SHOP}/api/later` }]);
    expect(hold.take()).toEqual([]);
  });

  it("refuses the action when the browser would not set the hold", async () => {
    const broken = new NetHold(async (tab) => {
      if (tab !== undefined) throw new Error("rule refused");
    });
    broken.tab(TAB);
    const clicked = vi.fn(() => ({ held: [] }));
    let error: unknown;
    try {
      await execute(link, envWith(broken, clicked), new Work(() => undefined));
    } catch (caught) {
      error = caught;
    }
    expect(error).toBeInstanceOf(Refusal);
    expect((error as Refusal).code).toBe("failed");
    expect(clicked).not.toHaveBeenCalled();
  });

  it("forgets MIZAN's tab when it closes", async () => {
    await execute(link, envWith(hold, () => ({ held: [] })), work);
    hold.tab(undefined);
    await vi.advanceTimersByTimeAsync(0);
    expect(hold.on()).toBeUndefined();
  });

  it("is put back on MIZAN's tab when the browser restarts the worker while MIZAN works", async () => {
    let saved: unknown;
    const old = new Work(
      () => undefined,
      (kept) => {
        saved = kept;
      },
    );
    await execute(link, envWith(hold, () => ({ held: [] })), old);
    await vi.advanceTimersByTimeAsync(5_000);
    // The new worker clears the rule left from before (background.ts), finds MIZAN's tab
    // and the kept mode, and holds again until the working bar would have gone.
    const order: string[] = [];
    const restarted = new NetHold(
      async (tab) => {
        order.push(tab === undefined ? "off" : `on ${tab}`);
      },
      Promise.resolve().then(() => order.push("cleared")),
    );
    const again = new Work((mode) => void restarted.mode(mode));
    await restarted.tab(TAB);
    again.restore(saved);
    await vi.advanceTimersByTimeAsync(0);
    expect(order).toEqual(["cleared", `on ${TAB}`]);
    expect(restarted.on()).toBe(TAB);
    await vi.advanceTimersByTimeAsync(IDLE_AFTER_MS - 5_000 + 1);
    expect(again.mode).toBe("idle");
    expect(restarted.on()).toBeUndefined();
  });
});
