import { describe, expect, it } from "vitest";
import {
  EMPTY, active, canStop, cellText, columnsOut, errorCode, errorText, estimateWords, finished, foundWords, host, itemsFrom,
  missingWhy, retryable, runWords, tableReducer, type Row, type Run, type Table,
} from "./logic";

const counts = (over: Partial<Run["counts"]> = {}): Run["counts"] => ({ waiting: 0, working: 0, done: 0, failed: 0, skipped: 0, ...over });

function run(over: Partial<Run> = {}): Run {
  return {
    id: "a".repeat(32), chat_id: null, request: "founders of Stripe, Linear",
    columns: [{ key: "founders", name: "Founders", type: "text", description: "" }],
    state: "running", model: "", cost_usd: 0, cap_usd: 2, estimate: null, generation: 1,
    stopped_by: null, error: null, notified: false, created: 1, updated: 10, counts: counts({ waiting: 2 }), total: 2,
    ...over,
  };
}

function row(idx: number, over: Partial<Row> = {}): Row {
  return { idx, name: `Item ${idx}`, context: "", origin: "person", status: "waiting", cells: null, error: null, cost_usd: 0, attempts: 0, updated: 10, ...over };
}

describe("tableReducer", () => {
  it("takes the first page of a run in the order of its items", () => {
    const table = tableReducer(EMPTY, { type: "page", run: run(), rows: [row(1), row(0)] });
    expect(table.rows.map((r) => r.idx)).toEqual([0, 1]);
    expect(table.run?.state).toBe("running");
  });

  it("keeps a newer row when a slower poll brings an older copy of it", () => {
    let table: Table = tableReducer(EMPTY, { type: "page", run: run(), rows: [row(0), row(1)] });
    table = tableReducer(table, { type: "page", run: run({ updated: 12 }), rows: [row(0, { status: "done", updated: 12 }), row(1)] });
    table = tableReducer(table, { type: "page", run: run({ updated: 11 }), rows: [row(0, { status: "working", updated: 11 })] });
    expect(table.rows[0]?.status).toBe("done");
    expect(table.run?.updated).toBe(12); // the older run is not taken either
    expect(table.rows).toHaveLength(2);
  });

  it("takes the run Start, Stop or Retry answered with, unless the one held is newer", () => {
    const table = tableReducer(EMPTY, { type: "page", run: run({ updated: 20 }), rows: [row(0)] });
    const stopped = tableReducer(table, { type: "run", run: run({ state: "stopped", updated: 21 }) });
    expect(stopped.run?.state).toBe("stopped");
    expect(stopped.rows).toHaveLength(1);
    const late = tableReducer(stopped, { type: "run", run: run({ state: "running", updated: 19 }) });
    expect(late.run?.state).toBe("stopped");
  });

  it("starts afresh for another run, or when a proposed run's items were edited", () => {
    const first = tableReducer(EMPTY, { type: "page", run: run({ state: "proposed" }), rows: [row(0), row(1), row(2)] });
    const edited = tableReducer(first, { type: "page", run: run({ state: "proposed", updated: 11 }), rows: [row(0)] });
    expect(edited.rows).toHaveLength(1);
    const other = tableReducer(edited, { type: "run", run: run({ id: "b".repeat(32) }) });
    expect(other.rows).toEqual([]);
    expect(tableReducer(other, { type: "reset" })).toBe(EMPTY);
  });
});

describe("what a run allows", () => {
  it("asks again and offers Stop only while it is queued or working", () => {
    expect(active(run({ state: "queued" }))).toBe(true);
    expect(active(run({ state: "running" }))).toBe(true);
    expect(active(run({ state: "done" }))).toBe(false);
    expect(active(null)).toBe(false);
    expect(canStop(run({ state: "capped" }))).toBe(false);
  });

  it("offers Retry for failed and skipped rows once it has started", () => {
    expect(retryable(run({ state: "done", counts: counts({ done: 1, failed: 1, skipped: 2 }) }))).toBe(3);
    expect(retryable(run({ state: "proposed", counts: counts({ skipped: 2 }) }))).toBe(0);
    expect(retryable(run({ state: "done", counts: counts({ done: 3 }) }))).toBe(0);
    expect(finished(run({ counts: counts({ done: 1, failed: 1, waiting: 1 }) }))).toBe(2);
  });

  it("says why a run stopped", () => {
    expect(runWords(run({ state: "capped", stopped_by: "run_cap" }))).toBe("Stopped at the run's cost cap");
    expect(runWords(run({ state: "capped", stopped_by: "budget" }))).toBe("Stopped: your spending limit was reached");
    expect(runWords(run({ state: "stopped" }))).toBe("Stopped by you");
  });
});

