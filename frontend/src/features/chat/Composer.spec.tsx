import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const actions = vi.hoisted(() => ({
  registerComposer: vi.fn(), removeQueued: vi.fn(), resetPermissionMode: vi.fn(), selectWorkspace: vi.fn(),
  sendMessage: vi.fn(), setAgentMode: vi.fn(), setAttachedFiles: vi.fn(), setChatModelOverride: vi.fn(),
  setDeepResearchConfirmed: vi.fn(), setInput: vi.fn(), setPermissionMode: vi.fn(), steerMessage: vi.fn(),
  stopGeneration: vi.fn(), toggleDebug: vi.fn(),
}));

const chatState = vi.hoisted(() => ({
  current: {} as Record<string, unknown>,
  base: {
    input: "", streaming: true, attachedFiles: [], recovery: { blocked: false }, messages: [{ id: 1 }],
    historyLoading: false, steerQueue: [], permissionMode: "auto", permissionSource: "default",
    defaultPermissionMode: "auto", agentMode: false, chatModelOverride: null, debugAllowed: false, debugOn: false,
    deepResearchConfirmed: false, sessionId: "s1", workspaceId: null,
  } as Record<string, unknown>,
}));
vi.mock("./ChatProvider", () => ({
  useChatActions: () => actions,
  useChatState: () => ({ ...chatState.base, ...chatState.current }),
}));
vi.mock("./ChatControls", () => ({ PlanApproval: () => null, useAllowedAlways: () => ({ allowed: [], revoke: vi.fn() }) }));
// What the server answers, by path: the skills, the models a person may pick, this chat's connectors.
const answers = vi.hoisted(() => ({
  "/agent-skills": { skills: [] },
  "/models?limit=200": {
    default: "claude-opus-5-5", total: 2,
    models: [
      { id: "claude-opus-5-5", name: "Claude Opus 5.5", provider: "anthropic", provider_name: "Anthropic", input_per_million: 5, output_per_million: 25, context: 200000, vision: true, default: true },
      { id: "llama3.3", name: "Llama 3.3", provider: "ollama", provider_name: "Ollama", input_per_million: null, output_per_million: null, context: 0, vision: false, default: false },
    ],
  },
  "/chat/s1/connectors?limit=100": {
    session_id: "s1", readable: true, total: 1, limit: 100, offset: 0,
    connectors: [{ id: "c1", name: "Linear", transport: "http", status: "connected", enabled: true, usable: true, tools: 3, on: true }],
  },
}) as Record<string, unknown>);
vi.mock("../../hooks/useApi", () => ({
  useApi: () => ({ get: vi.fn(async (path: string) => answers[path] ?? {}), put: vi.fn() }),
}));
vi.mock("../agents/agents", () => ({ useSelectedAgent: () => null }));
vi.mock("../../components/VoiceInput", () => ({ VoiceInput: () => null }));

import { useAuth } from "../../app/auth";
import { Composer } from "./Composer";

function renderComposer() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Composer />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.getByRole("textbox", { name: "Message MIZAN" });
}

describe("Composer: Esc while a run works", () => {
  afterEach(() => {
    cleanup();
    actions.stopGeneration.mockClear();
  });

  it("stops the run", () => {
    fireEvent.keyDown(renderComposer(), { key: "Escape" });
    expect(actions.stopGeneration).toHaveBeenCalledTimes(1);
  });

  it("only closes the input method's suggestions while the person is composing a word", () => {
    fireEvent.keyDown(renderComposer(), { key: "Escape", isComposing: true });
    expect(actions.stopGeneration).not.toHaveBeenCalled();
  });
});

describe("Composer: connectors and the model for the next message", () => {
  beforeEach(() => useAuth.setState({ token: "t" }));
  afterEach(() => {
    cleanup();
    actions.setChatModelOverride.mockClear();
  });

  it("opens this chat's connector switches, with Add and Manage, from the button beside +", async () => {
    renderComposer();
    fireEvent.click(screen.getByRole("button", { name: "Connectors for this chat" }));
    const panel = await screen.findByRole("dialog", { name: "Connectors in this chat" });
    expect(await within(panel).findByRole("switch", { name: "Use Linear in this chat" })).toBeTruthy();
    expect(within(panel).getByRole("link", { name: "Add connectors" }).getAttribute("href")).toBe("/settings/connectors?add=1");
    expect(within(panel).getByRole("link", { name: "Manage connectors" }).getAttribute("href")).toBe("/settings/connectors");
  });

  it("picks the next message's model from the providers' list in +, not a text box", async () => {
    renderComposer();
    fireEvent.click(screen.getByRole("button", { name: "Attach and options" }));
    const menu = await screen.findByRole("dialog", { name: "Attach and options" });
    const choices = await within(menu).findByRole("radiogroup", { name: "Model for the next message" });
    expect(within(menu).queryByPlaceholderText("e.g. claude-opus-5-5")).toBeNull();
    fireEvent.click(await within(choices).findByRole("radio", { name: /Llama 3\.3/ }));
    expect(actions.setChatModelOverride).toHaveBeenLastCalledWith("llama3.3");
    expect(within(choices).getByText("Ollama · Price unknown")).toBeTruthy();
  });
});

describe("Composer: Search the web and the hint while a run works (#129)", () => {
  beforeEach(() => useAuth.setState({ token: "t" }));
  afterEach(() => {
    cleanup();
    chatState.current = {};
    actions.sendMessage.mockClear();
    actions.setInput.mockClear();
  });

  it("puts a removable chip in place of a raw command, and the message goes with the search", async () => {
    chatState.current = { streaming: false, input: "prayer times in Dubai" };
    const box = renderComposer();
    fireEvent.click(screen.getByRole("button", { name: "Attach and options" }));
    const menu = await screen.findByRole("dialog", { name: "Attach and options" });
    fireEvent.click(within(menu).getByRole("button", { name: "Search the web" }));
    expect(actions.setInput).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Remove Search the web" })).toBeTruthy();
    fireEvent.keyDown(box, { key: "Enter" });
    expect(actions.sendMessage).toHaveBeenCalledWith("/web_search prayer times in Dubai");
  });

  it("sends plainly once the chip is removed", async () => {
    chatState.current = { streaming: false, input: "prayer times in Dubai" };
    const box = renderComposer();
    fireEvent.click(screen.getByRole("button", { name: "Attach and options" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Attach and options" })).getByRole("button", { name: "Search the web" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Search the web" }));
    fireEvent.keyDown(box, { key: "Enter" });
    expect(actions.sendMessage).toHaveBeenCalledWith(undefined);
  });

  it("says in plain words what Enter, Send and Esc do while a run works", () => {
    renderComposer();
    expect(screen.getByText("Enter adds your words to this run · Send… stops it and sends, or sends when it ends · Esc stops it")).toBeTruthy();
  });
});
