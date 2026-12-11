import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

// "Chat with this agent" goes through the chat's stable actions (useChatActions), as the
// Agents page calls them: the agent must reach the new chat and its first message.

const sent: Record<string, unknown>[] = [];

const reply = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

function serve(url: string, init?: RequestInit): Response {
  const path = url.replace(/^.*\/api/, "");
  const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : undefined;
  if (path === "/chat/stream" && body) {
    sent.push(body);
    const done = { type: "chat_complete", session_id: body.session_id, request_id: body.request_id, response: "Done", message_id: "m-1" };
    return new Response(`event: chat_complete\ndata: ${JSON.stringify(done)}\n\n`, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  }
  if (path === "/providers") return reply({ providers: [{ name: "anthropic", configured: true }], default_model: "m-1" });
  if (path === "/agents") return reply({ agents: [] });
  if (/^\/chat\/[^/?]+\/run-state/.test(path)) return reply({ state: "idle", request: null });
  if (/^\/chat\/[^/?]+$/.test(path)) return reply({ messages: [] });
  return reply({});
}

vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => serve(url, init)),
}));
vi.mock("../../components/Toast", () => ({ addToast: vi.fn() }));

import { ChatProvider, useChatActions, useChatState, type ChatActions } from "../chat/ChatProvider";
import { boundAgentId } from "./agents";

let actions: ChatActions;

function Probe() {
  const state = useChatState();
  const stable = useChatActions();
  useEffect(() => { actions = stable; }, [stable]);
  return <output data-testid="session">{state.sessionId}</output>;
}

const session = () => screen.getByTestId("session").textContent ?? "";

describe("Chat with this agent", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("mizan_token", "t1");
  });

  afterEach(() => {
    cleanup();
    sent.length = 0;
  });

  it("starts a new chat that the chosen agent answers, from the chat's stable actions", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><ChatProvider><Probe /></ChatProvider></QueryClientProvider>);
    await waitFor(() => expect(session()).toMatch(/^session_/));
    const before = session();

    act(() => actions.startNewSession("agent-2"));
    await waitFor(() => expect(session()).not.toBe(before));
    expect(boundAgentId(session())).toBe("agent-2");

    await act(async () => { await actions.sendMessage("Draft a letter"); });
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].agent_id).toBe("agent-2");
  });
});
