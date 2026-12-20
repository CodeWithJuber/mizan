import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ShareTarget } from "../share/api";

let messages: { role: string; content: string }[] = [];
let historyLoading = false;
vi.mock("./ChatProvider", () => ({
  useChatState: () => ({
    sessionId: "chat-1",
    messages,
    historyLoading,
    workspaceId: null,
    livePreview: null,
    artifacts: [],
    showArtifacts: false,
  }),
  useChatActions: () => ({ startNewSession: vi.fn(), setShowArtifacts: vi.fn(), exportChat: vi.fn(), deleteSession: vi.fn() }),
}));
vi.mock("./sessions", () => ({ useChatRow: () => null, chatTitle: () => "Grants" }));
vi.mock("./RenameDialog", () => ({ RenameDialog: () => null }));
vi.mock("../agents/AgentPicker", () => ({ AgentPicker: () => null }));
vi.mock("@/components/ui/sidebar", () => ({ SidebarTrigger: () => null }));
// The dialog itself is tested in features/share; here only what it is opened with.
vi.mock("../share/ShareDialog", () => ({
  ShareDialog: ({ target }: { target: ShareTarget }) => <dialog open aria-label="Share">{JSON.stringify(target)}</dialog>,
}));

import { ChatHeader } from "./ChatHeader";

function show(chat: { role: string; content: string }[]) {
  messages = chat;
  return render(<MemoryRouter><ChatHeader /></MemoryRouter>);
}

afterEach(() => { cleanup(); historyLoading = false; });

describe("the chat's title", () => {
  it("is not called a new chat while an existing chat loads (#116)", () => {
    historyLoading = true;
    show([]);
    expect(screen.queryByText("New chat")).toBeNull();
  });

  it("says New chat for a new, empty chat", () => {
    show([]);
    expect(screen.getByText("New chat")).toBeTruthy();
  });
});

describe("the chat's menu", () => {
  it("shares the whole chat through the preview-first dialog", async () => {
    show([{ role: "user", content: "Which grants?" }, { role: "assistant", content: "Two." }]);
    expect(screen.queryByRole("dialog", { name: "Share" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Chat options" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /Share chat/ }));
    const dialog = await screen.findByRole("dialog", { name: "Share" });
    expect(JSON.parse(dialog.textContent ?? "")).toEqual({ chatId: "chat-1" });
  });

  it("offers nothing to share in a new chat", async () => {
    show([]);
    fireEvent.click(screen.getByRole("button", { name: "Chat options" }));
    const item = await screen.findByRole("menuitem", { name: /Share chat/ });
    expect(item.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(item);
    expect(screen.queryByRole("dialog", { name: "Share" })).toBeNull();
  });
});
