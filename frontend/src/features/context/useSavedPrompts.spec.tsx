import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { SavedPrompt } from "./api";

const prompt = (over: Partial<SavedPrompt>): SavedPrompt => ({
  id: "p1", name: "weekly-report", text: "Summarise {{week}} for {{team}}.", variables: ["week", "team"],
  created: 1, updated: 1, ...over,
});
const stored = [prompt({}), prompt({ id: "p2", name: "translate", text: "Translate to Urdu.", variables: [] })];

vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async () =>
    new Response(JSON.stringify({ prompts: stored, total: 2, limit: 50, offset: 0 }), { status: 200 })),
}));

import { promptItems, useSavedPrompts } from "./useSavedPrompts";

afterEach(cleanup);

describe("promptItems", () => {
  it("offers the prompts whose name starts with what was typed after the slash", () => {
    expect(promptItems(stored, "/we").map((item) => item.name)).toEqual(["/weekly-report"]);
    expect(promptItems(stored, "/").map((item) => item.name)).toEqual(["/translate", "/weekly-report"]);
    expect(promptItems(stored, "/zzz")).toEqual([]);
  });

  it("describes each by the start of its words and says what it asks for", () => {
    const [item] = promptItems(stored, "/week");
    expect(item.description).toBe("Summarise {{week}} for {{team}}. · asks for week, team");
    expect(item.prompt).toBe(true);
  });
});

describe("useSavedPrompts", () => {
  it("gives the person's prompts once loaded", async () => {
    function Probe() {
      const { prompts, loaded } = useSavedPrompts();
      return <p>{loaded ? prompts.map((item) => item.name).join(",") : "loading"}</p>;
    }
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>);
    expect(await screen.findByText("weekly-report,translate")).toBeTruthy();
  });
});
