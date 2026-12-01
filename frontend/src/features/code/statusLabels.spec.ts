import { describe, expect, it } from "vitest";
import { budgetLabel, chatCost, contextLabel, costLabel, verifiedLabel } from "./statusLabels";

describe("contextLabel", () => {
  it("says nothing is known before an answer", () => {
    expect(contextLabel(undefined)).toEqual({ text: "Context –", share: null });
  });
  it("gives the share of the window and both sizes", () => {
    expect(contextLabel({ used: 68_000, window: 200_000 })).toEqual({ text: "Context 34% · 68.0k of 200.0k", share: 0.34 });
  });
  it("shows the fill alone when the window is unknown", () => {
    expect(contextLabel({ used: 900 })).toEqual({ text: "Context 900", share: null });
  });
  it("caps the share at 100% and ignores a broken window", () => {
    expect(contextLabel({ used: 250_000, window: 200_000 }).share).toBe(1);
    expect(contextLabel({ used: 10, window: 0 })).toEqual({ text: "Context 10", share: null });
  });
});

describe("chatCost and costLabel", () => {
  it("sums the answers' costs and marks an estimate", () => {
    const cost = chatCost([{ cost_usd: 0.01 }, { cost_usd: 0.0023, cost_estimated: true }, {}]);
    expect(cost).toEqual({ usd: 0.0123, estimated: true });
    expect(costLabel(cost)).toBe("This chat ~$0.01"); // fmtCost: four decimals only below a cent
    expect(costLabel({ usd: 0.0042, estimated: false })).toBe("This chat $0.0042");
  });
  it("says so when no answer reported a cost", () => {
    expect(chatCost([{}, { cost_usd: Number.NaN }])).toBeNull();
    expect(costLabel(null)).toBe("This chat –");
  });
  it("shows cents above a cent", () => {
    expect(costLabel({ usd: 1.234, estimated: false })).toBe("This chat $1.23");
  });
});

describe("budgetLabel", () => {
  it("shows today's money left", () => {
    expect(budgetLabel({ remaining_usd: { day: 4.2 } })).toBe("Today $4.20 left");
  });
  it("says when there is no daily limit", () => {
    expect(budgetLabel({ remaining_usd: { day: null } })).toBe("No daily limit");
    expect(budgetLabel({ remaining_usd: {} })).toBe("No daily limit");
  });
  it("is silent while the budget is unknown", () => {
    expect(budgetLabel(undefined)).toBeNull();
  });
});

describe("verifiedLabel", () => {
  it("is verified only for a passing check of the current files", () => {
    expect(verifiedLabel({ verdict: "PASS", passed: true, stale: false, counts: { total: 12, pass: 12, fail: 0, skipped: 0 } }))
      .toEqual({ text: "Verified · 12 passed", tone: "success" });
    expect(verifiedLabel({ verdict: "PASS", passed: true, stale: false, counts: null }))
      .toEqual({ text: "Verified", tone: "success" });
  });
  it("says the files changed since the check", () => {
    expect(verifiedLabel({ verdict: "PASS", passed: true, stale: true, counts: null }))
      .toEqual({ text: "Changed since verified", tone: "warning" });
  });
  it("names a failed or incomplete check", () => {
    expect(verifiedLabel({ verdict: "FAIL", passed: false, stale: false, counts: null }))
      .toEqual({ text: "Verify failed", tone: "destructive" });
    expect(verifiedLabel({ verdict: "NOT_CONFIGURED", passed: false, stale: false, counts: null }))
      .toEqual({ text: "No tests to verify", tone: "muted" });
    expect(verifiedLabel({ verdict: "INCOMPLETE", passed: false, stale: false, counts: null }))
      .toEqual({ text: "Verify incomplete", tone: "warning" });
  });
  it("says when nothing was checked yet", () => {
    expect(verifiedLabel(null)).toEqual({ text: "Not verified yet", tone: "muted" });
  });
});
