import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AgentVersion } from "../context/api";

const toasts: { type: string; title: string; description?: string }[] = [];
vi.mock("../../components/Toast", () => ({
  addToast: vi.fn((toast: { type: string; title: string; description?: string }) => toasts.push(toast)),
}));
vi.mock("@/components/ui/confirm", () => ({ confirmDialog: vi.fn(async () => true) }));

const version = (n: number, over: Partial<AgentVersion> = {}): AgentVersion => ({
  version: n, at: 1_765_000_000 + n * 60, by: "u1", action: "edited", fields: {}, diff: [], restored_from: null, ...over,
});
let versions: AgentVersion[] = [];
let modelKept = false;
const calls: { method: string; url: string }[] = [];

vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url });
    if (method === "POST") {
      const made = version(versions.length + 1, { action: "restored", restored_from: 1 });
      versions = [made, ...versions];
      return new Response(JSON.stringify({ agent: { id: "a1" }, version: made, model_kept: modelKept }), { status: 200 });
    }
    return new Response(JSON.stringify({ versions, total: versions.length, limit: 20, offset: 0 }), { status: 200 });
  }),
}));

import { AgentHistory } from "./AgentHistory";

function show(props: { onRestored?: () => void } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AgentHistory agentId="a1" userId="u1" {...props} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  versions = [
    version(3, {
      diff: [
        { field: "system_prompt", before: "You are Zaid.", after: "You are Amina." },
        { field: "settings.effort", before: "low", after: "high" },
      ],
    }),
    version(2, { diff: [{ field: "name", before: "Helper", after: "Amina" }] }),
    version(1, { action: "before history" }),
  ];
  modelKept = false;
  toasts.length = 0;
  calls.length = 0;
});
afterEach(cleanup);

describe("AgentHistory", () => {
  it("lists each saved change, newest first, with what changed from what to what", async () => {
    show();
    expect(await screen.findByText("Version 3")).toBeTruthy();
    expect(screen.getByText(/Current/)).toBeTruthy();
    expect(screen.getByText("Instructions")).toBeTruthy();
    expect(screen.getByText(/You are Zaid\./)).toBeTruthy();
    expect(screen.getByText(/You are Amina\./)).toBeTruthy();
    expect(screen.getByText("Effort")).toBeTruthy();
    expect(screen.getByText("Name")).toBeTruthy();
    expect(screen.getByText(/How it was before history began/)).toBeTruthy();
  });

  it("brings back an earlier version after you confirm, as a new version", async () => {
    const restored = vi.fn();
    show({ onRestored: restored });
    const row = (await screen.findByText("Version 2")).closest("li") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: "Restore version 2" }));
    await waitFor(() => expect(restored).toHaveBeenCalled());
    expect(calls.some((call) => call.method === "POST" && call.url.endsWith("/versions/2/restore"))).toBe(true);
    expect(toasts[toasts.length - 1]?.title).toBe("Version 2 is back as version 4");
  });

  it("does not offer to restore the version that is current", async () => {
    show();
    const row = (await screen.findByText("Version 3")).closest("li") as HTMLElement;
    expect(within(row).queryByRole("button", { name: /Restore/ })).toBeNull();
  });

  it("says when the old model could not be brought back", async () => {
    modelKept = true;
    show();
    const row = (await screen.findByText("Version 2")).closest("li") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: "Restore version 2" }));
    await waitFor(() => expect(toasts[toasts.length - 1]?.description).toMatch(/model/));
  });

  it("has an empty state that says when history begins", async () => {
    versions = [];
    show();
    expect(await screen.findByText(/History begins with the next change you save/)).toBeTruthy();
  });
});
