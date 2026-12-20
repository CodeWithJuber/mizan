import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

interface Call { path: string; method: string; body?: Record<string, unknown>; auth?: string }

const calls: Call[] = [];
/** Saved history per chat; a chat not listed is new (no messages), `404` is gone. */
let histories: Record<string, unknown> = {};
/** Open chat streams, in the order they were sent; `finish` ends one with its answer. */
const streams: { body: Record<string, unknown>; finish: (answer: string) => void }[] = [];
/** Run states the server reports next, one per read; once empty, the chat is idle. */
let runStates: unknown[] = [];

const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function openStream(body: Record<string, unknown>): Response {
  let push: ReadableStreamDefaultController<Uint8Array> | null = null;
  const stream = new ReadableStream<Uint8Array>({ start: (controller) => { push = controller; } });
  streams.push({
    body,
    finish: (answer) => {
      const event = { type: "chat_complete", session_id: body.session_id, request_id: body.request_id, response: answer, message_id: `m-${streams.length}` };
      push?.enqueue(new TextEncoder().encode(`event: chat_complete\ndata: ${JSON.stringify(event)}\n\n`));
      push?.close();
    },
  });
  return new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

function serve(url: string, init?: RequestInit): Response {
  const method = init?.method ?? "GET";
  const path = url.replace(/^.*\/api/, "");
  const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : undefined;
  const auth = (init?.headers as Record<string, string> | undefined)?.Authorization;
  calls.push({ path, method, body, auth });
  if (path === "/providers") return reply({ providers: [{ name: "anthropic", configured: true }], default_model: "m-1" });
  if (path === "/debug/status") return reply({ enabled: false });
  if (path === "/agents") return reply({ agents: [] });
  if (path === "/chat/stream" && body) return openStream(body);
  const runState = /^\/chat\/([^/?]+)\/run-state/.exec(path);
  if (runState) return reply(runStates.shift() ?? { state: "idle", request: null });
  if (/^\/chat\/[^/]+\/stop$/.test(path)) return reply({ stopped: true, request_id: body?.request_id });
  const chat = /^\/chat\/([^/?]+)$/.exec(path);
  if (chat && method === "DELETE") return reply({ removed: { messages: 2 }, checked: 1, traces: 0 });
  if (chat && method === "GET") {
    const saved = histories[chat[1]];
    if (saved === 404) return reply({ detail: "Not found" }, 404);
    return reply(saved ?? { messages: [] });
  }
  return reply({});
}

vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => serve(url, init)),
}));
vi.mock("../../components/ui/confirm", () => ({ confirmDialog: vi.fn(async () => true) }));
vi.mock("../../components/Toast", () => ({ addToast: vi.fn() }));

import { signIn } from "../../app/auth";
import { ChatProvider, useChatActions, useChatState, type ChatActions } from "./ChatProvider";

/** Shows the chat's state and hands its (stable) actions to the test once. */
function Probe({ onActions }: { onActions: (actions: ChatActions) => void }) {
  const state = useChatState();
  const actions = useChatActions();
  renders.push({ sid: state.sessionId, messages: state.messages.length, loading: state.historyLoading });
  useEffect(() => onActions(actions), [actions, onActions]);
  return (
    <div>
      <output data-testid="session">{state.sessionId}</output>
      <output data-testid="streaming">{String(state.streaming)}</output>
      <output data-testid="waiting">{state.steerWaiting}</output>
      <ul aria-label="queued">{state.steerQueue.map((item) => <li key={item.id} data-id={item.id}>{item.content}</li>)}</ul>
      <output data-testid="recovery">{state.recovery.state?.state ?? "none"}</output>
      <ul>{state.messages.map((message) => <li key={String(message.id)}>{message.content}</li>)}</ul>
    </div>
  );
}

let actions: ChatActions;
/** What each render showed: a chat with no messages must say it is loading (#116). */
let renders: Array<{ sid: string; messages: number; loading: boolean }> = [];
/** Renders of `sid` that would show the new-chat greeting instead of "Loading chat…". */
const greetingFlashes = (sid: string) => renders.filter((r) => r.sid === sid && r.messages === 0 && !r.loading);
const keep = (next: ChatActions) => { actions = next; };

function renderChat() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ChatProvider><Probe onActions={keep} /></ChatProvider>
    </QueryClientProvider>,
  );
}

