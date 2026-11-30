import { describe, expect, it } from "vitest";
import { busy, checksFor, generalChecks, statusWords, withValue, type Check, type Fields } from "./logic";

const fields: Fields = {
  vendor: { value: "Acme Trading LLC", quote: "Acme Trading LLC" },
  total: { value: 525, quote: "Total AED 525.00" },
  lines: [{ amount: { value: 500, quote: "500.00" }, quantity: { value: 2, quote: "2" } }],
};

describe("withValue", () => {
  it("changes a value and keeps the quote it was read from", () => {
    const next = withValue(fields, "total", "520");
    expect(next.total).toEqual({ value: "520", quote: "Total AED 525.00" });
    expect(fields.total?.value).toBe(525); // the original is not changed
  });

  it("changes one line's value only", () => {
    const next = withValue(fields, [0, "amount"], "510");
    expect(next.lines?.[0]?.amount).toEqual({ value: "510", quote: "500.00" });
    expect(next.lines?.[0]?.quantity).toEqual(fields.lines?.[0]?.quantity);
    expect(fields.lines?.[0]?.amount?.value).toBe(500);
  });

  it("adds a field the model left out, with no quote", () => {
    expect(withValue(fields, "currency", "AED").currency).toEqual({ value: "AED", quote: "" });
  });

  it("removes a cleared field that has no quote, keeps one that has", () => {
    const added = withValue(fields, "currency", "AED");
    expect("currency" in withValue(added, "currency", "")).toBe(false);
    expect(withValue(fields, "vendor", "").vendor).toEqual({ value: "", quote: "Acme Trading LLC" });
  });

  it("ignores a line that is not there", () => {
    expect(withValue(fields, [3, "amount"], "1")).toBe(fields);
  });
});

describe("checks", () => {
  const checks: Check[] = [
    { check: "total is in the document", field: "total", ok: true },
    { check: "line 1: quantity × unit price = amount", field: "line 1 amount", ok: false, detail: "2 × 200 = 400.00, not 500" },
    { check: "read from the document's own text", field: null, ok: false },
    { check: "the lines add up to the subtotal", field: "subtotal", ok: true },
  ];

  it("finds a line's checks by the server's name for it", () => {
    expect(checksFor(checks, "line 1 amount").map((c) => c.ok)).toEqual([false]);
  });

  it("keeps the checks about no field apart", () => {
    expect(generalChecks(checks, fields).map((c) => c.check)).toEqual(["read from the document's own text"]);
  });
});

describe("status", () => {
  it("says in words what each status means", () => {
    expect(statusWords({ status: "needs_review", reviewed_by: null })).toBe("Needs your review");
    expect(statusWords({ status: "validated", reviewed_by: "u1" })).toBe("Confirmed by you");
    expect(statusWords({ status: "validated", reviewed_by: null })).toBe("Every check passed");
  });

  it("asks again only while a document is being read", () => {
    expect(busy("received")).toBe(true);
    expect(busy("extracting")).toBe(true);
    expect(busy("needs_review")).toBe(false);
    expect(busy(undefined)).toBe(false);
  });
});
