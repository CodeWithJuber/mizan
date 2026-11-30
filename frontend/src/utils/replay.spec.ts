import { describe, expect, it } from "vitest";
import { highlights, MAX_PAUSE_MS, outcome, pauses, type ReplayStep } from "./replay";

const tool = (seq: number, at: number, result: unknown, name = "bash"): ReplayStep => ({ seq, at, kind: "tool", tool: name, result });

describe("run replay", () => {
  it("reads how a tool call ended from its kept result", () => {
    expect(outcome(tool(0, 0, { stdout: "ok", exit_code: 0 }))).toBe("ok");
    expect(outcome(tool(0, 0, { exit_code: 2 }))).toBe("error");
    expect(outcome(tool(0, 0, { error: "boom" }))).toBe("error");
    expect(outcome(tool(0, 0, { error: "Held", held_for_approval: "h1" }))).toBe("held");
    expect(outcome(tool(0, 0, { error: "no", declined: true }))).toBe("denied");
    expect(outcome(tool(0, 0, { cut: true, text: '{"error": "Traceback…' }))).toBe("error");
    expect(outcome(tool(0, 0, "plain text"))).toBe("ok");
  });

  it("marks failures, a third failure in a row, denials and long waits", () => {
    const steps: ReplayStep[] = [
      { seq: 0, at: 100, kind: "request" },
      tool(1, 101, { error: "x" }),
      tool(2, 102, { error: "x" }),
      tool(3, 103, { error: "x" }),
      tool(4, 104, { error: "no", declined: true }, "workspace_write"),
      { seq: 5, at: 200, kind: "answer" },
    ];
    expect(highlights(steps)).toEqual([
      { seq: 1, kind: "error", label: "bash failed" },
      { seq: 2, kind: "error", label: "bash failed" },
      { seq: 3, kind: "error", label: "bash failed" },
      { seq: 3, kind: "loop", label: "bash failed 3 times in a row" },
      { seq: 4, kind: "denied", label: "workspace_write denied" },
      { seq: 5, kind: "wait", label: "Waited 1m 36s" },
    ]);
  });

  it("a success between failures breaks the streak", () => {
    const steps = [tool(0, 0, { error: "x" }), tool(1, 1, { ok: true }), tool(2, 2, { error: "x" }), tool(3, 3, { error: "x" })];
    expect(highlights(steps).filter((h) => h.kind === "loop")).toEqual([]);
  });

  it("plays at the recorded pace divided by the speed, long pauses capped", () => {
    const steps: ReplayStep[] = [
      { seq: 0, at: 10, kind: "request" },
      { seq: 1, at: 12, kind: "model" },
      { seq: 2, at: 600, kind: "answer" },
    ];
    expect(pauses(steps, 1)).toEqual([0, 2000, MAX_PAUSE_MS]);
    expect(pauses(steps, 4)).toEqual([0, 500, MAX_PAUSE_MS]);
    expect(pauses(steps, 0)).toEqual(pauses(steps, 1));
    expect(pauses([], 2)).toEqual([]);
  });
});
