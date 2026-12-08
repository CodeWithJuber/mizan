import { describe, expect, it } from "vitest";
import { MAX_SELECTION, MAX_SIDE, around, lengthProblem, proposal, selectionProblem, tail } from "./suggest";

const joined = (parts: { text: string }[]) => parts.map((part) => part.text).join("");

describe("proposal", () => {
  it("a rewrite replaces the selection, shown as a word diff", () => {
    const found = proposal("rewrite", "The results was good.", "The results were good.");
    expect(found.mode).toBe("replace");
    expect(found.text).toBe("The results were good.");
    expect(found.parts).toEqual([
      { kind: "same", text: "The results " },
      { kind: "del", text: "was" },
      { kind: "add", text: "were" },
      { kind: "same", text: " good." },
    ]);
  });

  it("a shortened passage keeps the words it kept", () => {
    const found = proposal("shorten", "We went to the market early in the morning.", "We went to the market early.");
    expect(found.mode).toBe("replace");
    // "early" and "early." are different words: the diff is by whole words.
    expect(found.parts).toEqual([
      { kind: "same", text: "We went to the market " },
      { kind: "del", text: "early in the morning." },
      { kind: "add", text: "early." },
    ]);
  });

  it("a continuation goes in a new paragraph after the passage, shown after its last words", () => {
    const found = proposal("continue", "First part.", "  Second part.\n");
    expect(found).toEqual({
      mode: "after",
      text: "Second part.",
      parts: [{ kind: "same", text: "First part." }, { kind: "add", text: "\n\nSecond part." }],
    });
  });

  it("an explanation is all added", () => {
    expect(proposal("explain", "a dense passage", "It means this.")).toEqual({
      mode: "after",
      text: "It means this.",
      parts: [{ kind: "add", text: "It means this." }],
    });
  });

  it("cite with a link replaces the passage with the linked one", () => {
    const linked = "Water boils at 100 °C ([Boiling point](https://en.wikipedia.org/wiki/Boiling_point)).";
    const found = proposal("cite", "Water boils at 100 °C.", linked);
    expect(found.mode).toBe("replace");
    expect(joined(found.parts.filter((part) => part.kind !== "del"))).toBe(linked);
  });

  it("nothing to apply: an empty suggestion, or the same words", () => {
    expect(proposal("cite", "Some claim.", "").mode).toBe("none");
    expect(proposal("rewrite", "Same words.", " Same words. ").mode).toBe("none");
    expect(proposal("continue", "x", "   ").mode).toBe("none");
  });
});

describe("tail", () => {
  it("keeps a short passage whole", () => {
    expect(tail("short")).toBe("short");
  });

  it("starts a long passage's end at a word", () => {
    const text = `${"word ".repeat(100)}end.`;
    const found = tail(text, 30);
    expect(found.startsWith("…")).toBe(true);
    expect(found.endsWith("end.")).toBe(true);
    expect(found.slice(1).startsWith("word")).toBe(true);
  });
});

describe("limits", () => {
  it("sends at most 2,000 characters on each side", () => {
    const found = around("b".repeat(MAX_SIDE + 50), "a".repeat(MAX_SIDE + 50));
    expect(found.before).toHaveLength(MAX_SIDE);
    expect(found.after).toHaveLength(MAX_SIDE);
    expect(around("", "")).toEqual({ before: "", after: "" });
  });

  it("says why a selection cannot be sent", () => {
    expect(selectionProblem("   ")).toBe("Select some text first");
    expect(selectionProblem("x".repeat(MAX_SELECTION))).toBeNull();
    expect(selectionProblem("x".repeat(MAX_SELECTION + 1))).toBe("Select at most 8,000 characters (this is 8,001)");
    expect(lengthProblem(0)).toBe("Select some text first");
    expect(lengthProblem(1)).toBeNull();
    expect(lengthProblem(12_345)).toBe("Select at most 8,000 characters (this is 12,345)");
  });
});
