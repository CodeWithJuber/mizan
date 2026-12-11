import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { Agent } from "../../types";
import { EmptyState } from "./EmptyState";

let chatAgent: Agent | null = null;
vi.mock("../agents/agents", async (original) => ({
  ...(await original<typeof import("../agents/agents")>()),
  useSelectedAgent: () => chatAgent,
}));
vi.mock("./ChatProvider", () => ({ useChatActions: () => ({ setInput: vi.fn(), focusComposer: vi.fn() }) }));

const base: Pick<Agent, "state" | "nafs_level" | "total_tasks" | "success_rate" | "hikmah_count" | "tools"> = { state: "resting", nafs_level: 1, total_tasks: 0, success_rate: 0, hikmah_count: 0, tools: [] };
const own: Agent = { ...base, id: "agent-1", name: "Khalifah", role: "khalifah" as Agent["role"], mizan_own: true };
const katib: Agent = { ...base, id: "agent-2", name: "Katib", role: "katib", settings: { avatar: "✍️", starter_prompts: ["Draft a letter"] } };

function show(agent: Agent | null) {
  chatAgent = agent;
  return render(<MemoryRouter><EmptyState /></MemoryRouter>);
}

afterEach(cleanup);

describe("a new chat", () => {
  it("offers what MIZAN does well when MIZAN's own agent answers, in plain words", () => {
    const { container } = show(own);
    expect(screen.getByRole("button", { name: /Find an ayah/ })).toBeTruthy();
    // The Arabic name is a tooltip, never the words a person has to read.
    expect(container.textContent).not.toContain("Daftar");
    expect(container.querySelector("[title='Daftar']")).toBeTruthy();
  });

  it("says which agent answers, and leaves the start to its own starter prompts", () => {
    const { container } = show(katib);
    expect(container.textContent).toContain("Katib answers this chat.");
    expect(container.textContent).toContain("✍️");
    expect(screen.queryByRole("button", { name: /Find an ayah/ })).toBeNull();
  });

  it("still offers MIZAN's suggestions for an agent with no starter prompts", () => {
    show({ ...katib, settings: { avatar: "✍️" } });
    expect(screen.getByRole("button", { name: /Find an ayah/ })).toBeTruthy();
  });
});
