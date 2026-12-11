import { describe, expect, it } from "vitest";
import {
  EMPTY, active, arabic, canStop, cellCheck, cellText, checkWords, columnsOut, deenWords, scriptureColumnWords, sourcesWords, errorCode, errorDetail, errorText,
  estimateWords, finished, foundWords, gradeWords, host, itemsFrom, link, missingWhy, retryable, retryExtra, runWords,
  tableReducer, type Row, type Run, type Table,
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

  it("says 'not verified' for a quote no page backs or a helper's scripture, never 'not found'", () => {
    expect(cellText({ value: null, found: false, note: "not_verified", grade: "daif" }, "text")).toBe("not verified");
    expect(cellText({ value: null, found: false, note: "scripture", grade: "daif" }, "text")).toBe("not verified");
    expect(missingWhy({ value: null, found: false, note: "not_verified" })).toMatch(/not on the page/);
    expect(missingWhy({ value: null, found: false, note: "scripture" })).toMatch(/MIZAN's own Quran and hadith sources/);
  });

  it("sends a ruling to a scholar and leaves the deen to the person's own sources", () => {
    expect(cellText({ value: null, found: false, note: "ruling" }, "text")).toBe("ask a qualified scholar");
    expect(cellText({ value: null, found: false, note: "deen" }, "text")).toBe("not looked up on the web");
    expect(missingWhy({ value: null, found: false, note: "ruling" })).toMatch(/qualified scholar/);
    expect(missingWhy({ value: null, found: false, note: "no_reference" })).toMatch(/names no ayah or hadith/);
    expect(missingWhy({ value: null, found: false, note: "too_long" })).toMatch(/never shown as the whole/);
    expect(missingWhy({ value: null, found: false, note: "not_in_source" })).toMatch(/not in MIZAN's source/);
  });

  it("links only to web pages", () => {
    expect(link("https://stripe.com/about")).toBe("https://stripe.com/about");
    expect(link("http://example.org/a")).toBe("http://example.org/a");
    expect(link("javascript:alert(1)")).toBeUndefined();
    expect(link(" JavaScript:alert(1)")).toBeUndefined();
    expect(link("data:text/html,hi")).toBeUndefined();
    expect(link("/relative")).toBeUndefined();
    expect(link("")).toBeUndefined();
    expect(link(undefined)).toBeUndefined();
  });

  it("knows Arabic text so it is set right to left in the Arabic face", () => {
    expect(arabic("بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ")).toBe(true);
    expect(arabic("In the name of Allah")).toBe(false);
    expect(arabic(42)).toBe(false);
  });

  it("names a hadith's grades with who graded it", () => {
    expect(gradeWords([{ name: "Al-Albani", grade: "Sahih" }, { name: "Zubair Ali Zai", grade: "Hasan" }]))
      .toBe("Sahih (Al-Albani); Hasan (Zubair Ali Zai)");
    expect(gradeWords([{ name: "", grade: "Sahih" }])).toBe("Sahih");
    expect(gradeWords(undefined)).toBe("");
    expect(gradeWords([{ name: "x", grade: "" }])).toBe("");
  });
});

describe("where a run's values stand (second review R1)", () => {
  it("tells the page's own words, the helper's reading and what was not verified apart, as the server does", () => {
    expect(checkWords(run({ checks: { words: 6, reading: 1, unverified: 2, sources: 0 } })))
      .toBe("Of 9 values: 6 in their page's own words; 1 the helper's reading of its page, not checked; 2 not verified.");
    expect(checkWords(run({ checks: { words: 4, reading: 0, unverified: 0, sources: 0 } }))).toBe("Of 4 values: 4 in their page's own words.");
    expect(checkWords(run({ checks: { words: 0, reading: 0, unverified: 0, sources: 2 } })))
      .toBe("2 quoted from MIZAN's own Quran and hadith sources.");
    expect(checkWords(run({ checks: { words: 0, reading: 0, unverified: 0, sources: 0 } }))).toBe("");
    expect(checkWords(run())).toBe("");
  });

  it("marks a yes or no as the helper's reading, never as checked", () => {
    const reading = { value: false, found: true, source: "https://stripe.com/about", quote: "Stripe is a private company.", grade: "daif" as const, note: "reading" as const };
    expect(cellCheck(reading)).toBe("The helper's reading of this sentence, not checked");
    expect(cellText(reading, "yes-no")).toBe("No");
    expect(cellCheck({ value: "Patrick Collison", found: true, quote: "…", grade: "hasan" })).toBe("In the page's own words");
    expect(cellCheck({ value: "قُلْ هُوَ اللَّهُ أَحَدٌ", found: true, grade: "sahih", from_source: "quran" })).toBe("");
    expect(cellCheck({ value: null, found: false, note: "not_verified", grade: "daif" })).toBe("");
  });

  it("says a value not verified is not in a sentence about the item", () => {
    expect(missingWhy({ value: null, found: false, note: "not_verified" })).toMatch(/not on the page.*sentence about this item/);
  });
});

describe("retry beyond the cap", () => {
  it("reads the extra money a retry needs from the server's answer", () => {
    const body = { detail: { code: "wide_retry_over_cap", message: "Trying 3 rows again costs about $0.30", extra_usd: 0.2 } };
    expect(errorDetail(body)).toMatchObject({ extra_usd: 0.2 });
    expect(retryExtra(errorDetail(body))).toBe(0.2);
    expect(retryExtra({ code: "wide_retry_over_cap", extra_usd: 0 })).toBeNull();
    expect(retryExtra({ code: "wide_retry_over_cap", extra_usd: -1 })).toBeNull();
    expect(retryExtra({ code: "wide_retry_over_cap", extra_usd: "0.2" })).toBeNull();
    expect(retryExtra({ code: "wide_busy", extra_usd: 0.2 })).toBeNull();
    expect(retryExtra(null)).toBeNull();
    expect(errorDetail({ detail: "Not found" })).toBeNull();
  });
});

describe("a table about the deen", () => {
  it("says before Start that it is not looked up on the web", () => {
    const deen = { kind: "deen" as const, columns: { text: "text" as const }, message: "This table is about the deen, so MIZAN does not look it up on Wikipedia or the web." };
    expect(deenWords(run({ state: "proposed", deen }))).toBe(deen.message);
    expect(deenWords(run({ state: "proposed", deen: null }))).toBe("");
    expect(deenWords(run({ state: "proposed" }))).toBe("");
  });
});

describe("columns read as scripture", () => {
  it("names them before Start, and says nothing when there are none", () => {
    const message = "“Company mission” reads as scripture or about the deen. Rename the column to let the web fill it.";
    const named = { columns: [{ key: "company_mission", name: "Company mission", kind: "text" }], message };
    expect(scriptureColumnWords(run({ state: "proposed", scripture_columns: named }))).toBe(message);
    expect(scriptureColumnWords(run({ state: "proposed", scripture_columns: { columns: [], message: "" } }))).toBe("");
    expect(scriptureColumnWords(run({ state: "proposed" }))).toBe("");
  });
});

describe("MIZAN's Quran and hadith sources", () => {
  it("says before Start when they are not loaded, and nothing when they are", () => {
    const message = "MIZAN's Quran and hadith sources are not loaded, so text from the web is not kept.";
    expect(sourcesWords(run({ state: "proposed", sources: { ready: false, message } }))).toBe(message);
    expect(sourcesWords(run({ state: "proposed", sources: { ready: true, message: "" } }))).toBe("");
    expect(sourcesWords(run({ state: "proposed" }))).toBe("");
  });
  it("words an empty text cell that was not kept for that reason", () => {
    expect(cellText({ value: null, found: false, note: "sources_not_loaded" }, "text")).toContain("not loaded");
    expect(missingWhy({ value: null, found: false, note: "sources_not_loaded" })).toContain("not loaded");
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

  it("says the estimate is about, and the cap is never exceeded, to a person with a limit", () => {
    const words = estimateWords({ items: 3, per_item_usd: 0.05, estimate_usd: 0.15, cap_usd: 2, remaining_usd: 0.1, covered: 3, refused: true });
    expect(words).toBe(
      "About $0.15 (3 items × $0.05), a guess from what earlier rows cost. This run never costs more than $2.00: it stops there, even if the guess was low. $0.10 left of your limit.",
    );
  });

  it("says the same to an administrator, whose own limit does not apply but whose run's cap does", () => {
    const words = estimateWords({ items: 1, per_item_usd: 0.05, estimate_usd: 0.05, cap_usd: 2, remaining_usd: null, covered: 1, refused: false });
    expect(words).toContain("About $0.05 (1 item × $0.05)");
    expect(words).toContain("This run never costs more than $2.00: it stops there, even if the guess was low.");
    expect(words).toContain("No spending limit of yours applies; this cap does.");
  });

  it("says how many items the cap pays for when it is fewer than all", () => {
    expect(estimateWords({ items: 50, per_item_usd: 0.05, estimate_usd: 2.5, cap_usd: 2, remaining_usd: null, covered: 40, refused: false }))
      .toBe(
        "About $2.50 (50 items × $0.05), a guess from what earlier rows cost. This run never costs more than $2.00: it stops there, even if the guess was low, and that pays for about 40 of the 50 items. No spending limit of yours applies; this cap does.",
      );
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
