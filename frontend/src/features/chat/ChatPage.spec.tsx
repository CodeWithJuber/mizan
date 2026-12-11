import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { NavigateOptions } from "react-router-dom";

interface Call { path: string; method: string }

const calls: Call[] = [];
/** Saved history per chat; a chat not listed is new (no messages), `404` is one the server does not know. */
let histories: Record<string, unknown> = {};
/** How the server answers a message sent: refused at once, or a run that is still going. */
let sendAnswer: "refused" | "running" = "refused";

const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function serve(url: string, init?: RequestInit): Response {
  const method = init?.method ?? "GET";
  const path = url.replace(/^.*\/api/, "");
  calls.push({ path, method });
  if (path === "/providers") return reply({ providers: [{ name: "anthropic", configured: true }], default_model: "m-1" });
  if (path === "/debug/status") return reply({ enabled: false });
  if (path === "/agents") return reply({ agents: [] });
  if (/^\/chat\/[^/?]+\/run-state/.test(path)) return reply({ state: "idle", request: null });
  // A message sent into a chat the server does not know: refused in the server's own words
  // (another person's chat), or taken and still running (one's own, deleted elsewhere).
  if (path === "/chat/stream" && method === "POST" && sendAnswer === "refused") {
    return reply({ detail: "Session not found", error: { code: "not_found", status: 404, message: "Session not found" } }, 404);
  }
  const chat = /^\/chat\/([^/?]+)$/.exec(path);
  if (chat && method === "GET") {
    const saved = histories[chat[1]];
    if (saved === 404) return reply({ detail: "Session not found" }, 404);
    return reply(saved ?? { messages: [] });
  }
  return reply({});
}

/**
 * The page's own navigations wait at a gate the test opens, so a test decides whether the
 * switch to the URL's chat lands before the router applies them (as a slow navigation does).
 */
let gate: Promise<void> = Promise.resolve();
let release: () => void = () => {};
const holdNavigations = () => { gate = new Promise((resolve) => { release = resolve; }); };
let router: { navigate: (to: string, options?: NavigateOptions) => Promise<void> } | null = null;
const navigateLater = (to: string, options?: NavigateOptions) => {
  void gate.then(() => act(async () => { await router?.navigate(to, options); }));
};

/** A chat's history answers once the test lets it (a slow server), the request already made. */
let held: Record<string, Promise<void>> = {};
const holdHistory = (sid: string) => {
  let answer: () => void = () => {};
  held[sid] = new Promise((resolve) => { answer = resolve; });
  return () => answer();
};

vi.mock("react-router-dom", async (importOriginal) => ({
  ...(await importOriginal<typeof import("react-router-dom")>()),
  useNavigate: () => navigateLater,
}));
vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    const answer = serve(url, init);
    // A run still going: its stream has not answered yet.
    if (url.endsWith("/chat/stream") && sendAnswer === "running") return new Promise<Response>(() => {});
    await held[/\/chat\/([^/?]+)$/.exec(url)?.[1] ?? ""];
    return answer;
  }),
}));
vi.mock("../../components/Toast", () => ({ addToast: vi.fn() }));
// Not what this spec is about (each has its own spec): the header and the composer.
vi.mock("./ChatHeader", () => ({ ChatHeader: () => null }));
vi.mock("./Composer", () => ({ Composer: () => null }));

import { createMemoryRouter, Outlet, RouterProvider } from "react-router-dom";
import { ChatProvider, useChatActions, useChatState } from "./ChatProvider";
import ChatPage from "./ChatPage";

/** The open chat as the provider holds it, shown on every page, and a way to send into it. */
function Probe() {
  const state = useChatState();
  const { sendMessage } = useChatActions();
  return (
    <div>
      <output data-testid="session">{state.sessionId}</output>
      <output data-testid="streaming">{state.streaming ? "yes" : "no"}</output>
      <ul data-testid="messages">
        {state.messages.map((message) => (
          <li key={String(message.id)}>{message.content}{message.error && <span>{message.error.message}</span>}</li>
        ))}
      </ul>
      <button type="button" onClick={() => void sendMessage("hello there")}>Send hello</button>
    </div>
  );
}

/** The app's shape: one chat provider for every page, as in the shell. */
function renderApp(start: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const memory = createMemoryRouter([
    {
      element: <ChatProvider><Probe /><Outlet /></ChatProvider>,
      children: [
        { path: "/tasks", element: <p>Your tasks</p> },
        { path: "/chat", element: <ChatPage /> },
        { path: "/chat/:sessionId", element: <ChatPage /> },
      ],
    },
  ], { initialEntries: [start] });
  router = memory;
  render(<QueryClientProvider client={client}><RouterProvider router={memory} /></QueryClientProvider>);
  return memory;
}

const session = () => screen.getByTestId("session").textContent ?? "";
const shown = () => within(screen.getByTestId("messages"));
const historyReads = (sid: string) => calls.filter((call) => call.method === "GET" && call.path === `/chat/${sid}`);

