import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { Agent, ApiClient } from "../../types";
import { useChatSummary } from "../chat/liveStore";
import { boundAgentId, useChatAgents } from "./agents";
import { AgentPicker } from "./AgentPicker";

const base: Pick<Agent, "state" | "nafs_level" | "total_tasks" | "success_rate" | "hikmah_count" | "tools"> = { state: "resting", nafs_level: 1, total_tasks: 0, success_rate: 0, hikmah_count: 0, tools: [] };
const khalifah: Agent = { ...base, id: "agent-1", name: "Khalifah", role: "khalifah" as Agent["role"], mizan_own: true, shared: true };
const katib: Agent = { ...base, id: "agent-2", name: "Katib", role: "katib", settings: { avatar: "✍️" }, owner_id: "u1" };
let team: Agent[] = [khalifah, katib];

const refresh = vi.fn();
vi.mock("./agents", async (original) => ({
  ...(await original<typeof import("./agents")>()),
  useAgents: () => ({ data: team, isSuccess: true }),
  useRefreshAgents: () => refresh,
}));

const toast = vi.fn();
vi.mock("../../components/Toast", () => ({ addToast: (value: unknown) => toast(value) }));

let api: ApiClient;
vi.mock("../../hooks/useApi", () => ({ useApi: () => api }));

function client(patch: (path: string, body: unknown) => Promise<Record<string, unknown>>): ApiClient {
  const unused = vi.fn(async () => ({}));
  return { get: unused, post: unused, put: vi.fn(async () => ({})), patch: vi.fn(patch), del: unused, API_URL: "/api" };
}

function open(hasMessages: boolean) {
  useChatSummary.setState({ sessionId: "chat-1", hasMessages, streaming: false });
  render(<MemoryRouter><AgentPicker /></MemoryRouter>);
}

async function openMenu() {
  fireEvent.click(screen.getByRole("button", { name: /^Who answers/ }));
  return screen.findByRole("menu");
}

beforeEach(() => {
  team = [khalifah, katib];
  api = client(async (_path, body) => ({ agent_id: (body as { agent_id: string | null }).agent_id ?? khalifah.id }));
});

afterEach(() => {
  cleanup();
  useChatAgents.setState({ bound: {} });
  refresh.mockClear();
  toast.mockClear();
});

describe("the header's agent control", () => {
  it("says who answers now and why", async () => {
    useChatAgents.getState().bind("chat-1", "agent-2");
    open(true);
    expect(screen.getByRole("button", { name: "Who answers: Katib" })).toBeTruthy();
    const menu = await openMenu();
    expect(menu.textContent).toContain("Katib answers in this chat.");
    // Plain words for what each agent does; the Arabic name is the tooltip.
    expect(screen.getByText("Writing and code").getAttribute("title")).toBe("Katib");
  });

  it("names MIZAN's own agent as MIZAN when nothing else is chosen", async () => {
    open(false);
    expect(screen.getByRole("button", { name: "Who answers: MIZAN" })).toBeTruthy();
    const menu = await openMenu();
    expect(menu.textContent).toContain("MIZAN's own agent answers.");
  });

  it("uses an agent in a chat that has messages: the server keeps the choice", async () => {
    open(true);
    await openMenu();
    fireEvent.click(screen.getByRole("menuitemradio", { name: /Katib/ }));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith("/chat/chat-1", { agent_id: "agent-2" }));
    await waitFor(() => expect(boundAgentId("chat-1")).toBe("agent-2"));
  });

  it("goes back to MIZAN's own agent", async () => {
    useChatAgents.getState().bind("chat-1", "agent-2");
    open(true);
    await openMenu();
    fireEvent.click(screen.getByRole("menuitemradio", { name: /MIZAN/ }));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith("/chat/chat-1", { agent_id: null }));
    await waitFor(() => expect(boundAgentId("chat-1")).toBe("agent-1"));
  });

  it("keeps the choice for a new chat until its first message", async () => {
    open(false);
    await openMenu();
    fireEvent.click(screen.getByRole("menuitemradio", { name: /Katib/ }));
    await waitFor(() => expect(boundAgentId("chat-1")).toBe("agent-2"));
    expect(api.patch).not.toHaveBeenCalled();
  });

  it("shows the server's reason when it refuses, and changes nothing", async () => {
    api = client(async () => { throw new Error("Agent not found"); });
    open(true);
    await openMenu();
    fireEvent.click(screen.getByRole("menuitemradio", { name: /Katib/ }));
    await waitFor(() => expect(toast).toHaveBeenCalledWith(expect.objectContaining({ type: "error", description: "Agent not found" })));
    expect(boundAgentId("chat-1")).toBeUndefined();
  });

  it("makes the agent that answers the person's default", async () => {
    useChatAgents.getState().bind("chat-1", "agent-2");
    open(true);
    await openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: "Make Katib my default" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/agents/default", { agent_id: "agent-2" }));
    expect(refresh).toHaveBeenCalled();
  });

  it("offers no default change for the agent that already is the default", async () => {
    team = [khalifah, { ...katib, is_default: true }];
    open(false);
    const menu = await openMenu();
    expect(menu.textContent).toContain("Katib answers: it is your default agent.");
    expect(screen.queryByRole("menuitem", { name: /my default/ })).toBeNull();
  });
});
