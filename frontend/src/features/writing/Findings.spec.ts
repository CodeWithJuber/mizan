import { describe, expect, it } from "vitest";
import { findingsView } from "./Findings";

describe("findingsView", () => {
  it("is empty when nothing was found", () => {
    expect(findingsView({ sidq: { mode: "strict", corrected: [], removed: [], flagged: [] } }, [])).toEqual({
      headlines: [],
      lines: [],
      sources: [],
    });
  });

  it("names what the Truth Gate corrected and the instruction Amanah ignored", () => {
    const view = findingsView(
      {
        truncated: true,
        sidq: { mode: "strict", corrected: [{ kind: "quote", detail: "112:1 replaced by the source" }], removed: [], flagged: [] },
        amanah: { ignored: 1, kinds: ["override"], sources: ["your document the selected passage"], hidden: false, examples: [] },
      },
      [],
    );
    expect(view.headlines).toEqual([
      "The answer reached its length limit",
      "Truth Gate: 1 corrected",
      "Amanah: ignored 1 instruction aimed at the AI in your document the selected passage",
    ]);
    expect(view.lines.map((line) => line.text)).toEqual([
      "Quoted text corrected: 112:1 replaced by the source",
      "Ignored an instruction that told the AI to ignore its instructions",
    ]);
  });

  it("lists each web source once and drops other links", () => {
    const ahl = {
      checked: 2,
      supported: [{ claim: "Water boils at 100 °C.", verdict: "supported", title: "Boiling point", url: "https://en.wikipedia.org/wiki/Boiling_point", source: "wikipedia" }],
      contradicted: [],
      unknown: 1,
      deen: false,
    };
    const sources = [
      { claim: "Water boils at 100 °C.", verdict: "supported" as const, url: "https://en.wikipedia.org/wiki/Boiling_point", title: "Boiling point", quote: "…", source: "wikipedia" },
      { claim: "x", verdict: "supported" as const, url: "javascript:alert(1)", title: "bad", quote: "", source: "web" },
    ];
    const view = findingsView({ ahl }, sources);
    expect(view.headlines).toEqual(["Sources asked: 1 confirmed, 1 not found"]);
    expect(view.lines).toEqual([]); // the sources list carries the links
    expect(view.sources.map((source) => source.url)).toEqual(["https://en.wikipedia.org/wiki/Boiling_point"]);
  });

  it("says a passage about the deen was asked of the person's own knowledge only", () => {
    const view = findingsView({ ahl: { checked: 1, supported: [], contradicted: [], unknown: 1, deen: true } }, []);
    expect(view.lines[0].text).toMatch(/only of what you settled before/);
  });

  it("says when sources are switched off on the server", () => {
    expect(findingsView({ ahl: { off: true } }, []).headlines).toEqual(["Sources are not asked on this server"]);
  });
});
