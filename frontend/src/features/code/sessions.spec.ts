import { describe, expect, it } from "vitest";
import { groupSessions, liveStatus, statusWord } from "./sessions";

const chat = (id: string, project = "p1") => ({ session_id: id, workspace_id: project, first_message: id });

describe("liveStatus", () => {
  it("reads each chat's top-level live run, a waiting person first", () => {
    const live = [
      { session: "a", status: "working", parent: null },
      { session: "a", status: "needs_you", parent: "x" }, // a sub-agent of a's run
      { session: "b", status: "stalled", parent: null },
      { session: "c", status: "done", parent: null },
      { session: "d", status: "needs_you", parent: null },
      { session: "", status: "working", parent: null },
    ];
    const found = liveStatus(live);
    expect(found.get("a")).toBe("working");
    expect(found.get("b")).toBe("working");
    expect(found.has("c")).toBe(false);
    expect(found.get("d")).toBe("needs_you");
    expect(found.has("")).toBe(false);
  });
});

describe("groupSessions", () => {
  it("puts each chat in exactly one group, newest first within it", () => {
    const sessions = [chat("s1"), chat("s2"), chat("s3"), chat("s4")];
    const groups = groupSessions(sessions, new Map([["s2", "needs_you"], ["s3", "working"]]));
    expect(groups.needsYou.map((s) => s.session_id)).toEqual(["s2"]);
    expect(groups.working.map((s) => s.session_id)).toEqual(["s3"]);
    expect(groups.recent.map((s) => s.session_id)).toEqual(["s1", "s4"]);
  });
  it("is empty for no chats", () => {
    expect(groupSessions([], new Map())).toEqual({ needsYou: [], working: [], recent: [] });
  });
  it("leaves out a chat bound to no project", () => {
    const groups = groupSessions([{ session_id: "loose", workspace_id: null }], new Map());
    expect(groups.recent).toEqual([]);
  });
});

describe("statusWord", () => {
  it("names every status in words", () => {
    expect(statusWord("needs_you")).toBe("Needs you");
    expect(statusWord("working")).toBe("Working");
    expect(statusWord(undefined)).toBe("Idle");
  });
});
