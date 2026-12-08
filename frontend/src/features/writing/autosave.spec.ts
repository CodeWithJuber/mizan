import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Autosave, SAVE_DELAY, statusWords, type Draft, type Saved, type SaveState } from "./autosave";

const start: Saved = { title: "Notes", markdown: "First line", updated: "2026-12-08T10:00:00.000000+00:00" };

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((ok, fail) => {
    resolve = ok;
    reject = fail;
  });
  return { promise, resolve, reject };
}

class Conflict extends Error {
  constructor(readonly updated: string) {
    super("edited elsewhere");
  }
}

function setup() {
  const states: SaveState[] = [];
  const calls: { draft: Draft; expected: string }[] = [];
  let next = 1;
  let reply: ((draft: Draft) => Promise<Saved>) | null = null;
  const save = vi.fn((draft: Draft, expected: string) => {
    calls.push({ draft, expected });
    if (reply) return reply(draft);
    return Promise.resolve({ ...draft, updated: `v${next++}` });
  });
  const autosave = new Autosave(start, {
    save,
    failure: (error) =>
      error instanceof Conflict
        ? { conflict: true, message: error.message, updated: error.updated }
        : { conflict: false, message: error instanceof Error ? error.message : "network error" },
    onState: (state) => states.push(state),
  });
  return { autosave, save, calls, states, setReply: (fn: typeof reply) => (reply = fn) };
}

describe("Autosave", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("waits 1.5 s after the last change, then saves once with If-Match", async () => {
    const { autosave, save, calls } = setup();
    autosave.edit({ title: "Notes", markdown: "First line and" });
    await vi.advanceTimersByTimeAsync(SAVE_DELAY - 100);
    autosave.edit({ title: "Notes", markdown: "First line and more" });
    expect(autosave.current.status).toBe("pending");
    await vi.advanceTimersByTimeAsync(SAVE_DELAY - 1);
    expect(save).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(calls).toEqual([{ draft: { title: "Notes", markdown: "First line and more" }, expected: start.updated }]);
    expect(autosave.current.status).toBe("saved");
    expect(autosave.version).toBe("v1");
  });

  it("does not save a change that was undone", async () => {
    const { autosave, save } = setup();
    autosave.edit({ title: "Notes", markdown: "First line!" });
    autosave.edit({ title: "Notes", markdown: "First line" });
    expect(autosave.current.status).toBe("saved");
    await vi.advanceTimersByTimeAsync(SAVE_DELAY * 2);
    expect(save).not.toHaveBeenCalled();
  });

  it("sends words typed during a save right after it, with the new version", async () => {
    const { autosave, calls, setReply } = setup();
    const first = deferred<Saved>();
    setReply(() => first.promise);
    autosave.edit({ title: "Notes", markdown: "one" });
    await vi.advanceTimersByTimeAsync(SAVE_DELAY);
    expect(autosave.current.status).toBe("saving");
    autosave.edit({ title: "Notes", markdown: "one two" });
    await vi.advanceTimersByTimeAsync(SAVE_DELAY); // its timer fires while the first is out
    expect(calls).toHaveLength(1);
    setReply(null);
    first.resolve({ title: "Notes", markdown: "one", updated: "v-first" });
    await vi.advanceTimersByTimeAsync(0);
    expect(calls).toHaveLength(2);
    expect(calls[1]).toEqual({ draft: { title: "Notes", markdown: "one two" }, expected: "v-first" });
    expect(autosave.current.status).toBe("saved");
  });

  it("stops on a conflict until the person chooses, and keeps their words", async () => {
    const { autosave, calls, setReply, states } = setup();
    setReply(() => Promise.reject(new Conflict("v-theirs")));
    autosave.edit({ title: "Notes", markdown: "mine" });
    await vi.advanceTimersByTimeAsync(SAVE_DELAY);
    expect(autosave.current).toEqual({ status: "conflict", theirs: "v-theirs" });
    expect(statusWords(autosave.current)).toBe("Edited elsewhere: reload or keep yours");

    autosave.edit({ title: "Notes", markdown: "mine, still typing" });
    await vi.advanceTimersByTimeAsync(SAVE_DELAY * 3);
    await autosave.flush();
    expect(calls).toHaveLength(1); // nothing sent while it waits

    setReply(null);
    await autosave.keepMine();
    expect(calls[1]).toEqual({ draft: { title: "Notes", markdown: "mine, still typing" }, expected: "v-theirs" });
    expect(autosave.current.status).toBe("saved");
    expect(states.map((s) => s.status)).toContain("conflict");
  });

  it("reloading takes the newer text and has nothing left to save", async () => {
    const { autosave, save, setReply } = setup();
    setReply(() => Promise.reject(new Conflict("v-theirs")));
    autosave.edit({ title: "Notes", markdown: "mine" });
    await vi.advanceTimersByTimeAsync(SAVE_DELAY);
    autosave.rebase({ title: "Notes", markdown: "theirs", updated: "v-theirs" });
    expect(autosave.current.status).toBe("saved");
    expect(autosave.version).toBe("v-theirs");
    await autosave.flush();
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("an error is shown, and the next change or Try again sends it", async () => {
    const { autosave, calls, setReply } = setup();
    setReply(() => Promise.reject(new Error("the server could not be reached")));
    autosave.edit({ title: "Notes", markdown: "draft" });
    await vi.advanceTimersByTimeAsync(SAVE_DELAY);
    expect(autosave.current).toEqual({ status: "error", message: "the server could not be reached" });
    expect(statusWords(autosave.current)).toBe("Not saved: the server could not be reached");
    setReply(null);
    await autosave.flush();
    expect(calls).toHaveLength(2);
    expect(calls[1].expected).toBe(start.updated);
    expect(autosave.current.status).toBe("saved");
  });

  it("flush sends a pending change at once (leaving the page)", async () => {
    const { autosave, calls } = setup();
    autosave.edit({ title: "Renamed", markdown: "First line" });
    await autosave.flush();
    expect(calls).toEqual([{ draft: { title: "Renamed", markdown: "First line" }, expected: start.updated }]);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY * 2);
    expect(calls).toHaveLength(1); // the timer was cleared
  });

  it("dispose leaves nothing scheduled", async () => {
    const { autosave, save } = setup();
    autosave.edit({ title: "Notes", markdown: "changed" });
    autosave.dispose();
    await vi.advanceTimersByTimeAsync(SAVE_DELAY * 2);
    expect(save).not.toHaveBeenCalled();
  });
});
