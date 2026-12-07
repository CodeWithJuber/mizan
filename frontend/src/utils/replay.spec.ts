import { describe, expect, it } from "vitest";
import { grouped, highlights, MAX_PAUSE_MS, outcome, pauses, rerunSummary, type ReplayStep, type RerunResult } from "./replay";

const tool = (seq: number, at: number, result: unknown, name = "bash"): ReplayStep => ({ seq, at, kind: "tool", tool: name, result });
// A sub-agent's step as Katib records it: its angle id and label.
const by = (step: ReplayStep, angle: number, label = `Objective ${angle}`): ReplayStep =>
  ({ ...step, by: `angle-${angle}`, by_label: label });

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

  it("groups each sub-agent's steps under its label, where its first step was, in recorded order", () => {
    const steps: ReplayStep[] = [
      { seq: 0, at: 0, kind: "request" },
      tool(1, 1, { ok: true }, "subtask"),
      by(tool(2, 2, { ok: true }, "web_search"), 1),
      by(tool(3, 2, { ok: true }, "web_search"), 2),
      by(tool(4, 3, { ok: true }, "web_search"), 3),
      by(tool(5, 4, { ok: true }, "web_browse"), 2),
      by(tool(6, 4, { ok: true }, "web_browse"), 1),
      by(tool(7, 5, { ok: true }, "web_browse"), 3),
      by(tool(8, 6, { ok: true }, "web_search"), 1),
      { seq: 9, at: 7, kind: "answer" },
    ];
    const entries = grouped(steps);
    expect(entries.map((entry) => (entry.kind === "step" ? entry.step.seq : `${entry.label}: ${entry.steps.map((s) => s.seq).join(",")}`)))
      .toEqual([0, 1, "Objective 1: 2,6,8", "Objective 2: 3,5", "Objective 3: 4,7", 9]);
    expect(entries.filter((entry) => entry.kind === "agent").map((entry) => entry.kind === "agent" && entry.by))
      .toEqual(["angle-1", "angle-2", "angle-3"]);
    // Every step is shown once, and playback still goes in recorded order.
    expect(entries.flatMap((entry) => (entry.kind === "step" ? [entry.step] : entry.steps)).map((s) => s.seq).sort((a, b) => a - b))
      .toEqual(steps.map((s) => s.seq));
    expect(pauses(steps, 1)).toEqual([0, 1000, 1000, 0, 1000, 1000, 0, 1000, 1000, 1000]);
  });

  it("a sub-agent with no label is named by its id", () => {
    const steps = [{ ...tool(0, 0, { ok: true }), by: "angle-1" }, { ...tool(1, 1, { ok: true }), by: "angle-1", by_label: "Costs" }];
    expect(grouped(steps)).toEqual([{ kind: "agent", by: "angle-1", label: "Costs", steps }]);
    expect(grouped([{ ...tool(0, 0, { ok: true }), by: "angle-2" }])[0]).toMatchObject({ kind: "agent", label: "angle-2" });
  });

  it("a run with no sub-agent steps is unchanged: one entry per step, in order", () => {
    const steps: ReplayStep[] = [
      { seq: 0, at: 100, kind: "request" },
      tool(1, 101, { error: "x" }),
      tool(2, 102, { error: "x" }),
      tool(3, 103, { error: "x" }),
      { seq: 4, at: 200, kind: "answer" },
    ];
    expect(grouped(steps)).toEqual(steps.map((step) => ({ kind: "step", step })));
    expect(highlights(steps).filter((h) => h.kind === "loop")).toEqual([{ seq: 3, kind: "loop", label: "bash failed 3 times in a row" }]);
    expect(grouped([])).toEqual([]);
  });

  it("a failure streak is each sub-agent's own: interleaved failures of three do not add up", () => {
    const apart = [1, 2, 3].map((angle) => by(tool(angle, angle, { error: "x" }, "web_browse"), angle));
    expect(highlights(apart).filter((h) => h.kind === "loop")).toEqual([]);
    expect(highlights(apart).filter((h) => h.kind === "error")).toHaveLength(3);
    const one = [
      by(tool(0, 0, { error: "x" }, "web_browse"), 1),
      by(tool(1, 1, { ok: true }, "web_browse"), 2),
      by(tool(2, 2, { error: "x" }, "web_browse"), 1),
      by(tool(3, 3, { ok: true }, "web_browse"), 3),
      by(tool(4, 4, { error: "x" }, "web_browse"), 1),
    ];
    expect(highlights(one).filter((h) => h.kind === "loop")).toEqual([{ seq: 4, kind: "loop", label: "web_browse failed 3 times in a row" }]);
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

describe("rerun summary", () => {
  const side = (tools: string[], served?: boolean[]) => ({
    status: "complete",
    answer: "",
    tools: tools.map((tool, index) => ({ tool, params_sha256: `${tool}-${index}`, ok: true, served: served?.[index] })),
  });
  const result = (before: string[], after: string[], diverged_at: number | null, served = 0, unrecorded = 0): RerunResult => ({
    run: "r", request: "q", before: side(before), after: side(after), diverged_at, served, unrecorded,
  });

  it("says when the rerun made the same calls", () => {
    expect(rerunSummary(result(["web_search"], ["web_search"], null, 1))).toBe(
      "Same 1 call as recorded. 1 call answered from the record, 0 calls refused (not recorded, never run).",
    );
    expect(rerunSummary(result([], [], null))).toMatch(/^Neither made a tool call\./);
  });

  it("names the first call where the two part", () => {
    expect(rerunSummary(result(["web_search", "web_read"], ["web_search", "http_get"], 1, 1, 1))).toMatch(
      /^First different at call 2: web_read then, http_get now\. 1 call answered from the record, 1 call refused/,
    );
    expect(rerunSummary(result(["web_search"], ["web_search"], 0))).toMatch(/call 1: web_search with other input/);
    expect(rerunSummary(result(["web_search"], ["web_search", "web_search"], 1))).toMatch(/call 2: the rerun went on with web_search/);
    expect(rerunSummary(result(["web_search", "web_read"], ["web_search"], 1))).toMatch(/call 2: the run went on with web_read, the rerun stopped/);
  });
});
