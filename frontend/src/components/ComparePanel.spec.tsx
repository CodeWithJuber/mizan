import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const admin = vi.hoisted(() => ({ value: false }));
vi.mock("../app/auth", () => ({ useIsAdmin: () => admin.value }));
vi.mock("./ui/confirm", () => ({ confirmDialog: vi.fn(async () => true) }));
// recharts needs a laid-out page; the chart has its own module and is not under test here.
vi.mock("../features/compare/IntervalChart", () => ({ default: () => <div>interval chart</div> }));

import { ApiError } from "../hooks/useApi";
import type { ApiClient } from "../types";
import ComparePanel from "./ComparePanel";

const mapping = { A: "model-a", B: "model-b" };
const results = [
  { label: "A", response: "first answer" },
  { label: "B", response: "second answer" },
];

const emptyBoard = { models: [], tie_param: 0, rounds: 0, unrated: [], pseudo_count: false, scope: "me" };
const board = {
  models: [
    { model: "model-a", score: 0.55, low: 0.1, high: 1.2, rounds: 4, wins: 3, losses: 1, ties: 0 },
    { model: "model-b", score: -0.55, low: -1.2, high: -0.1, rounds: 4, wins: 1, losses: 3, ties: 0 },
  ],
  tie_param: 0,
  rounds: 4,
  unrated: [{ model: "model-z", rounds: 1, wins: 0, losses: 1, ties: 0 }],
  pseudo_count: false,
  scope: "me",
};

function client({
  reveal = (body?: Record<string, unknown>) =>
    ({
      compare_id: "c1",
      mapping,
      results,
      user_choice: body?.choice ?? null,
      vote_recorded: Boolean(body?.choice),
      reason: body?.choice ? null : "no_choice",
    }) as Record<string, unknown>,
  leaderboard = emptyBoard as Record<string, unknown>,
} = {}) {
  const posts: { path: string; body?: Record<string, unknown> }[] = [];
  const gets: string[] = [];
  const api = {
    get: vi.fn(async (path: string) => {
      gets.push(path);
      return leaderboard;
    }),
    post: vi.fn(async (path: string, body?: Record<string, unknown>) => {
      posts.push({ path, body });
      if (path === "/compare") return { compare_id: "c1", results };
      return reveal(body);
    }),
    del: vi.fn(async () => ({ deleted: 3 })),
  } as unknown as ApiClient;
  return { api, posts, gets };
}

async function blindRound(api: ApiClient) {
  render(<ComparePanel api={api} />);
  fireEvent.change(screen.getByLabelText("Prompt"), { target: { value: "which river is longest" } });
  fireEvent.change(screen.getByLabelText("Model A"), { target: { value: "model-a" } });
  fireEvent.change(screen.getByLabelText("Model B"), { target: { value: "model-b" } });
  fireEvent.click(screen.getByRole("button", { name: "Compare (blind)" }));
  await screen.findByText("first answer");
}

afterEach(() => {
  cleanup();
  admin.value = false;
});

