import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Findings, findingsView } from "./Findings";

const WEB = { claim: "Water boils at 100 °C.", verdict: "supported" as const, url: "https://en.wikipedia.org/wiki/Boiling_point", title: "Boiling point", quote: "…", source: "wikipedia" };
const NOT_WEB = [
  { claim: "x", verdict: "supported" as const, url: "javascript:alert(1)", title: "Script source", quote: "", source: "web" },
  { claim: "y", verdict: "contradicted" as const, url: "//evil.example/page", title: "Host-relative source", quote: "says otherwise", source: "web" },
  { claim: "z", verdict: "supported" as const, url: "data:text/html,<b>x</b>", title: "", quote: "", source: "web" },
];

describe("findingsView", () => {
  it("is empty when nothing was found", () => {
    expect(findingsView({ sidq: { mode: "strict", corrected: [], removed: [], flagged: [] } }, [])).toEqual({
      headlines: [],
      lines: [],
      sources: [],
    });
  });

  it("says how many links the suggestion holds that MIZAN did not open", () => {
    const view = findingsView({ sidq: { mode: "strict", passed: true, links: { unopened: 1 } } }, []);
    expect(view.headlines).toEqual(["Truth Gate: 1 link not opened"]);
    expect(view.lines.map((line) => line.text)).toEqual([
      "1 link was written by the model. MIZAN did not open it.",
    ]);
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

  it("lists each source once and gives a link only to a web address", () => {
    const ahl = {
      checked: 2,
      supported: [{ claim: "Water boils at 100 °C.", verdict: "supported", title: "Boiling point", url: "https://en.wikipedia.org/wiki/Boiling_point", source: "wikipedia" }],
      contradicted: [],
      unknown: 1,
      deen: false,
    };
    const view = findingsView({ ahl }, [WEB, ...NOT_WEB]);
    expect(view.headlines).toEqual(["Sources asked: 1 confirmed, 1 not found"]);
    expect(view.lines).toEqual([]); // the sources list carries the links
    expect(view.sources.map((source) => source.href)).toEqual(["https://en.wikipedia.org/wiki/Boiling_point", undefined, undefined, undefined]);
  });

  it("says a passage about the deen was asked of the person's own knowledge only", () => {
    const view = findingsView({ ahl: { checked: 1, supported: [], contradicted: [], unknown: 1, deen: true } }, []);
    expect(view.lines[0].text).toMatch(/only of what you settled before/);
  });

  it("says when sources are switched off on the server", () => {
    expect(findingsView({ ahl: { off: true } }, []).headlines).toEqual(["Sources are not asked on this server"]);
  });
});

describe("Findings", () => {
  afterEach(cleanup);

  it("shows a source that is not a web address as text, never as a link", () => {
    const { container } = render(<Findings findings={{}} sources={[WEB, ...NOT_WEB]} />);
    fireEvent.click(screen.getByRole("button", { name: "Sources: 4" }));
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(4);
    // Each source is still shown, with its verdict and what it said.
    expect(items[1].textContent).toContain("Script source");
    expect(items[2].textContent).toContain("Says otherwise");
    expect(items[2].textContent).toContain("Host-relative source");
    expect(items[2].textContent).toContain("says otherwise");
    expect(items[3].textContent).toContain("data:text/html");
    // Only the web address is a link.
    const links = Array.from(container.querySelectorAll("a"));
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["https://en.wikipedia.org/wiki/Boiling_point"]);
    expect(links[0].getAttribute("rel")).toBe("noopener noreferrer");
  });
});
