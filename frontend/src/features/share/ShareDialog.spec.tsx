import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

let preview: Record<string, unknown> = {};
const calls: { url: string; method: string }[] = [];

vi.mock("../../components/Toast", () => ({ addToast: vi.fn() }));
vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, method: init?.method ?? "GET" });
    return new Response(JSON.stringify(preview), { status: 200 });
  }),
}));

import { ShareDialog } from "./ShareDialog";

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ShareDialog open onOpenChange={() => undefined} target={{ chatId: "chat-1" }} />
    </QueryClientProvider>,
  );
}

function snapshot(hidden: number) {
  return {
    kind: "chat",
    title: "Grants",
    taken: "2026-12-11T10:00:00+00:00",
    omitted: 0,
    hidden,
    messages: [
      { role: "user", text: "Which grants?", at: "" },
      { role: "assistant", text: "Your key is [redacted:github_token].", at: "" },
    ],
  };
}

beforeEach(() => {
  calls.length = 0;
});
afterEach(cleanup);

describe("ShareDialog", () => {
  it("says how many values the copy hides before the link is made", async () => {
    preview = snapshot(2);
    show();
    expect(
      await screen.findByText(
        "2 values that look like keys, codes or private links are hidden in this copy: they read [redacted…].",
      ),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: /Create link/ })).toBeTruthy();
    expect(calls.map((call) => call.method)).toEqual(["POST"]); // the preview only: nothing made yet
  });

  it("says nothing about hidden values when none were hidden", async () => {
    preview = snapshot(0);
    show();
    await screen.findByText("Which grants?");
    expect(screen.queryByText(/hidden in this copy/)).toBeNull();
  });
});
