import { describe, expect, it } from "vitest";
import { setToolGroup, TOOL_GROUPS, toolGroupState } from "./agentSettings";

const apps = TOOL_GROUPS.find((group) => group.id === "apps")!;

// The review of PR D: an agent limited to the github connector, its apps switched off and
// on again, was offered every connector, because the switch wrote `mcp__*` into tools_allow.
describe("the Connected apps switch and the agent's connectors", () => {
  const limited = { tools_allow: ["web_search"], tools_deny: [] as string[], connectors: ["github"] };

  it("switching apps off and on writes no connector wildcard into the only-these list", () => {
    const off = setToolGroup(limited, apps, false);
    expect(off.tools_deny).toContain("mcp__*");
    const on = setToolGroup(off, apps, true);
    expect(on.tools_allow).toEqual(["web_search"]);
    expect(on.tools_allow.some((entry) => entry.startsWith("mcp__"))).toBe(false);
    expect(on.tools_deny).toEqual([]);
    expect(on.connectors).toEqual(["github"]);
  });

  it("switching apps on never adds the wildcard, even with no connector chosen", () => {
    const on = setToolGroup({ tools_allow: ["web_search"], tools_deny: ["mcp__*"], connectors: [] as string[] }, apps, true);
    expect(on.tools_allow).toEqual(["web_search"]);
  });

  it("before any toggle, the group shows only the chosen connectors' tools as usable", () => {
    // drive is outside the agent's connectors, so it is not offered: the group is not all on.
    expect(toolGroupState(limited, apps, ["mcp__drive__list", "mcp__github__issues", "web_search"])).toBe("some");
    expect(toolGroupState(limited, apps, ["mcp__drive__list", "web_search"])).toBe("off");
    expect(toolGroupState(limited, apps, ["mcp__github__issues", "web_search"])).toBe("on");
  });

  it("with no connector chosen, every connector tool is usable whatever the only-these list holds", () => {
    const open = { tools_allow: ["web_search"], tools_deny: [] as string[], connectors: [] as string[] };
    expect(toolGroupState(open, apps, ["mcp__drive__list", "mcp__github__issues"])).toBe("on");
    expect(toolGroupState({ ...open, tools_deny: ["mcp__*"] }, apps, ["mcp__drive__list"])).toBe("off");
  });
});
