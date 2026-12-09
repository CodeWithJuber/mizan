import { describe, expect, it } from "vitest";
import { groupTasks, outcomeWord, type LiveTaskRun, type RecentRun, type TaskChat } from "./logic";

const chats: TaskChat[] = [
  { session_id: "c-new", title: "Plan the trip", last_message_at: "2026-12-09T10:00:00Z" },
  { session_id: "c-live", first_message: "Write the report", last_message_at: "2026-12-09T09:00:00Z" },
  { session_id: "c-old", last_message_at: "2026-12-08T09:00:00Z", workspace_id: "ws-1" },
];

describe("groupTasks", () => {
  it("puts each chat in one group: needs you, working or done", () => {
    const live: LiveTaskRun[] = [
      { session: "c-live", status: "needs_you", request: "ignored: the chat names itself" },
      { session: "c-wait", status: "waiting", request: "Read the changelog", started: 1_765_270_000 },
      { session: "c-live", status: "working", parent: "r1" }, // a sub-agent is part of its caller's run
      { session: "c-finished", status: "done" },
    ];
    const recent: RecentRun[] = [
      { session: "c-new", status: "failed", started: 1_765_274_000 },
      { session: "c-new", status: "complete", started: 1_765_270_000 },
      { session: "c-gone-from-the-page", request: "Fix the login test", status: "complete", started: 1_765_100_000 },
    ];
    const groups = groupTasks(chats, live, recent);
    expect(groups.needsYou.map((row) => [row.session, row.title])).toEqual([["c-live", "Write the report"]]);
    expect(groups.working.map((row) => [row.session, row.title])).toEqual([["c-wait", "Read the changelog"]]);
    expect(groups.done.map((row) => row.session)).toEqual(["c-new", "c-old", "c-gone-from-the-page"]);
    // The latest run of a chat gives its outcome.
    expect(groups.done[0].outcome).toBe("Failed");
    expect(groups.done[1].outcome).toBeUndefined();
    expect(groups.done[1].title).toBe("A task");
    expect(groups.done[2].title).toBe("Fix the login test");
    expect(groups.done[2].outcome).toBe("Finished");
  });

  it("is empty with nothing to show", () => {
    expect(groupTasks([], [], [])).toEqual({ needsYou: [], working: [], done: [] });
  });
});

describe("outcomeWord", () => {
  // Katib's statuses (security/katib.py, agents/base.py): complete, failed, raised,
  // stopped, and interrupted for a run a restart cut off.
  it("says how a finished run ended in words", () => {
    expect(outcomeWord("complete")).toBe("Finished");
    expect(outcomeWord("failed")).toBe("Failed");
    expect(outcomeWord("raised")).toBe("Failed");
    expect(outcomeWord("stopped")).toBe("Stopped");
    expect(outcomeWord("interrupted")).toBe("Interrupted");
    expect(outcomeWord("running")).toBeUndefined();
    expect(outcomeWord(undefined)).toBeUndefined();
  });
});
