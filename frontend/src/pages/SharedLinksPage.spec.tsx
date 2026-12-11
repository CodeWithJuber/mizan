import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Share } from "../features/share/api";

const toasts: { type: string; title: string; description?: string }[] = [];
vi.mock("../components/Toast", () => ({
  addToast: vi.fn((toast: { type: string; title: string; description?: string }) => toasts.push(toast)),
}));
vi.mock("@/components/ui/confirm", () => ({ confirmDialog: vi.fn(async () => true) }));

const share: Share = {
  id: "s".repeat(32), kind: "chat", chat_id: "chat-1", message_id: null, file_id: null, title: "Invoices",
  created: "2026-12-11T10:00:00+00:00", updated: "2026-12-11T10:00:00+00:00", expires: null, expired: false,
  views: 0, messages: 2,
};
let listed: Share[] = [];
const calls: string[] = [];

vi.mock("../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push(method);
    if (method === "DELETE") {
      listed = []; // the server turned it off before its receipt failed
      const detail = { code: "receipt_failed", message: "The link is turned off, but its receipt could not be written." };
      return new Response(JSON.stringify({ detail }), { status: 503 });
    }
    return new Response(JSON.stringify({ shares: listed, total: listed.length, limit: 20, offset: 0 }), { status: 200 });
  }),
}));

import SharedLinksPage from "./SharedLinksPage";

beforeEach(() => {
  listed = [share];
  toasts.length = 0;
  calls.length = 0;
});
afterEach(cleanup);

describe("SharedLinksPage", () => {
  it("says a link turned off without its receipt is off, and shows the list as it is", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><SharedLinksPage /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Turn off" }));
    await waitFor(() => expect(toasts).toHaveLength(1));
    expect(toasts[0]).toEqual({
      type: "warning",
      title: "Link turned off",
      description: "The link is turned off, but its receipt could not be written.",
    });
    expect(await screen.findByText(/No shared links yet/)).toBeTruthy();
    expect(calls).toEqual(["GET", "DELETE", "GET"]);
  });
});
