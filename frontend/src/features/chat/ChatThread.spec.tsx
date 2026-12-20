import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ChatMessage } from "../../types";
import type { ShareTarget } from "../share/api";

let state: Record<string, unknown> = {};
vi.mock("./ChatProvider", () => ({
  useChatState: () => state,
  useChatActions: () => ({ setInput: vi.fn(), focusComposer: vi.fn(), sendMessage: vi.fn(), reloadHistory: vi.fn() }),
}));
vi.mock("../../app/auth", () => ({ useIsAdmin: () => false }));
vi.mock("../../components/ChatRunStatus", () => ({ ChatRunStatus: () => null }));
vi.mock("./EmptyState", () => ({ EmptyState: () => null }));
vi.mock("./RunTimeline", () => ({ RunTimeline: () => null }));
vi.mock("../agents/AnsweredBy", () => ({ AnswererMark: () => null, AnswererName: () => null, useAnswerer: () => null }));
// jsdom lays nothing out, so it has no scrolling.
Element.prototype.scrollTo = vi.fn();
// Each message as a single button standing for its Share action, when the thread gives one.
vi.mock("../../components/ChatMessage", () => ({
  ChatMessageBubble: ({ msg, onShare, onEdit }: { msg: ChatMessage; onShare?: (messageId: string) => void; onEdit?: (text: string) => void }) =>
    onShare ? <button onClick={() => onShare(msg.messageId ?? "")}>Share {msg.id}</button>
      : onEdit ? <button onClick={() => onEdit(msg.content)}>Edit {msg.id}</button> : <p>{msg.id}</p>,
}));
const toasts = vi.hoisted(() => [] as Array<{ title: string; description?: string }>);
vi.mock("../../components/Toast", () => ({ addToast: (toast: { title: string; description?: string }) => toasts.push(toast) }));
// The dialog itself is tested in features/share; here only what it is opened with.
vi.mock("../share/ShareDialog", () => ({
  ShareDialog: ({ target }: { target: ShareTarget }) => <dialog open aria-label="Share">{JSON.stringify(target)}</dialog>,
}));

import { ChatThread } from "./ChatThread";

const question: ChatMessage = { id: 1, role: "user", content: "Which grants?", ts: "" };
const saved: ChatMessage = { id: 2, role: "assistant", content: "Two.", ts: "", messageId: "msg-7" };
const unsaved: ChatMessage = { id: 3, role: "assistant", content: "One more.", ts: "" };

function show(streaming = false) {
  state = {
    sessionId: "chat-1",
    messages: [question, saved, unsaved],
    streaming,
    thinkingTraces: {},
    recovery: { state: null, refresh: vi.fn() },
  };
  return render(<MemoryRouter><ChatThread /></MemoryRouter>);
}

afterEach(cleanup);

describe("sharing one answer from the thread", () => {
  it("opens the preview-first dialog with the chat and that answer", async () => {
    show();
    expect(screen.queryByRole("button", { name: "Share 1" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Share 3" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Share 2" }));
    const dialog = await screen.findByRole("dialog", { name: "Share" });
    expect(JSON.parse(dialog.textContent ?? "")).toEqual({ chatId: "chat-1", messageId: "msg-7" });
  });

  it("waits while an answer is still being written", () => {
    show(true);
    expect(screen.queryByRole("button", { name: /^Share / })).toBeNull();
  });
});

describe("editing an earlier message (#129)", () => {
  it("says the edit is sent as a new message at the end, the earlier answer kept", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Edit 1" }));
    expect(toasts[toasts.length - 1]).toEqual({
      type: "info",
      title: "Your message is in the box",
      description: "Sending it asks again at the end of this chat. The earlier answer stays as it is.",
    });
  });
});