describe("ComparePanel votes", () => {
  it("sends the vote with the reveal and then shows it in place of the buttons", async () => {
    const { api, posts } = client();
    await blindRound(api);
    expect(screen.queryByText("model-a")).toBeNull(); // still blind
    fireEvent.click(screen.getByRole("button", { name: "Vote for answer B and reveal the models" }));
    await screen.findByText("Your vote: B (model-b)");
    expect(posts[posts.length - 1]).toEqual({ path: "/compare/c1/reveal", body: { choice: "B" } });
    expect(screen.queryByRole("button", { name: /Vote for answer/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Reveal without voting" })).toBeNull();
    expect(screen.getByText("model-a")).toBeTruthy();
  });

  it("votes a tie", async () => {
    const { api, posts } = client();
    await blindRound(api);
    fireEvent.click(screen.getByRole("button", { name: "Vote a tie and reveal the models" }));
    await screen.findByText("Your vote: tie");
    expect(posts[posts.length - 1]?.body).toEqual({ choice: "tie" });
  });

  it("says a reveal without a vote did not count", async () => {
    const { api, posts } = client();
    await blindRound(api);
    fireEvent.click(screen.getByRole("button", { name: "Reveal without voting" }));
    await screen.findByText("Not counted: you revealed the models without voting");
    expect(posts[posts.length - 1]?.body).toEqual({});
  });

  it("says why the server did not keep a vote", async () => {
    const { api } = client({
      reveal: (body) => ({ mapping, results, user_choice: body?.choice, vote_recorded: false, reason: "model_unavailable" }),
    });
    await blindRound(api);
    fireEvent.click(screen.getByRole("button", { name: "Vote for answer A and reveal the models" }));
    await screen.findByText("Not counted: a model did not answer, so the round compares nothing");
  });

  it("shows the models with the refusal when they were already shown elsewhere", async () => {
    const { api, posts } = client({
      reveal: (body) => {
        if (body?.choice) {
          throw new ApiError(409, "Request failed", {
            code: "already_revealed",
            message: "This round's models were already shown.",
          });
        }
        return { mapping, results, user_choice: null, vote_recorded: false, reason: "no_choice" };
      },
    });
    await blindRound(api);
    fireEvent.click(screen.getByRole("button", { name: "Vote for answer A and reveal the models" }));
    await screen.findByText("Not counted: This round's models were already shown.");
    expect(screen.getByText("model-b")).toBeTruthy();
    expect(posts.map((p) => p.body)).toEqual([
      { prompt: "which river is longest", models: ["model-a", "model-b"] },
      { choice: "A" },
      {},
    ]);
  });
});

describe("ComparePanel leaderboard", () => {
  it("leads an empty board back to a comparison", async () => {
    const { api, gets } = client();
    render(<ComparePanel api={api} />);
    fireEvent.click(screen.getByRole("tab", { name: "Leaderboard" }));
    await screen.findByText("Compare two models and vote to start the leaderboard");
    expect(gets).toEqual(["/compare/leaderboard?scope=me"]);
    expect(screen.queryByLabelText("Votes")).toBeNull(); // no scope switch for a non-admin
    fireEvent.click(screen.getByRole("button", { name: "Start a comparison" }));
    expect(screen.getByRole("tab", { name: "Compare" }).getAttribute("aria-selected")).toBe("true");
  });

  it("keeps a round in progress while the leaderboard is looked at", async () => {
    const { api } = client();
    await blindRound(api);
    fireEvent.click(screen.getByRole("tab", { name: "Leaderboard" }));
    await screen.findByText("Compare two models and vote to start the leaderboard");
    fireEvent.click(screen.getByRole("tab", { name: "Compare" }));
    expect(screen.getByText("first answer")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Reveal without voting" })).toBeTruthy();
  });

  it("lists the models with their score, interval and record, and the unrated ones", async () => {
    const { api } = client({ leaderboard: board });
    render(<ComparePanel api={api} />);
    fireEvent.click(screen.getByRole("tab", { name: "Leaderboard" }));
    const row = (await screen.findByRole("rowheader", { name: "model-a" })).closest("tr");
    expect(row?.textContent).toContain("+0.55");
    expect(row?.textContent).toContain("+0.10 to +1.20");
    expect(row?.textContent).toContain("3 / 1 / 0");
    expect(screen.getByText("model-z")).toBeTruthy();
    expect(await screen.findByText("interval chart")).toBeTruthy();
  });

  it("deletes your votes after the confirm step and reloads", async () => {
    const { api, gets } = client({ leaderboard: board });
    render(<ComparePanel api={api} />);
    fireEvent.click(screen.getByRole("tab", { name: "Leaderboard" }));
    await screen.findByRole("rowheader", { name: "model-a" });
    fireEvent.click(screen.getByRole("button", { name: "Delete my votes" }));
    await screen.findByText("Deleted 3 votes.");
    expect(api.del).toHaveBeenCalledWith("/compare/votes");
    await waitFor(() => expect(gets.length).toBe(2));
  });

  it("gives administrators the scope switch", async () => {
    admin.value = true;
    const { api } = client();
    render(<ComparePanel api={api} />);
    fireEvent.click(screen.getByRole("tab", { name: "Leaderboard" }));
    await screen.findByText("Compare two models and vote to start the leaderboard");
    expect(screen.getByLabelText("Votes")).toBeTruthy();
  });
});