describe("cells", () => {
  it("reads 'not found' for a cell without a source, never a guess", () => {
    expect(cellText(undefined, "text")).toBe("not found");
    expect(cellText({ value: null, found: false, note: "no_source" }, "text")).toBe("not found");
    expect(cellText({ value: "Patrick Collison", found: false }, "text")).toBe("not found");
    expect(cellText({ value: "Patrick Collison", found: true, source: "https://stripe.com/about", quote: "…" }, "text")).toBe("Patrick Collison");
  });

  it("writes yes-no and numbers for people", () => {
    expect(cellText({ value: true, found: true }, "yes-no")).toBe("Yes");
    expect(cellText({ value: false, found: true }, "yes-no")).toBe("No");
    expect(cellText({ value: 1250000, found: true }, "number")).toBe("1,250,000");
    expect(cellText({ value: 0, found: true }, "number")).toBe("0");
  });

  it("says why a cell was left out", () => {
    expect(missingWhy({ value: null, found: false, note: "flagged" })).toMatch(/aimed at the AI/);
    expect(missingWhy({ value: null, found: false, note: "no_source" })).toMatch(/no page the helper opened/);
    expect(missingWhy(undefined)).toMatch(/found no page/);
  });

  it("shows a source by its host", () => {
    expect(host("https://www.stripe.com/about")).toBe("stripe.com");
    expect(host("not a link")).toBe("not a link");
    expect(host(undefined)).toBe("");
  });
});

describe("the plan", () => {
  it("takes one item per line, without bullets, blanks or repeats", () => {
    expect(itemsFrom("- Stripe\n\n2. Linear\n* stripe\n  Notion  \r\n")).toEqual(["Stripe", "Linear", "Notion"]);
    expect(itemsFrom("")).toEqual([]);
  });

  it("sends columns without the keys the server gives", () => {
    expect(columnsOut([{ key: "funding", name: " Funding ", type: "number", description: " USD " }]))
      .toEqual([{ name: "Funding", type: "number", description: "USD" }]);
  });

  it("puts the estimate in one sentence with the cap and the money left", () => {
    const words = estimateWords({ items: 3, per_item_usd: 0.05, estimate_usd: 0.15, cap_usd: 2, remaining_usd: 0.1, covered: 3, refused: true });
    expect(words).toBe("About $0.15 (3 items × $0.05); this run stops at $2.00; $0.10 left.");
    expect(estimateWords({ items: 1, per_item_usd: 0.05, estimate_usd: 0.05, cap_usd: 2, remaining_usd: null, covered: 1, refused: false }))
      .toMatch(/1 item × \$0\.05.*no spending limit applies/);
  });

  it("says how many items the cap pays for when it is fewer than all", () => {
    expect(estimateWords({ items: 50, per_item_usd: 0.05, estimate_usd: 2.5, cap_usd: 2, remaining_usd: null, covered: 40, refused: false }))
      .toBe("About $2.50 (50 items × $0.05); this run stops at $2.00, enough for about 40 of them; no spending limit applies.");
  });

  it("reads the server's error, with its code", () => {
    const body = { detail: { code: "wide_over_budget", message: "This run would cost about $0.15 and you have $0.10 left" } };
    expect(errorText(body, 402)).toMatch(/\$0\.15.*\$0\.10/);
    expect(errorCode(body)).toBe("wide_over_budget");
    expect(errorText({ detail: "Not found" }, 404)).toBe("Not found");
    expect(errorText(null, 500)).toBe("Request failed (500)");
    expect(errorCode({ detail: "x" })).toBeNull();
  });
});

describe("foundWords", () => {
  it("names the items a search found, not the person, so they are checked before Start", () => {
    expect(foundWords([row(0), row(1, { origin: "file" })])).toBe("");
    expect(foundWords([row(0), row(1, { origin: "found" })])).toBe(
      "1 item was found by a search, not named by you: check it before you start.",
    );
    expect(foundWords([row(0, { origin: "found" }), row(1, { origin: "found" })])).toBe(
      "2 items were found by a search, not named by you: check them before you start.",
    );
  });
});
