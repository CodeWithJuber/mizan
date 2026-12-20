import { describe, expect, it } from "vitest";
import { readRootAnalysis, wordFocusTarget } from "./wordLookup";

const SOURCE = "Quranic Arabic Corpus (corpus.quran.com), GPL";

describe("readRootAnalysis", () => {
  it("reads a Quranic word as a verified root with its meaning", () => {
    const reading = readRootAnalysis(
      {
        analysis: [
          { surface: "كتاب", root_letters: "ك-ت-ب", pattern: "فِعَال", pos: "noun", meaning: "to write", source: "quran" },
        ],
        source: SOURCE,
      },
      "كتاب",
    );
    expect(reading).toMatchObject({ word: "كتاب", root: "ك-ت-ب", provenance: "verified", meaning: "to write", pos: "noun", source: SOURCE });
  });

  it("marks an inferred reading heuristic", () => {
    const reading = readRootAnalysis({ analysis: [{ surface: "مكتبات", root_letters: "ك-ت-ب", source: "inferred" }] }, "مكتبات");
    expect(reading.provenance).toBe("heuristic");
    expect(reading.root).toBe("ك-ت-ب");
  });

  it("gives no root for a word Sarf does not know, such as Urdu", () => {
    const reading = readRootAnalysis({ analysis: [{ surface: "ہے", root: "", source: "unknown" }] }, "ہے");
    expect(reading.root).toBe("");
    expect(reading.provenance).toBe("unavailable");
    expect(reading.word).toBe("ہے");
  });

  it("survives an empty or malformed payload", () => {
    for (const payload of [null, {}, { analysis: "x" }, { analysis: [] }]) {
      const reading = readRootAnalysis(payload, "علم");
      expect(reading).toMatchObject({ word: "علم", root: "", provenance: "unavailable" });
    }
  });
});

describe("wordFocusTarget", () => {
  it("moves right to the next word in a left-to-right line", () => {
    expect(wordFocusTarget("ArrowRight", 0, 3, false)).toBe(1);
    expect(wordFocusTarget("ArrowLeft", 1, 3, false)).toBe(0);
  });

  it("moves left to the next word in a right-to-left line", () => {
    expect(wordFocusTarget("ArrowLeft", 0, 3, true)).toBe(1);
    expect(wordFocusTarget("ArrowRight", 1, 3, true)).toBe(0);
  });

  it("stops at either end instead of wrapping", () => {
    expect(wordFocusTarget("ArrowDown", 2, 3, false)).toBe(2);
    expect(wordFocusTarget("ArrowUp", 0, 3, true)).toBe(0);
  });

  it("jumps to the first and last word with Home and End", () => {
    expect(wordFocusTarget("Home", 2, 5, true)).toBe(0);
    expect(wordFocusTarget("End", 0, 5, false)).toBe(4);
  });

  it("leaves other keys and empty paragraphs alone", () => {
    expect(wordFocusTarget("Enter", 0, 3, false)).toBeNull();
    expect(wordFocusTarget("ArrowRight", 0, 0, false)).toBeNull();
    expect(wordFocusTarget("ArrowRight", -1, 3, false)).toBeNull();
  });
});
