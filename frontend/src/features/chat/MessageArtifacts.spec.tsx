import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Artifact } from "../../types";

const state: { artifacts: Artifact[] } = { artifacts: [] };
vi.mock("./ChatProvider", () => ({
  useChatState: () => state,
  useChatActions: () => ({ setShowArtifacts: vi.fn() }),
}));

const { MessageArtifacts } = await import("./MessageArtifacts");

function show(ids: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MessageArtifacts ids={ids} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("MessageArtifacts", () => {
  it("shows a finished file as a card with its downloads", async () => {
    state.artifacts = [{ id: "f1", session_id: "c", title: "Q3 plan", kind: "markdown", versions: [] }];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        expect(url).toContain("/files/f1");
        return new Response(
          JSON.stringify({
            file: {
              id: "f1", title: "Q3 plan", kind: "file", format: "slides", session_id: "c", created_at: "",
              content_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
              size: 2048, filename: "Q3-plan.pptx", forms: ["pptx", "html"], sizes: { pptx: 2048, html: 900 },
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }),
    );
    show(["f1"]);
    expect(await screen.findByRole("button", { name: "Download Q3 plan as PowerPoint (.pptx)" })).toBeTruthy();
    expect(screen.getByText("Slide deck · 2.0 KB")).toBeTruthy();
  });

  it("keeps the open button for an artifact that is not a file", async () => {
    state.artifacts = [{ id: "a1", session_id: "c", title: "Notes", kind: "markdown", versions: [] }];
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 404 })));
    show(["a1"]);
    expect(await screen.findByRole("button", { name: /Notes/ })).toBeTruthy();
    expect(screen.queryByText(/Slide deck/)).toBeNull();
  });

  it("asks nothing about code, a page or an image", () => {
    state.artifacts = [{ id: "c1", session_id: "c", title: "main.py", kind: "code", versions: [] }];
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    show(["c1"]);
    expect(screen.getByRole("button", { name: /main\.py/ })).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });
});