const session = () => screen.getByTestId("session").textContent ?? "";
const historyReads = (sid: string) => calls.filter((call) => call.method === "GET" && call.path === `/chat/${sid}`);

describe("ChatProvider", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("mizan_token", "t1");
    localStorage.setItem("mizan_chat_session_id", "session_a");
    histories = {};
    runStates = [];
    renders = [];
  });

  afterEach(() => {
    cleanup();
    calls.length = 0;
    streams.length = 0;
  });

  it("opens the last chat with its saved messages", async () => {
    histories.session_a = { messages: [{ id: "m1", role: "user", content: "Salam" }, { id: "m2", role: "assistant", content: "Wa alaikum salam" }] };
    renderChat();
    expect(await screen.findByText("Wa alaikum salam")).toBeTruthy();
    expect(session()).toBe("session_a");
    expect(historyReads("session_a")[0].auth).toBe("Bearer t1");
  });

  it("checks the restored chat's last run against its saved history", async () => {
    histories.session_a = { messages: [{ id: "m1", role: "user", content: "Salam" }] };
    renderChat();
    await waitFor(() => expect(screen.getByTestId("recovery").textContent).toBe("idle"));
    // The first read opens the chat; the second is the run check reading the saved history.
    expect(historyReads("session_a")).toHaveLength(2);
    expect(calls.some((call) => call.path.startsWith("/chat/session_a/run-state"))).toBe(true);
  });

  it("starts a new chat when the stored one is gone from the server", async () => {
    localStorage.setItem("mizan_chat_session_id", "session_gone");
    histories.session_gone = 404;
    renderChat();
    await waitFor(() => expect(session()).not.toBe("session_gone"));
    expect(session()).toMatch(/^session_/);
    expect(localStorage.getItem("mizan_chat_session_id")).toBe(session());
  });

  it("switches to another chat, and reloading reads the chat now open", async () => {
    histories.session_b = { messages: [{ id: "b1", role: "user", content: "From chat b" }] };
    renderChat();
    await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));
    await act(async () => { await actions.switchSession("session_b"); });
    expect(await screen.findByText("From chat b")).toBeTruthy();
    expect(session()).toBe("session_b");
    expect(localStorage.getItem("mizan_chat_session_id")).toBe("session_b");
    await waitFor(() => expect(screen.getByTestId("recovery").textContent).toBe("idle"));
    const before = historyReads("session_b").length;
    act(() => actions.reloadHistory());
    await waitFor(() => expect(historyReads("session_b")).toHaveLength(before + 1));
    expect(historyReads("session_a")).toHaveLength(1);
  });

  it("says it is loading, never shows an empty chat, while the last chat opens (#116)", async () => {
    histories.session_a = { messages: [{ id: "m1", role: "user", content: "Salam" }] };
    renderChat();
    await screen.findByText("Salam");
    expect(greetingFlashes("session_a")).toEqual([]);
  });

  it("says it is loading, never shows an empty chat, while another chat opens (#116)", async () => {
    histories.session_a = { messages: [{ id: "a1", role: "user", content: "From chat a" }] };
    histories.session_b = { messages: [{ id: "b1", role: "user", content: "From chat b" }] };
    renderChat();
    await screen.findByText("From chat a");
    await act(async () => { await actions.switchSession("session_b"); });
    expect(await screen.findByText("From chat b")).toBeTruthy();
    expect(greetingFlashes("session_b")).toEqual([]);
  });

  it("starts a new, empty chat under a new id", async () => {
    histories.session_a = { messages: [{ id: "m1", role: "user", content: "Salam" }] };
    renderChat();
    await screen.findByText("Salam");
    act(() => actions.startNewSession());
    await waitFor(() => expect(session()).not.toBe("session_a"));
    const fresh = session();
    expect(screen.queryByText("Salam")).toBeNull();
    expect(localStorage.getItem("mizan_chat_session_id")).toBe(fresh);
    act(() => actions.reloadHistory());
    await waitFor(() => expect(historyReads(fresh)).toHaveLength(1));
  });

  it("deleting the open chat erases it and opens a new chat", async () => {
    histories.session_a = { messages: [{ id: "m1", role: "user", content: "Salam" }] };
    renderChat();
    await screen.findByText("Salam");
    let deleted = false;
    await act(async () => { deleted = await actions.deleteSession("session_a"); });
    expect(deleted).toBe(true);
    expect(calls.some((call) => call.method === "DELETE" && call.path === "/chat/session_a")).toBe(true);
    await waitFor(() => expect(session()).not.toBe("session_a"));
    expect(screen.queryByText("Salam")).toBeNull();
  });

  it("after another person signs in, opens a new chat and reads it with their token", async () => {
    histories.session_a = { messages: [{ id: "m1", role: "user", content: "Salam" }] };
    renderChat();
    await screen.findByText("Salam");
    act(() => signIn("t2"));
    await waitFor(() => expect(session()).not.toBe("session_a"));
    const fresh = session();
    expect(screen.queryByText("Salam")).toBeNull();
    await waitFor(() => expect(historyReads(fresh).map((call) => call.auth)).toEqual(["Bearer t2"]));
  });

  it("loads the older page before the oldest message shown", async () => {
    histories.session_a = { messages: [{ id: "m7", role: "user", content: "Salam" }], has_more: true };
    renderChat();
    await screen.findByText("Salam");
    // The actions were handed out on the first render, before any message was loaded.
    await act(async () => { await actions.loadOlderHistory(); });
    expect(calls.some((call) => call.path === "/chat/session_a?limit=50&before=m7")).toBe(true);
  });

  it("sends a message kept for later, with the words typed, once the run ends", async () => {
    renderChat();
    await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));
    let first: Promise<void> | undefined;
    act(() => { first = actions.sendMessage("first question"); });
    await waitFor(() => expect(streams).toHaveLength(1));
    expect(screen.getByTestId("streaming").textContent).toBe("true");
    act(() => actions.setInput("and a second one"));
    await act(async () => { await actions.steerMessage("later"); });
    expect(screen.getByTestId("waiting").textContent).toBe("1");
    expect(streams).toHaveLength(1);
    await act(async () => {
      streams[0].finish("First answer");
      await first;
    });
    await waitFor(() => expect(streams).toHaveLength(2));
    expect(streams[0].body).toMatchObject({ session_id: "session_a", content: "first question" });
    expect(streams[1].body).toMatchObject({ session_id: "session_a", content: "and a second one" });
    expect(screen.getByTestId("waiting").textContent).toBe("0");
    await act(async () => { streams[1].finish("Second answer"); });
    expect(await screen.findByText("Second answer")).toBeTruthy();
  });

  it("lists a message waiting for the run, and a removed one is never sent", async () => {
    renderChat();
    await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));
    let first: Promise<void> | undefined;
    act(() => { first = actions.sendMessage("first question"); });
    await waitFor(() => expect(streams).toHaveLength(1));
    act(() => actions.setInput("never mind this"));
    await act(async () => { await actions.steerMessage("later"); });
    const queued = screen.getByRole("list", { name: "queued" });
    expect(queued.textContent).toBe("never mind this");
    const id = Number((queued.firstElementChild as HTMLElement).dataset.id);
    act(() => actions.removeQueued(id));
    expect(screen.getByRole("list", { name: "queued" }).textContent).toBe("");
    expect(screen.getByTestId("waiting").textContent).toBe("0");
    await act(async () => {
      streams[0].finish("First answer");
      await first;
    });
    expect(await screen.findByText("First answer")).toBeTruthy();
    expect(streams).toHaveLength(1);
  });

  it("Stop ends the run at once: no 'still working' notice, and Send stays open while the server finishes stopping", async () => {
    renderChat();
    await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));
    act(() => { void actions.sendMessage("first question"); });
    await waitFor(() => expect(streams).toHaveLength(1));
    const requestId = String(streams[0].body.request_id);
    // The server takes a moment to cancel: its run reads as active twice, then stopped.
    const request = { session_id: "session_a", request_id: requestId, status: "running", phase: "agent_execution" };
    runStates = [
      { state: "active", request, history_saved: null },
      { state: "active", request, history_saved: null },
      { state: "terminal", request: { ...request, status: "cancelled" }, history_saved: true },
    ];
    act(() => actions.stopGeneration());
    expect(screen.getByTestId("streaming").textContent).toBe("false");
    await waitFor(() => expect(calls.some((call) => call.path === "/chat/session_a/stop")).toBe(true));
    // Sending is never paused behind a run the person stopped.
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.getByTestId("recovery").textContent).not.toBe("active");
    act(() => { void actions.sendMessage("second question"); });
    await waitFor(() => expect(streams).toHaveLength(2));
    expect(streams[1].body).toMatchObject({ content: "second question" });
    expect(screen.getByTestId("recovery").textContent).not.toBe("active");
  });
});
