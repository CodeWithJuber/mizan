import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ChatMessage } from "../types";

// What an answer shows of its agent, run and checks is tested where it is made.
vi.mock("../features/agents/AnsweredBy", () => ({
  AnswererMark: () => null,
  AnswererName: () => null,
  MizanMark: () => null,
  useAnswerer: () => null,
}));
vi.mock("../features/chat/RunTimeline", () => ({ RunTimeline: () => null }));
vi.mock("../features/chat/SourcesAndChecks", () => ({ SourcesAndChecks: () => null }));
vi.mock("../features/chat/MessageArtifacts", () => ({ MessageArtifacts: () => null }));

import { ChatMessageBubble } from "./ChatMessage";

function answer(extra: Partial<ChatMessage> = {}): ChatMessage {
  return { id: "local-1", role: "assistant", content: "", ts: "10:00", messageId: "msg-7", ...extra } as ChatMessage;
}

afterEach(cleanup);

describe("an answer's actions", () => {
  it("share that answer by its saved message id", () => {
    const onShare = vi.fn();
    render(<ChatMessageBubble msg={answer()} onShare={onShare} />);
    fireEvent.click(screen.getByRole("button", { name: "Share this answer" }));
    expect(onShare).toHaveBeenCalledWith("msg-7");
  });

  it("offer no share for an answer that is not saved yet, or when the chat gives none", () => {
    render(<ChatMessageBubble msg={answer({ messageId: undefined })} onShare={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Share this answer" })).toBeNull();
    cleanup();
    render(<ChatMessageBubble msg={answer()} />);
    expect(screen.queryByRole("button", { name: "Share this answer" })).toBeNull();
  });

  it("never offer it on the person's own message", () => {
    render(<ChatMessageBubble msg={answer({ role: "user", content: "Which grants?" })} onShare={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Share this answer" })).toBeNull();
  });
});
