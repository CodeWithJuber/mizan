import { describe, expect, it } from "vitest";
import {
  chartDomain,
  chartRows,
  detailCode,
  detailMessage,
  intervalText,
  parseBoard,
  reasonText,
  recordText,
  scoreAt,
  signed,
  voteOutcome,
  type Reveal,
} from "./logic";

const mapping = { A: "model-a", B: "model-b" };
const reveal = (over: Partial<Reveal>): Reveal => ({
  mapping,
  user_choice: null,
  vote_recorded: false,
  reason: "no_choice",
  ...over,
});

describe("voteOutcome", () => {
  it("names the label and its model when the vote counted", () => {
    expect(voteOutcome(reveal({ user_choice: "B", vote_recorded: true, reason: null }))).toEqual({
      counted: true,
      text: "Your vote: B (model-b)",
    });
  });

  it("says tie for a tie", () => {
    expect(voteOutcome(reveal({ user_choice: "tie", vote_recorded: true, reason: null })).text).toBe(
      "Your vote: tie",
    );
  });

  it("says why a vote did not count", () => {
    expect(voteOutcome(reveal({})).text).toBe(
      "Not counted: you revealed the models without voting",
    );
    const down = voteOutcome(reveal({ user_choice: "A", reason: "model_unavailable" }));
    expect(down.counted).toBe(false);
    expect(down.text).toBe("Not counted: a model did not answer, so the round compares nothing");
    expect(voteOutcome(reveal({ user_choice: "A", reason: "store_unavailable" })).text).toMatch(
      /could not be saved/,
    );
  });

  it("never claims a vote the server did not keep", () => {
    // A recorded flag without a choice is not a vote.
    expect(voteOutcome(reveal({ vote_recorded: true, reason: null })).counted).toBe(false);
  });

  it("falls back for a reason it does not know", () => {
    expect(reasonText("something_new")).toBe("the server did not keep it");
    expect(reasonText(null)).toBe("the server did not keep it");
  });
});

describe("parseBoard", () => {
  it("reads the leaderboard", () => {
    const board = parseBoard({
      models: [{ model: "model-a", score: 0.55, low: 0.1, high: 1.2, rounds: 4, wins: 3, losses: 1, ties: 0 }],
      tie_param: 0.5,
      rounds: 4,
      unrated: [{ model: "model-z", rounds: 1, wins: 0, losses: 1, ties: 0 }],
      pseudo_count: true,
      scope: "all",
    });
    expect(board.models[0]).toEqual({
      model: "model-a",
      score: 0.55,
      low: 0.1,
      high: 1.2,
      rounds: 4,
      wins: 3,
      losses: 1,
      ties: 0,
    });
    expect(board.unrated).toEqual([{ model: "model-z", rounds: 1, wins: 0, losses: 1, ties: 0 }]);
    expect(board.pseudo_count).toBe(true);
    expect(board.scope).toBe("all");
  });

  it("reads an empty or broken body as an empty board", () => {
    for (const data of [{}, null, "nope", { models: "x", unrated: [null, 3] }]) {
      const board = parseBoard(data);
      expect(board.models).toEqual([]);
      expect(board.unrated).toEqual([]);
      expect(board.rounds).toBe(0);
      expect(board.scope).toBe("me");
      expect(board.pseudo_count).toBe(false);
    }
  });

  it("keeps non-finite numbers out", () => {
    const board = parseBoard({ models: [{ model: "model-a", score: Number.NaN, low: "1", high: Infinity }] });
    expect(board.models[0]).toMatchObject({ score: 0, low: 0, high: 0 });
  });
});

describe("number text", () => {
  it("signs log scores with a real minus", () => {
    expect(signed(0.549)).toBe("+0.55");
    expect(signed(-1.2)).toBe("−1.20");
    expect(signed(0)).toBe("0.00");
    expect(signed(-0.001)).toBe("0.00");
  });

  it("writes the interval and the record", () => {
    expect(intervalText({ low: -0.12, high: 1.2 })).toBe("−0.12 to +1.20");
    expect(recordText({ model: "m", rounds: 5, wins: 3, losses: 1, ties: 1 })).toBe("3 / 1 / 1");
  });
});

describe("detail", () => {
  it("reads a typed error's code and message", () => {
    const detail = { code: "already_revealed", message: "Start a new round to vote." };
    expect(detailCode(detail)).toBe("already_revealed");
    expect(detailMessage(detail)).toBe("Start a new round to vote.");
  });

  it("gives nothing for a plain or missing detail", () => {
    expect(detailCode("Not found")).toBeNull();
    expect(detailMessage(undefined)).toBeNull();
    expect(detailMessage({ message: "" })).toBeNull();
  });
});

describe("chart", () => {
  const board = parseBoard({
    models: [
      { model: "model-a", score: 0.5, low: 0.2, high: 0.9 },
      { model: "model-b", score: -0.5, low: -1.1, high: -0.3 },
    ],
  });

  it("gives each model its score and interval in board order", () => {
    expect(chartRows(board)).toEqual([
      { model: "model-a", score: 0.5, range: [0.2, 0.9] },
      { model: "model-b", score: -0.5, range: [-1.1, -0.3] },
    ]);
  });

  it("holds every interval with some room", () => {
    const [lo, hi] = chartDomain(chartRows(board));
    expect(lo).toBeLessThan(-1.1);
    expect(hi).toBeGreaterThan(0.9);
    expect(chartDomain([])).toEqual([-1, 1]);
  });

  it("places the score on its bar, even outside a percentile interval", () => {
    expect(scoreAt(0.5, [0, 1])).toBe(0.5);
    expect(scoreAt(1.5, [0, 1])).toBe(1.5);
    expect(scoreAt(0.3, [0.3, 0.3])).toBe(0.5);
  });
});
