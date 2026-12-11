import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const actions = vi.hoisted(() => ({
  registerComposer: vi.fn(), removeQueued: vi.fn(), resetPermissionMode: vi.fn(), selectWorkspace: vi.fn(),
  sendMessage: vi.fn(), setAgentMode: vi.fn(), setAttachedFiles: vi.fn(), setChatModelOverride: vi.fn(),
  setDeepResearchConfirmed: vi.fn(), setInput: vi.fn(), setPermissionMode: vi.fn(), steerMessage: vi.fn(),
  stopGeneration: vi.fn(), toggleDebug: vi.fn(),
}));

vi.mock("./ChatProvider", () => ({
  useChatActions: () => actions,
  useChatState: () => ({
    input: "", streaming: true, attachedFiles: [], recovery: { blocked: false }, messages: [{ id: 1 }],
    historyLoading: false, steerQueue: [], permissionMode: "auto", permissionSource: "default",
    defaultPermissionMode: "auto", agentMode: false, chatModelOverride: null, debugAllowed: false, debugOn: false,
    deepResearchConfirmed: false, sessionId: "s1", workspaceId: null,
  }),
}));
vi.mock("./ChatControls", () => ({ PlanApproval: () => null, useAllowedAlways: () => ({ allowed: [], revoke: vi.fn() }) }));
vi.mock("../../hooks/useApi", () => ({ useApi: () => ({ get: vi.fn().mockResolvedValue({ skills: [] }) }) }));
vi.mock("../agents/agents", () => ({ useSelectedAgent: () => null }));
vi.mock("../../components/VoiceInput", () => ({ VoiceInput: () => null }));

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