describe("ChatPage's address", () => {
  beforeEach(() => {
    // jsdom does not scroll; the thread follows the newest message with scrollTo.
    Element.prototype.scrollTo = () => {};
    localStorage.clear();
    localStorage.setItem("mizan_token", "t1");
    localStorage.setItem("mizan_chat_session_id", "session_a");
    histories = { "chat-cut": { messages: [{ id: "c1", role: "user", content: "Check the three invoices" }] } };
    held = {};
    sendAnswer = "refused";
    gate = Promise.resolve();
  });

  afterEach(() => {
    release();
    cleanup();
    calls.length = 0;
    router = null;
  });

  it.each([
    ["a new chat", false],
    ["another chat with messages", true],
  ])("opening a chat from another page keeps its address when the switch lands first (%s open)", async (_, busy) => {
    if (busy) histories.session_a = { messages: [{ id: "a1", role: "user", content: "From chat a" }] };
    const app = renderApp(busy ? "/chat/session_a" : "/tasks");
    if (busy) {
      await shown().findByText("From chat a");
      await act(async () => { await app.navigate("/tasks"); });
    } else {
      await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));
    }

    holdNavigations();
    await act(async () => { await app.navigate("/chat/chat-cut"); });
    // The switch lands (its history is read and shown) before the router applies anything.
    expect(await shown().findByText("Check the three invoices")).toBeTruthy();
    release();

    await waitFor(() => expect(app.state.location.pathname).toBe("/chat/chat-cut"));
    // Nothing the page asked for while switching moves the address afterwards either.
    await act(async () => { await gate; });
    expect(app.state.location.pathname).toBe("/chat/chat-cut");
    expect(session()).toBe("chat-cut");
  });

  it("a chat the server does not know (gone, or someone else's) ends at /chat with the new chat's greeting", async () => {
    histories["chat-gone"] = 404;
    const app = renderApp("/tasks");
    await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));

    await act(async () => { await app.navigate("/chat/chat-gone"); });
    await waitFor(() => expect(historyReads("chat-gone")).toHaveLength(1));

    await waitFor(() => expect(app.state.location.pathname).toBe("/chat"));
    expect(await screen.findByText("Assalamu alaikum")).toBeTruthy();
    expect(screen.queryByText("Could not load this chat")).toBeNull();
    expect(shown().queryAllByRole("listitem")).toHaveLength(0);
  });

  it("after a chat the server does not know, the chat open is a new one, so a first message never goes to that id", async () => {
    histories["chat-gone"] = 404;
    const app = renderApp("/tasks");
    await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));

    await act(async () => { await app.navigate("/chat/chat-gone"); });
    await waitFor(() => expect(app.state.location.pathname).toBe("/chat"));
    await waitFor(() => expect(session()).not.toBe("chat-gone"));
    expect(session()).not.toBe("session_a");
    expect(await screen.findByText("Assalamu alaikum")).toBeTruthy();
  });

  it("a chat the server does not know, answered after the person left the chat page, leaves them where they went", async () => {
    histories["chat-gone"] = 404;
    const answer = holdHistory("chat-gone");
    const app = renderApp("/tasks");
    await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));

    await act(async () => { await app.navigate("/chat/chat-gone"); });
    await waitFor(() => expect(historyReads("chat-gone")).toHaveLength(1));
    await act(async () => { await app.navigate("/tasks"); });
    expect(await screen.findByText("Your tasks")).toBeTruthy();

    // The 404 arrives once the person is on the Tasks home.
    answer();
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 200)); });
    expect(app.state.location.pathname).toBe("/tasks");
    expect(screen.getByText("Your tasks")).toBeTruthy();
  });

  it("a message sent while a chat the server does not know is still loading stays, and its run goes on", async () => {
    histories["chat-gone"] = 404;
    sendAnswer = "running";
    const answer = holdHistory("chat-gone");
    const app = renderApp("/tasks");
    await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));

    await act(async () => { await app.navigate("/chat/chat-gone"); });
    await waitFor(() => expect(historyReads("chat-gone")).toHaveLength(1));
    // Sent before the 404 arrives (the server takes it: one's own chat, deleted elsewhere).
    await act(async () => { screen.getByRole("button", { name: "Send hello" }).click(); });
    expect(await shown().findByText("hello there")).toBeTruthy();
    await waitFor(() => expect(calls.filter((call) => call.path === "/chat/stream")).toHaveLength(1));

    answer();
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 200)); });
    expect(shown().getByText("hello there")).toBeTruthy();
    expect(screen.getByTestId("streaming").textContent).toBe("yes");
    expect(session()).toBe("chat-gone");
    expect(app.state.location.pathname).toBe("/chat/chat-gone");
  });

  it("a message sent while a chat the server does not know is still loading stays, with the server's words", async () => {
    histories["chat-gone"] = 404;
    const answer = holdHistory("chat-gone");
    const app = renderApp("/tasks");
    await waitFor(() => expect(historyReads("session_a")).toHaveLength(1));

    await act(async () => { await app.navigate("/chat/chat-gone"); });
    await waitFor(() => expect(historyReads("chat-gone")).toHaveLength(1));
    // Sent before the 404 arrives: the server refuses it in its own words.
    await act(async () => { screen.getByRole("button", { name: "Send hello" }).click(); });
    expect(await shown().findByText("hello there")).toBeTruthy();
    expect(await shown().findByText("Session not found")).toBeTruthy();

    answer();
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 200)); });
    // The person's message and the refusal are still what the page shows, in that chat.
    expect(shown().getByText("hello there")).toBeTruthy();
    expect(shown().getByText("Session not found")).toBeTruthy();
    expect(session()).toBe("chat-gone");
    expect(app.state.location.pathname).toBe("/chat/chat-gone");
  });
});
