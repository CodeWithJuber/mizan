import { describe, expect, it } from "vitest";
import { regressionBody, ruleWords } from "./regression";

describe("a failed answer as a regression task", () => {
  it("reads rule words split by commas or lines, without blanks or repeats", () => {
    expect(ruleWords(" sandbox, کوڈ\n\nsandbox ,  code  ")).toEqual(["sandbox", "کوڈ", "code"]);
    expect(ruleWords("   ")).toEqual([]);
  });

  it("keeps at most ten words, as the server does", () => {
    const many = Array.from({ length: 14 }, (_, i) => `w${i}`).join(",");
    expect(ruleWords(many)).toHaveLength(10);
  });

  it("sends the answer, its kind, the expectation and the words", () => {
    const body = regressionBody({
      sessionId: "c1", messageId: "m1", kind: "sidq", expected: "  It should say 391. ",
      sayAny: "391", sayNone: "401", reference: "",
    });
    expect(body).toEqual({
      session_id: "c1", message_id: "m1", kind: "sidq", expected: "It should say 391.",
      say_any: ["391"], say_none: ["401"],
    });
  });

  it("names the source of a reference: an ayah is surah:ayah, anything else a hadith", () => {
    const base = { sessionId: "c1", messageId: "m1", kind: "check" as const, expected: "Quote it.", sayAny: "", sayNone: "" };
    expect(regressionBody({ ...base, reference: " 2:255 " })).toMatchObject({ source: "quran", reference: "2:255" });
    expect(regressionBody({ ...base, reference: "bukhari 1" })).toMatchObject({ source: "hadith", reference: "bukhari 1" });
    expect(regressionBody({ ...base, reference: "" })).not.toHaveProperty("reference");
  });
});
