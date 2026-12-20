import { describe, expect, it } from "vitest";
import { readRootAnalysis } from "./wordLookup";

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
