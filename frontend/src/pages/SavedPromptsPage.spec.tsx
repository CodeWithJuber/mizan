import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { SavedPrompt } from "../features/context/api";

const toasts: { type: string; title: string }[] = [];
vi.mock("../components/Toast", () => ({
  addToast: vi.fn((toast: { type: string; title: string }) => toasts.push(toast)),
}));
vi.mock("@/components/ui/confirm", () => ({ confirmDialog: vi.fn(async () => true) }));

const chat = { startNewSession: vi.fn(), setInput: vi.fn() };
vi.mock("../features/chat/ChatProvider", () => ({ useChatActions: () => chat }));
const navigate = vi.fn();
vi.mock("react-router-dom", async (original) => ({
  ...(await original<typeof import("react-router-dom")>()),
  useNavigate: () => navigate,
}));

const prompt = (over: Partial<SavedPrompt>): SavedPrompt => ({
  id: "p1", name: "weekly-report", text: "Summarise {{week}} for {{team}}.", variables: ["week", "team"],
  created: 1_765_000_000, updated: 1_765_000_000, ...over,
});
let stored: SavedPrompt[] = [];
let refusal: { code: string; message: string } | null = null;
const calls: { method: string; url: string; body?: unknown }[] = [];

vi.mock("../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, url, body });
    if (url.endsWith("/fill")) {
      const values = body.values as Record<string, string>;
      return new Response(JSON.stringify({ text: `Summarise ${values.week} for ${values.team}.` }), { status: 200 });
    }
    if (method === "POST" || method === "PUT") {
      if (refusal) return new Response(JSON.stringify({ detail: refusal }), { status: 422 });
      const made = prompt({ id: "p9", name: body.name ?? "x", text: body.text ?? "t", variables: [] });
      stored = method === "POST" ? [...stored, made] : stored.map((item) => (url.endsWith(item.id) ? { ...item, ...body } : item));
      return new Response(JSON.stringify(made), { status: 200 });
    }
    if (method === "DELETE") {
      stored = stored.filter((item) => !url.endsWith(item.id));
      return new Response(JSON.stringify({ deleted: "x" }), { status: 200 });
    }
    return new Response(JSON.stringify({ prompts: stored, total: stored.length, limit: 50, offset: 0 }), { status: 200 });
  }),
}));

import SavedPromptsPage from "./SavedPromptsPage";

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}><MemoryRouter><SavedPromptsPage /></MemoryRouter></QueryClientProvider>,
  );
}

beforeEach(() => {
  stored = [prompt({}), prompt({ id: "p2", name: "translate", text: "Translate to Urdu.", variables: [] })];
  refusal = null;
  toasts.length = 0;
  calls.length = 0;
  chat.startNewSession.mockClear();
  chat.setInput.mockClear();
  navigate.mockClear();
});
afterEach(cleanup);

describe("SavedPromptsPage", () => {
  it("lists each prompt by the name you type after the slash, with what it asks for", async () => {
    show();
    expect(await screen.findByText("/weekly-report")).toBeTruthy();
    expect(screen.getByText("/translate")).toBeTruthy();
    expect(screen.getByText("week")).toBeTruthy();
    expect(screen.getByText("team")).toBeTruthy();
  });

  it("saves a new prompt under a name and shows the server's reason when it is refused", async () => {
    show();
    await screen.findByText("/translate");
    fireEvent.click(screen.getByRole("button", { name: "New prompt" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "standup" } });
    fireEvent.change(screen.getByLabelText("Prompt"), { target: { value: "What did I do {{day}}?" } });
    refusal = { code: "prompt_name_taken", message: "You already have /standup" };
    fireEvent.click(screen.getByRole("button", { name: "Save prompt" }));
    expect((await screen.findByRole("alert")).textContent).toContain("You already have /standup");
    refusal = null;
    fireEvent.click(screen.getByRole("button", { name: "Save prompt" }));
    await waitFor(() => expect(toasts[toasts.length - 1]?.title).toBe("/standup saved"));
    expect(calls.some((call) => call.method === "POST" && (call.body as { name: string }).name === "standup")).toBe(true);
  });

  it("opens a new chat with a prompt's words in the composer, nothing sent", async () => {
    show();
    const row = (await screen.findByText("/translate")).closest("li") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: "Use in a new chat: /translate" }));
    await waitFor(() => expect(chat.setInput).toHaveBeenCalledWith("Translate to Urdu."));
    expect(chat.startNewSession).toHaveBeenCalled();
    expect(navigate).toHaveBeenCalledWith("/chat");
  });

  it("asks for each variable first and fills them in", async () => {
    show();
    const row = (await screen.findByText("/weekly-report")).closest("li") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: "Use in a new chat: /weekly-report" }));
    fireEvent.change(await screen.findByLabelText("week"), { target: { value: "week 50" } });
    fireEvent.change(screen.getByLabelText("team"), { target: { value: "Bakers" } });
    fireEvent.click(screen.getByRole("button", { name: "Use in a new chat" }));
    await waitFor(() => expect(chat.setInput).toHaveBeenCalledWith("Summarise week 50 for Bakers."));
    expect(navigate).toHaveBeenCalledWith("/chat");
  });

  it("deletes a prompt after you confirm", async () => {
    show();
    const row = (await screen.findByText("/translate")).closest("li") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: "Delete /translate" }));
    await waitFor(() => expect(screen.queryByText("/translate")).toBeNull());
  });

  it("has an empty state that says what to do", async () => {
    stored = [];
    show();
    expect(await screen.findByText(/No saved prompts yet/)).toBeTruthy();
  });
});
