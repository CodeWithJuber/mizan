import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Refusal } from "../src/lib/protocol";
import { type Mode, Work } from "../src/lib/work";

async function refused(promise: Promise<unknown>): Promise<Refusal> {
  try {
    await promise;
  } catch (error) {
    if (error instanceof Refusal) return error;
    throw error;
  }
  throw new Error("expected a refusal");
}

describe("Work: Stop and pause", () => {
  let shown: Mode[];
  let work: Work;

  beforeEach(() => {
    vi.useFakeTimers();
    shown = [];
    work = new Work((mode) => shown.push(mode));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows the working bar while steps come and hides it once they stop", async () => {
    await work.admit("read");
    work.done();
    expect(shown).toEqual(["working"]);
    await vi.advanceTimersByTimeAsync(29_000);
    expect(work.mode).toBe("working");
    await vi.advanceTimersByTimeAsync(2_000);
    expect(work.mode).toBe("idle");
    expect(shown).toEqual(["working", "idle"]);
  });

  it("refuses every step after Stop, until the person lets it go on", async () => {
    await work.admit("read");
    work.done();
    work.stop();
    expect(work.mode).toBe("stopped");
    const first = await refused(work.admit("click"));
    expect(first.code).toBe("stopped");
    expect(first.wire).toMatch(/^stopped: .*Stop/);
    // Steps keep coming: still stopped, even long after Stop was pressed.
    await vi.advanceTimersByTimeAsync(100_000);
    expect((await refused(work.admit("read"))).code).toBe("stopped");
    work.resume();
    await work.admit("read");
    expect(work.mode).toBe("working");
  });

  it("forgets a Stop two minutes after MIZAN stopped asking", async () => {
    await work.admit("read");
    work.done();
    work.stop();
    await vi.advanceTimersByTimeAsync(121_000);
    await work.admit("read");
    expect(work.mode).toBe("working");
  });

  it("pauses when the person uses the page, and the next step waits for Continue", async () => {
    await work.admit("read");
    work.done();
    work.person();
    expect(work.mode).toBe("paused");
    let admitted = false;
    const next = work.admit("click").then(() => {
      admitted = true;
    });
    await vi.advanceTimersByTimeAsync(30_000);
    expect(admitted).toBe(false);
    work.resume();
    await next;
    expect(admitted).toBe(true);
    expect(work.mode).toBe("working");
  });

  it("refuses the step when Continue does not come within 90 seconds", async () => {
    await work.admit("read");
    work.done();
    work.person();
    const next = refused(work.admit("click"));
    await vi.advanceTimersByTimeAsync(91_000);
    const refusal = await next;
    expect(refusal.code).toBe("paused");
    expect(refusal.wire).toMatch(/Continue/);
    expect(work.mode).toBe("paused");
  });

  it("waits only briefly for MIZAN's own look before an action (the server waits 15 s)", async () => {
    await work.admit("read");
    work.done();
    work.person();
    const next = refused(work.admit("inspect"));
    await vi.advanceTimersByTimeAsync(10_500);
    expect((await next).code).toBe("paused");
  });

  it("ignores the person's use of the page when MIZAN is not working", () => {
    work.person();
    expect(work.mode).toBe("idle");
    expect(shown).toEqual([]);
  });
});
