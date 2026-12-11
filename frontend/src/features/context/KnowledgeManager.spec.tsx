import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { KnowledgeFile } from "./api";

const toasts: { type: string; title: string; description?: string }[] = [];
vi.mock("../../components/Toast", () => ({
  addToast: vi.fn((toast: { type: string; title: string; description?: string }) => toasts.push(toast)),
}));
vi.mock("@/components/ui/confirm", () => ({ confirmDialog: vi.fn(async () => true) }));

const file = (over: Partial<KnowledgeFile>): KnowledgeFile => ({
  id: "f1", scope: "me", name: "handbook.pdf", kind: "pdf", size: 2_400_000, chars: 5000, chunks: 7,
  truncated: false, status: "ready", error: null, created: 1_765_000_000, updated: 1_765_000_000, ...over,
});
const usage = { files: 2, bytes: 3_000_000, chars: 9000, limits: { files: 100, mb: 100, chars: 3_000_000 } };

let listed: KnowledgeFile[] = [];
let refuse: { status: number; code: string; message: string } | null = null;
const calls: { method: string; url: string; body?: unknown }[] = [];

vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: init?.body });
    if (method === "POST" && url.endsWith("/reindex")) {
      listed = listed.map((item) => ({ ...item, status: "ready", error: null }));
      return new Response(JSON.stringify(listed[0]), { status: 200 });
    }
    if (method === "POST") {
      if (refuse) {
        return new Response(JSON.stringify({ detail: { code: refuse.code, message: refuse.message } }), {
          status: refuse.status,
        });
      }
      listed = [file({ id: "f9", name: "rota.md", kind: "markdown" }), ...listed];
      return new Response(JSON.stringify({ file: listed[0], duplicate: false }), { status: 200 });
    }
    if (method === "DELETE") {
      listed = listed.filter((item) => !url.endsWith(item.id));
      return new Response(JSON.stringify({ deleted: "x" }), { status: 200 });
    }
    return new Response(JSON.stringify({ files: listed, total: listed.length, limit: 20, offset: 0, usage }), {
      status: 200,
    });
  }),
}));

import { KnowledgeManager } from "./KnowledgeManager";

function show(props: { scope: string | null } = { scope: null }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <KnowledgeManager {...props} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  listed = [file({}), file({ id: "f2", name: "ovens.md", kind: "markdown", scope: "agent:a1", size: 900 })];
  refuse = null;
  toasts.length = 0;
  calls.length = 0;
});
afterEach(cleanup);

describe("KnowledgeManager", () => {
  it("lists each file with where it is used and how much of your limits they take", async () => {
    show();
    expect(await screen.findByText("handbook.pdf")).toBeTruthy();
    expect(screen.getByText("ovens.md")).toBeTruthy();
    expect(screen.getByText(/Every chat/)).toBeTruthy();
    expect(screen.getByText(/One agent/)).toBeTruthy();
    expect(screen.getByText(/2 of 100 files/)).toBeTruthy();
    expect(screen.getByText(/2\.9 of 100 MB/)).toBeTruthy();
  });

  it("asks for one scope only when given one", async () => {
    show({ scope: "project:p1" });
    await screen.findByText("handbook.pdf");
    expect(calls[0].url).toContain("scope=project%3Ap1");
  });

  it("uploads to the scope it is for and shows the new file", async () => {
    show({ scope: "agent:a1" });
    await screen.findByText("handbook.pdf");
    const input = screen.getByLabelText("Add a file") as HTMLInputElement;
    const upload = new File(["rota"], "rota.md", { type: "text/markdown" });
    fireEvent.change(input, { target: { files: [upload] } });
    expect(await screen.findByText("rota.md")).toBeTruthy();
    const post = calls.find((call) => call.method === "POST");
    expect(post?.body instanceof FormData ? post.body.get("scope") : null).toBe("agent:a1");
    expect(toasts[toasts.length - 1]?.title).toBe("rota.md added");
  });

  it("says why a file was refused and what to do", async () => {
    refuse = { status: 413, code: "knowledge_full", message: "You keep 100 files at most: remove one first" };
    show();
    await screen.findByText("handbook.pdf");
    fireEvent.change(screen.getByLabelText("Add a file"), {
      target: { files: [new File(["x"], "more.txt", { type: "text/plain" })] },
    });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("You keep 100 files at most: remove one first");
  });

  it("removes a file after you confirm, and shows the list as it is", async () => {
    show();
    const row = (await screen.findByText("handbook.pdf")).closest("li") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: "Remove handbook.pdf" }));
    await waitFor(() => expect(screen.queryByText("handbook.pdf")).toBeNull());
    expect(calls.some((call) => call.method === "DELETE" && call.url.endsWith("/f1"))).toBe(true);
  });

  it("shows a failed file's reason and reads it again on request", async () => {
    listed = [file({ status: "failed", error: "This PDF could not be opened" })];
    show();
    expect(await screen.findByText("This PDF could not be opened")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Read handbook.pdf again" }));
    await waitFor(() => expect(screen.queryByText("This PDF could not be opened")).toBeNull());
  });

  it("notes a file whose text was cut, and has an empty state with a next step", async () => {
    listed = [file({ truncated: true })];
    show();
    expect(await screen.findByText(/only its first part is kept/i)).toBeTruthy();
    cleanup();
    listed = [];
    show();
    expect(await screen.findByText(/No files yet/)).toBeTruthy();
  });

  it("offers a way to try again when the list cannot be loaded", async () => {
    const { authFetch } = await import("../../utils/authFetch");
    vi.mocked(authFetch).mockResolvedValueOnce(new Response("{}", { status: 500 }));
    show();
    expect(await screen.findByText(/could not be loaded/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("handbook.pdf")).toBeTruthy();
  });
});
