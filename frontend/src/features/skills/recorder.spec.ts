import { describe, expect, it } from "vitest";
import { canSave, changesFrom, effectWords, shownArgument, stepArguments, type SkillDraft } from "./recorder";

const draft: SkillDraft = {
  id: "a".repeat(32),
  name: "weekly-report",
  description: "Builds the weekly report",
  when_to_use: "When the weekly report is due.",
  source: { kind: "run", run: "b".repeat(32), chat: "chat-1" },
  request: "Make the weekly report for March",
  parameters: [{ name: "month", label: "Month", example: "March", kind: "month" }],
  steps: [
    {
      n: 1,
      tool: "web_search",
      arguments: { query: { $: "text", parts: ["weekly report ", { $: "param", name: "month" }] } },
      effect: "read",
      asks_first: false,
      replayable: true,
    },
    {
      n: 2,
      tool: "workspace_write",
      arguments: { path: { $: "result", step: 1, path: ["results", 0, "url"] }, content: { $: "written", chars: 900 } },
      effect: "write",
      asks_first: true,
      replayable: false,
    },
  ],
  preview: { description: "Builds the weekly report", body: "# Weekly report" },
  findings: [],
  created: 1,
  updated: 1,
};

describe("shownArgument", () => {
  it("names inputs and earlier results, never a written text", () => {
    expect(shownArgument({ $: "param", name: "month", case: "lower" })).toBe("{month, in lower case}");
    expect(shownArgument(draft.steps[0]!.arguments)).toBe('query = "weekly report {month}"');
    expect(stepArguments(draft.steps[1]!)).toBe(
      "path = (the result of step 1: results[0].url); content = (text written for that run: written afresh)",
    );
    expect(shownArgument({ $: "withheld" })).toMatch(/withheld/);
    expect(shownArgument({ $: "from_result", step: 2 })).toMatch(/step 2/);
    expect(shownArgument({ $: "scripture" })).toMatch(/MIZAN's source/);
    // Arabic text MIZAN could not check: nothing is claimed about it.
    const unchecked = shownArgument({ $: "written", chars: 40, unchecked: true });
    expect(unchecked).toBe("(text MIZAN could not check against the Quran: written afresh each time)");
    expect(unchecked).not.toMatch(/hadith/);
    expect(shownArgument({ $: "secret" })).toMatch(/never kept/);
    expect(shownArgument({ $: "page", value: "Submit" })).toBe('"Submit" (words on the page)');
    expect(shownArgument([1, "a"])).toBe('[1, "a"]');
  });
});

describe("effectWords", () => {
  it("says what a step does in plain words", () => {
    expect(effectWords("read")).toBe("Reads");
    expect(effectWords("write")).toBe("Changes a project file");
    expect(effectWords("irreversible")).toBe("Acts outside MIZAN");
  });
});

describe("canSave", () => {
  it("needs a valid name, a description and a step", () => {
    expect(canSave(draft)).toBe("");
    expect(canSave({ ...draft, name: "Weekly Report" })).toMatch(/lowercase/);
    expect(canSave({ ...draft, name: "a--b" })).toMatch(/lowercase/);
    expect(canSave({ ...draft, description: "  " })).toMatch(/description/);
    expect(canSave({ ...draft, steps: [] })).toMatch(/step/);
  });
});

describe("changesFrom", () => {
  it("sends only what the person changed", () => {
    expect(changesFrom(draft, draft)).toEqual({});
    const edited: SkillDraft = {
      ...draft,
      name: "report",
      parameters: [{ ...draft.parameters[0]!, was: "month", name: "report_month", label: "Report month" }],
      steps: [draft.steps[1]!],
    };
    expect(changesFrom(draft, edited)).toEqual({
      name: "report",
      parameters: [{ name: "month", rename: "report_month", label: "Report month" }],
      steps: [{ n: 1, remove: true }],
    });
  });

  it("removes an input the person took out", () => {
    expect(changesFrom(draft, { ...draft, parameters: [] })).toEqual({
      parameters: [{ name: "month", remove: true }],
    });
  });

  it("turns asking first on for a read step", () => {
    const edited = { ...draft, steps: [{ ...draft.steps[0]!, asks_first: true }, draft.steps[1]!] };
    expect(changesFrom(draft, edited)).toEqual({ steps: [{ n: 1, asks_first: true }] });
  });
});
