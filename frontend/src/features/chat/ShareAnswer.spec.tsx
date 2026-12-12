import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ChatMessage } from "../../types";
import { restoredMessageFields } from "../../utils/chatFailure";

// The whole path an answer from history takes to the server: the real thread, the real
// answer and its Share action, the real dialog. Only the network and the parts of an
// answer that are tested where they are made stand in.
const sent = vi.hoisted(() => [] as { url: string; body: unknown }[]);
vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    sent.push({ url, body: init?.body ? JSON.parse(String(init.body)) : null });
    const view = { kind: "message", title: "Grants", taken: "", omitted: 0, hidden: 0, messages: [] };
    return new Response(JSON.stringify(view), { status: 200 });
  }),
}));
let state: Record<string, unknown> = {};
vi.mock("./ChatProvider", () => ({
  useChatState: () => state,
  useChatActions: () => ({ setInput: vi.fn(), focusComposer: vi.fn(), sendMessage: vi.fn(), reloadHistory: vi.fn() }),
}));
vi.mock("../../app/auth", () => ({ useIsAdmin: () => false }));
vi.mock("../../components/ChatRunStatus", () => ({ ChatRunStatus: () => null }));
vi.mock("./EmptyState", () => ({ EmptyState: () => null }));
vi.mock("./RunTimeline", () => ({ RunTimeline: () => null }));
vi.mock("./SourcesAndChecks", () => ({ SourcesAndChecks: () => null }));
vi.mock("./MessageArtifacts", () => ({ MessageArtifacts: () => null }));
vi.mock("../agents/AnsweredBy", () => ({
  AnswererMark: () => null, AnswererName: () => null, MizanMark: () => null, useAnswerer: () => null,
}));
// jsdom lays nothing out, so it has no scrolling.
Element.prototype.scrollTo = vi.fn();

import { ChatThread } from "./ChatThread";

/** A saved row as GET history gives it, read the way ChatProvider reads history. */
function fromHistory(row: { id: number; role: "user" | "assistant"; content: string; metadata?: Record<string, unknown> }): ChatMessage {
  return { id: row.id, role: row.role, ...restoredMessageFields(row.content, row.metadata ?? {}), ts: "" };
}

afterEach(cleanup);

describe("sharing an answer read back from history", () => {
  it("sends the id the app knows it by, never the row's own", async () => {
    state = {
      sessionId: "chat-1",
      messages: [
        fromHistory({ id: 40, role: "user", content: "Which grants?" }),
        fromHistory({ id: 41, role: "assistant", content: "Two.", metadata: { message_id: "m-9", request_id: "r-9" } }),
      ],
      streaming: false,
      thinkingTraces: {},
      recovery: { state: null, refresh: vi.fn() },
    };
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter><ChatThread /></MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Share this answer" }));
    await screen.findByRole("dialog", { name: "Share this answer by link" });
    const preview = sent.find((call) => call.url.endsWith("/shares/preview"));
    expect(preview?.body).toEqual({ chat_id: "chat-1", message_id: "m-9" });
  });
});
