import { describe, expect, it } from "vitest";
import { replaceWithSource, needsChoice, type AlteredQuote } from "./quotes";

const found: AlteredQuote = {
  reference: "Quran 112:1",
  source: "قُلْ هُوَ ٱللَّهُ أَحَدٌ",
  given: "قل هو ربي أحد",
  lines: [4],
  status: "differs",
  changed: [],
};

describe("replaceWithSource", () => {
  it("replaces the given words with the source's, and nothing else", () => {
    const markdown = "My own words.\n\nQuran 112:1\n\nقل هو ربي أحد\n\nMore of mine.";
    expect(replaceWithSource(markdown, found)).toBe(
      "My own words.\n\nQuran 112:1\n\nقُلْ هُوَ ٱللَّهُ أَحَدٌ\n\nMore of mine.",
    );
  });

  it("leaves the text alone when the given words are no longer there", () => {
    expect(replaceWithSource("I changed it.", found)).toBe("I changed it.");
  });
});

describe("needsChoice", () => {
  it("is only for a Word or PDF export with something altered", () => {
    expect(needsChoice("docx", [found])).toBe(true);
    expect(needsChoice("pdf", [found])).toBe(true);
    expect(needsChoice("pdf", [])).toBe(false);
    expect(needsChoice("md", [found])).toBe(false);
    expect(needsChoice("html", [found])).toBe(false);
  });
});
