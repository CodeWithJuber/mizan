import { describe, expect, it } from "vitest";
import { connectorsOff, instructionsMeter, pathLines, withConnectorsOff } from "./settings";

describe("instructionsMeter", () => {
  it("counts bytes, not characters, against the 8 KB that reaches the agent", () => {
    expect(instructionsMeter("abc")).toEqual({ bytes: 3, limit: 8192, cut: false, share: 3 / 8192 });
    expect(instructionsMeter("ميزان").bytes).toBe(10); // two bytes a letter in UTF-8
  });
  it("says when the end will be cut", () => {
    const big = instructionsMeter("x".repeat(9000));
    expect(big.cut).toBe(true);
    expect(big.share).toBe(1);
  });
});

describe("connectors off as project rules", () => {
  const rules = [
    { effect: "deny" as const, tool: "workspace_run", match: "git push*" },
    { effect: "deny" as const, tool: "mcp__github__*", match: "*" },
    { effect: "ask" as const, tool: "mcp__slack__*", match: "*" }, // not "off": it asks
  ];
  it("reads which connectors are off from their deny rules", () => {
    expect(connectorsOff(rules)).toEqual(["github"]);
  });
  it("adds and removes a connector's deny rule and keeps every other rule", () => {
    const off = withConnectorsOff(rules, ["gmail"]);
    expect(off).toEqual([
      { effect: "deny", tool: "workspace_run", match: "git push*" },
      { effect: "ask", tool: "mcp__slack__*", match: "*" },
      { effect: "deny", tool: "mcp__gmail__*", match: "*" },
    ]);
    expect(connectorsOff(off)).toEqual(["gmail"]);
    expect(withConnectorsOff(rules, [])).toHaveLength(2);
  });
});

describe("pathLines", () => {
  it("keeps one pattern a line, trimmed, without blanks or repeats", () => {
    expect(pathLines(" .env\n\n*.pem\n.env \n!certs/public.pem\n")).toEqual([".env", "*.pem", "!certs/public.pem"]);
    expect(pathLines("   ")).toEqual([]);
  });
});
