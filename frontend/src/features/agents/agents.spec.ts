import { afterEach, describe, expect, it } from "vitest";
import type { Agent } from "../../types";
import {
  answererOf, answeringAgent, boundAgentId, mizanOwnAgent, pickSelectedAgent, useChatAgents, whoAnswers,
} from "./agents";
import { levelWords, roleWords } from "./words";

const agent = (id: string, extra: Partial<Agent> = {}): Agent => ({
  id, name: id, role: "wakil", state: "resting", nafs_level: 1, total_tasks: 0, success_rate: 0, hikmah_count: 0, tools: [], ...extra,
});

describe("which agent answers", () => {
  const list = [agent("a"), agent("b", { is_default: true }), agent("c")];

  it("is the chat's agent while it still exists", () => {
    expect(pickSelectedAgent(list, "c")?.id).toBe("c");
  });

  it("is the person's default agent when the chat has none (or a deleted one)", () => {
    expect(pickSelectedAgent(list, null)?.id).toBe("b");
    expect(pickSelectedAgent(list, "gone")?.id).toBe("b");
  });

  it("is MIZAN's own agent when the person chose no default", () => {
    const team = [agent("mine", { owner_id: "u1" }), agent("khalifah", { mizan_own: true }), agent("other")];
    expect(pickSelectedAgent(team, null)?.id).toBe("khalifah");
    expect(mizanOwnAgent(team)?.id).toBe("khalifah");
  });

  it("is the first agent on a server that names neither", () => {
    expect(pickSelectedAgent([agent("a"), agent("c")], null)?.id).toBe("a");
    expect(pickSelectedAgent([], "a")).toBeNull();
    expect(pickSelectedAgent(undefined, null)).toBeNull();
    expect(mizanOwnAgent([agent("a")])).toBeNull();
  });
});

describe("the agent of each chat, in this browser", () => {
  afterEach(() => useChatAgents.setState({ bound: {} }));

  it("binds and unbinds one chat without touching another", () => {
    useChatAgents.getState().bind("chat-1", "agent-2");
    useChatAgents.getState().bind("chat-2", "agent-3");
    expect(boundAgentId("chat-1")).toBe("agent-2");
    useChatAgents.getState().bind("chat-1", null);
    expect(boundAgentId("chat-1")).toBeUndefined();
    expect(boundAgentId("chat-2")).toBe("agent-3");
  });

  it("keeps only the latest chats", () => {
    for (let index = 0; index < 250; index++) useChatAgents.getState().bind(`chat-${index}`, "agent-1");
    expect(Object.keys(useChatAgents.getState().bound)).toHaveLength(200);
    expect(boundAgentId("chat-0")).toBeUndefined();
    expect(boundAgentId("chat-249")).toBe("agent-1");
  });
});

describe("the agent named on an answer", () => {
  const team = [agent("agent-1", { name: "Khalifah", mizan_own: true }), agent("agent-2", { name: "Katib", settings: { avatar: "✍️" } })];

  it("is found by the id a saved answer records, or by the name a live answer carries", () => {
    expect(answeringAgent({ id: "agent-2" }, team, true)).toEqual({ kind: "agent", agent: team[1] });
    expect(answeringAgent({ name: "Katib" }, team, true)).toEqual({ kind: "agent", agent: team[1] });
    expect(answeringAgent({ name: "agent-2" }, team, true)).toEqual({ kind: "agent", agent: team[1] });
  });

  it("is a deleted agent once the agents are loaded and its id is not among them", () => {
    expect(answeringAgent({ id: "agent-9", name: "Katib" }, team, true)).toEqual({ kind: "deleted" });
    expect(answeringAgent({ name: "6f1c2b9e-1b7d-4c55-9a51-3f0a8a3c2d10" }, team, true)).toEqual({ kind: "deleted" });
  });

  it("keeps a name it cannot match (an older answer), and calls nothing deleted before the agents load", () => {
    expect(answeringAgent({ name: "Old helper" }, team, true)).toEqual({ kind: "named", name: "Old helper" });
    expect(answeringAgent({ id: "agent-9" }, undefined, false)).toEqual({ kind: "unknown" });
    expect(answeringAgent({ id: "agent-9" }, [], false)).toEqual({ kind: "unknown" });
    expect(answeringAgent({}, team, true)).toEqual({ kind: "unknown" });
    expect(answeringAgent({ id: "  ", name: "" }, team, true)).toEqual({ kind: "unknown" });
  });

  it("is shown as MIZAN for MIZAN's own agent, and as the chat's agent when the answer names none", () => {
    expect(answererOf(answeringAgent({ id: "agent-1" }, team, true), null)).toEqual({ kind: "mizan", agent: team[0] });
    expect(answererOf(answeringAgent({ id: "agent-2" }, team, true), null)).toEqual({ kind: "agent", agent: team[1] });
    expect(answererOf({ kind: "unknown" }, team[1])).toEqual({ kind: "agent", agent: team[1] });
    expect(answererOf({ kind: "unknown" }, null)).toEqual({ kind: "mizan", agent: null });
    expect(answererOf({ kind: "named", name: "MIZAN" }, team[1])).toEqual({ kind: "mizan", agent: null });
    expect(answererOf({ kind: "deleted" }, team[1])).toEqual({ kind: "deleted" });
  });
});

describe("who answers this chat, and why", () => {
  const own = agent("khalifah", { name: "Khalifah", mizan_own: true });
  const katib = agent("katib", { name: "Katib" });
  const mine = agent("mine", { name: "Planner", is_default: true });

  it("is the chat's own agent, the person's default, or MIZAN's own", () => {
    expect(whoAnswers([own, katib, mine], "katib")).toEqual({ agent: katib, source: "chat" });
    expect(whoAnswers([own, katib, mine], null)).toEqual({ agent: mine, source: "default" });
    expect(whoAnswers([own, katib], "gone")).toEqual({ agent: own, source: "mizan" });
    expect(whoAnswers([own, katib, mine], "khalifah")).toEqual({ agent: own, source: "chat" });
    expect(whoAnswers(undefined, null)).toEqual({ agent: null, source: "mizan" });
  });
});

describe("plain words for the Arabic names", () => {
  it("says what each kind of agent does, keeping the Arabic name for a tooltip", () => {
    expect(roleWords("wakil")).toEqual({ plain: "General agent", term: "Wakil" });
    expect(roleWords("khalifah").plain).toBe("Leads the team");
    expect(roleWords("katib").term).toBe("Katib");
    expect(roleWords("custom")).toEqual({ plain: "custom", term: null });
    expect(roleWords(undefined)).toEqual({ plain: "Agent", term: null });
  });

  it("says a level out of seven, keeping the Nafs stage for a tooltip", () => {
    expect(levelWords(2)).toEqual({ plain: "Level 2 of 7", term: "Nafs stage: Lawwama (self-correcting)" });
    expect(levelWords(9).plain).toBe("Level 7 of 7");
    expect(levelWords(0).plain).toBe("Level 1 of 7");
  });
});
