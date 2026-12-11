import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const calls: { url: string; method: string; body: unknown }[] = [];
let listing: Record<string, unknown>;

const row = (id: string, name: string, on: boolean, extra: Record<string, unknown> = {}) => ({
  id, name, transport: "http", status: "connected", enabled: true, usable: true, tools: 3, on, ...extra,
});

function reply(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const path = url.replace(/^.*\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ url: path, method, body });
    if (path.startsWith("/chat/chat-1/connectors") && method === "PUT") {
      const off = new Set((body as { off: string[] }).off);
      listing = { ...listing, readable: true, connectors: (listing.connectors as { id: string }[]).map((c) => ({ ...c, on: !off.has(c.id) })) };
      return reply(listing);
    }
    if (path.startsWith("/chat/chat-1/connectors")) return reply(listing);
    return reply({ detail: "not found" }, 404);
  }),
}));

import { useAuth } from "../../app/auth";
import { ConnectorMenuPanel } from "./ConnectorMenu";
import { ConnectorMenu } from "./ConnectorMenuButton";

function renderWith(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}

describe("the chat's connector menu", () => {
  beforeEach(() => {
    useAuth.setState({ token: "t" });
    listing = {
      session_id: "chat-1", readable: true, total: 3, limit: 50, offset: 0,
      connectors: [
        row("c1", "Linear", true),
        row("c2", "Notion", false),
        row("c3", "Old server", true, { enabled: false, usable: false, status: "disabled" }),
      ],
    };
  });

  afterEach(() => {
    cleanup();
    calls.length = 0;
  });

  it("shows each connector with its switch for this chat", async () => {
    renderWith(<ConnectorMenuPanel chatId="chat-1" />);
    const linear = await screen.findByRole("switch", { name: "Use Linear in this chat" });
    expect(linear.getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("switch", { name: "Use Notion in this chat" }).getAttribute("aria-checked")).toBe("false");
    // Off everywhere: switched on the Connectors page, not here.
    const old = screen.getByRole("switch", { name: "Use Old server in this chat" });
    expect(old.getAttribute("aria-disabled") ?? old.getAttribute("data-disabled")).not.toBeNull();
    expect(screen.getByText("Off on the Connectors page")).toBeTruthy();
  });

  it("switching one off saves the whole set for this chat", async () => {
    renderWith(<ConnectorMenuPanel chatId="chat-1" />);
    fireEvent.click(await screen.findByRole("switch", { name: "Use Linear in this chat" }));
    await waitFor(() => expect(calls.find((call) => call.method === "PUT")?.body).toEqual({ off: ["c1", "c2"] }));
    await waitFor(() => expect(screen.getByRole("switch", { name: "Use Linear in this chat" }).getAttribute("aria-checked")).toBe("false"));
  });

  it("searches by name and says when nothing matches", async () => {
    renderWith(<ConnectorMenuPanel chatId="chat-1" />);
    await screen.findByRole("switch", { name: "Use Linear in this chat" });
    fireEvent.change(screen.getByLabelText("Search your connectors"), { target: { value: "not" } });
    expect(screen.queryByRole("switch", { name: "Use Linear in this chat" })).toBeNull();
    expect(screen.getByRole("switch", { name: "Use Notion in this chat" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search your connectors"), { target: { value: "zzz" } });
    expect(screen.getByText("No connector matches “zzz”.")).toBeTruthy();
  });

  it("says when earlier choices could not be read", async () => {
    listing = { ...listing, readable: false, connectors: (listing.connectors as object[]).map((c) => ({ ...c, on: false })) };
    renderWith(<ConnectorMenuPanel chatId="chat-1" />);
    expect(await screen.findByText(/could not be read/)).toBeTruthy();
  });

  it("before the chat starts, explains that switches come with the first message", () => {
    renderWith(<ConnectorMenuPanel chatId={null} />);
    expect(screen.getByText("Send the first message, then choose which connectors this chat may use.")).toBeTruthy();
    expect(calls).toHaveLength(0);
  });

  it("has no connectors yet: points to adding one", async () => {
    listing = { ...listing, total: 0, connectors: [] };
    renderWith(<ConnectorMenuPanel chatId="chat-1" />);
    expect(await screen.findByText("You have no connectors yet.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Add connectors" }).getAttribute("href")).toBe("/settings/connectors?add=1");
    expect(screen.getByRole("link", { name: "Manage connectors" }).getAttribute("href")).toBe("/settings/connectors");
  });

  it("opens from the + button", async () => {
    renderWith(<ConnectorMenu chatId="chat-1" />);
    fireEvent.click(screen.getByRole("button", { name: "Connectors for this chat" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByRole("switch", { name: "Use Linear in this chat" })).toBeTruthy();
  });
});
