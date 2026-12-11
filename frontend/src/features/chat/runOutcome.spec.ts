import { describe, expect, it } from "vitest";
import { OUTCOME_LABELS, changesMade, runOutcome } from "./runOutcome";
import { emptyActivity } from "../../utils/agentActivity";

describe("runOutcome: how a run ended, from what the message holds", () => {
  it("is Done only for a run that finished its answer", () => {
    expect(runOutcome({ meta: { completion_status: "evidence_observed" } })).toBe("done");
    expect(runOutcome({ meta: { completion_status: "verified_by_mizan" } })).toBe("done");
    expect(runOutcome({ meta: { completion_status: "unverified_answer" } })).toBe("done");
    expect(runOutcome({ meta: { completion_status: "abstained" } })).toBe("done");
    expect(runOutcome({ meta: { completion_status: "reviewed_memory" } })).toBe("done");
  });

  it("reads a stopped receipt as the person's stop", () => {
    expect(runOutcome({ meta: { completion_status: "stopped" } })).toBe("stopped");
  });

  it("ends a run with no status, or one it does not know, neutrally: never Done", () => {
    expect(runOutcome({})).toBe("ended");
    expect(runOutcome({ meta: {} })).toBe("ended");
    expect(runOutcome({ meta: { completion_status: "something_new" } as never })).toBe("ended");
  });

  it("names a stop the person asked for before anything the receipt says", () => {
    expect(runOutcome({ stopped: true, meta: { completion_status: "incomplete" } })).toBe("stopped");
  });

  it("tells an interruption from a failure", () => {
    expect(runOutcome({ interrupted: true, meta: { completion_status: "incomplete" } })).toBe("interrupted");
    expect(runOutcome({ error: { message: "x" }, meta: { completion_status: "incomplete" } })).toBe("failed");
    expect(runOutcome({ meta: { completion_status: "failed" } })).toBe("failed");
  });

  it("asks for a review, or says the work is incomplete", () => {
    expect(runOutcome({ meta: { completion_status: "human_review_required" } })).toBe("review");
    for (const status of ["incomplete", "empty_response", "missing_receipt", "tool_request"] as const) {
      expect(runOutcome({ meta: { completion_status: status } })).toBe("incomplete");
    }
  });

  it("labels each ending in words", () => {
    expect(OUTCOME_LABELS).toEqual({
      done: "Done", stopped: "Stopped by you", interrupted: "Interrupted", failed: "Failed",
      review: "Needs your review", incomplete: "Incomplete", ended: "Ended",
    });
  });
});

describe("changesMade: what a run had already changed", () => {
  it("lists each file a finished step wrote or edited, once, in order", () => {
    const activity = {
      ...emptyActivity(),
      tools: [
        { callId: "1", name: "workspace_write", input: { path: "src/Todo.jsx" }, status: "done" as const },
        { callId: "2", name: "workspace_read", input: { path: "src/App.jsx" }, status: "done" as const },
        { callId: "3", name: "workspace_edit", input: {}, path: "src/App.jsx", status: "done" as const },
        { callId: "4", name: "workspace_edit", input: { path: "src/Todo.jsx" }, status: "done" as const },
        { callId: "5", name: "workspace_write", input: { path: "never.txt" }, status: "failed" as const },
        { callId: "6", name: "workspace_run", input: { command: "npm test" }, status: "done" as const },
      ],
    };
    expect(changesMade(activity)).toEqual({ files: ["src/Todo.jsx", "src/App.jsx"], commands: 1 });
  });

  it("is empty for a run that changed nothing", () => {
    expect(changesMade(undefined)).toEqual({ files: [], commands: 0 });
  });
});
