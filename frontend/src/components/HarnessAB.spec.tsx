import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

vi.mock("./ui/confirm", () => ({ confirmDialog: vi.fn(async () => true) }));

import { ApiError } from "../hooks/useApi";
import type { ApiClient } from "../types";
import HarnessAB from "./HarnessAB";

const estimate = { tasks: 30, repeats: 1, lite: true, runs: 60, cost_usd: 0.6, model_calls: 150, basis: "the latest AGI-test run" };

const arm = (name: string, digest: string | null, passed: number) => ({
  profile: { name, digest },
  attempts: 30,
  passed,
  rate: passed / 30,
  interval: [passed / 30 - 0.15, passed / 30 + 0.15],
  errors: name === "current" ? 2 : 0,
  pass_at_k: { "1": passed / 30 },
  input_tokens: 12000,
  output_tokens: 3400,
  cost_usd: 0.31,
  model_calls: 75,
});

const finished = {
  id: "run1",
  created_at: 1_765_000_000,
  status: "complete",
  model: "vendor-model-8",
  repeats: 1,
  blocks: ["coding"],
  lite: true,
  a: { name: "current", digest: null },
  b: { name: "fast", digest: "b".repeat(64) },
  decision: "B better",
  fingerprint: "d".repeat(64),
  error: null,
};

const detail = {
  ...finished,
  result: {
    model: "vendor-model-8",
    tasks: [{ id: "exact-1", block: "coding" }],
    repeats: 1,
    lite: true,
    arms: { A: arm("current", null, 12), B: arm("fast", "b".repeat(64), 21) },
    pairs: { b_wins: 9, a_wins: 0, ties: 21 },
    decision: { decision: "B better", e_b: 102.4, e_a: 0.002, threshold: 40, alpha: 0.05 },
    fingerprint: { A: { digest: "1".repeat(64) }, B: { digest: "2".repeat(64) }, digest: "d".repeat(64) },
    results: [],
  },
};

function client({
  profiles = [{ name: "fast", match: "vendor-model-mini-*", digest: "b".repeat(64) }],
  runs = [] as Record<string, unknown>[],
  estimateError = null as Error | null,
} = {}) {
  const posts: { path: string; body?: Record<string, unknown> }[] = [];
  const gets: string[] = [];
  const api = {
    get: vi.fn(async (path: string) => {
      gets.push(path);
      if (path === "/harness/profiles") return { profiles, readable: true, error: null, settings: [], levels: [] };
      if (path.startsWith("/imtihan/ab/estimate")) {
        if (estimateError) throw estimateError;
        return estimate;
      }
      if (path === "/imtihan/ab/runs") return { runs };
      if (path === "/imtihan/ab/runs/run1") return detail;
      throw new ApiError(404, "No such A/B test");
    }),
    post: vi.fn(async (path: string, body?: Record<string, unknown>) => {
      posts.push({ path, body });
      return { id: "run2", status: "running" };
    }),
  } as unknown as ApiClient;
  return { api, posts, gets };
}

describe("HarnessAB", () => {
  afterEach(cleanup);

  it("compares the current harness with the first saved profile on the lite set, priced before it starts", async () => {
    const { api, gets } = client();
    render(<HarnessAB api={api} blocks={["coding"]} />);
    expect(
      await screen.findByText(
        "30 tasks × 1 attempt × 2 profiles = 60 MIZAN runs; about $0.60 and 150 model calls, priced from the latest AGI-test run.",
      ),
    ).toBeTruthy();
    expect(screen.getByLabelText("Profile A").textContent).toContain("Current harness");
    expect(screen.getByLabelText("Profile B").textContent).toContain("fast (vendor-model-mini-*)");
    expect(screen.getByLabelText("Tasks").textContent).toContain("Lite set");
    expect(gets).toContain("/imtihan/ab/estimate?repeats=1");
    expect(await screen.findByText(/No A\/B test yet/)).toBeTruthy();
  });

  it("starts the test with the two profiles after asking", async () => {
    const { api, posts } = client();
    render(<HarnessAB api={api} blocks={["coding"]} />);
    await screen.findByText(/60 MIZAN runs/);
    fireEvent.click(screen.getByRole("button", { name: "Start the A/B test" }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual({ path: "/imtihan/ab", body: { a: "current", b: "fast", repeats: 1 } });
  });

  it("will not compare a harness with itself", async () => {
    const { api } = client({ profiles: [] });
    render(<HarnessAB api={api} blocks={["coding"]} />);
    expect(await screen.findByText(/Choose two different profiles/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Start the A/B test" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("names the problem when the test cannot be priced", async () => {
    const { api } = client({ estimateError: new ApiError(409, "Lite task exact-3 changed on disk") });
    render(<HarnessAB api={api} blocks={["coding"]} />);
    expect((await screen.findByRole("alert")).textContent).toContain("Lite task exact-3 changed on disk");
    expect((screen.getByRole("button", { name: "Start the A/B test" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows a running test's progress and cancels it", async () => {
    const running = { ...finished, id: "run2", status: "running", decision: null, progress: { done: 12, total: 60, current: "exact-4" } };
    const { api, posts } = client({ runs: [running] });
    render(<HarnessAB api={api} blocks={["coding"]} />);
    expect(await screen.findByText("12 / 60 · exact-4")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel the A/B test" }));
    await waitFor(() => expect(posts.map((post) => post.path)).toContain("/imtihan/ab/runs/run2/cancel"));
  });

  it("reports a finished test: the decision, both arms and the digests", async () => {
    const { api } = client({ runs: [finished] });
    render(<HarnessAB api={api} blocks={["coding"]} />);
    expect(await screen.findByText("B did better: e = 102 for B, 40 needed.")).toBeTruthy();
    const report = screen.getByRole("table");
    expect(report.textContent).toContain("40% (95% interval 25–55%)");
    expect(report.textContent).toContain("70% (95% interval 55–85%)");
    expect(report.textContent).toContain("12,000 in · 3,400 out");
    expect(report.textContent).toContain("$0.31");
    expect(report.textContent).toContain("75");
    expect(report.textContent).toContain("bbbbbbbbbbbb");
    expect(screen.getByText(/B passed more on 9 tasks, A on 0, the same on 21/)).toBeTruthy();
    expect(screen.getByText(/dddddddddddd/)).toBeTruthy();
  });
});
