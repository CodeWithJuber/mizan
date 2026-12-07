import { describe, expect, it } from "vitest";
import {
  abBody,
  decisionText,
  draftFrom,
  estimatePath,
  estimateText,
  fieldErrors,
  formatE,
  passAtText,
  profileChoices,
  profileFrom,
  profilesBody,
  rateText,
  shortDigest,
  unreadableConflict,
  withProfile,
  withoutProfile,
  type HarnessProfile,
} from "./harness";

const fast: HarnessProfile = {
  name: "fast",
  match: "vendor-model-mini-*",
  harness: { MIZAN_PRECOMPLETION: false },
  effort: "low",
  sandwich: { plan: "high", verify: null },
  addendum: "Keep answers short.",
  tools_allow: [],
  tools_deny: ["http_post"],
  digest: "a".repeat(64),
};

describe("profile choices", () => {
  it("offers the current harness first, then each saved profile in the order runs try them", () => {
    expect(profileChoices([fast, { name: "slow", match: "vendor-*" }])).toEqual([
      { value: "current", label: "Current harness (the server's settings)" },
      { value: "fast", label: "fast (vendor-model-mini-*)" },
      { value: "slow", label: "slow (vendor-*)" },
    ]);
  });

  it("offers only the current harness when none is saved", () => {
    expect(profileChoices([])).toEqual([{ value: "current", label: "Current harness (the server's settings)" }]);
  });
});

describe("digest", () => {
  it("shows the first 12 characters, or a dash for the current harness", () => {
    expect(shortDigest("0123456789abcdef")).toBe("0123456789ab");
    expect(shortDigest(null)).toBe("—");
    expect(shortDigest(undefined)).toBe("—");
  });
});

describe("profile editor", () => {
  it("starts an empty draft with every setting left to the server", () => {
    const draft = draftFrom(undefined, ["MIZAN_PRECOMPLETION", "MIZAN_EDIT_LOOP"]);
    expect(draft).toEqual({
      name: "",
      match: "",
      harness: { MIZAN_PRECOMPLETION: "server", MIZAN_EDIT_LOOP: "server" },
      effort: "",
      plan: "",
      verify: "",
      addendum: "",
      toolsAllow: "",
      toolsDeny: "",
    });
  });

  it("round-trips a saved profile, naming only what it sets", () => {
    const draft = draftFrom(fast, ["MIZAN_PRECOMPLETION", "MIZAN_EDIT_LOOP"]);
    expect(draft.harness).toEqual({ MIZAN_PRECOMPLETION: "off", MIZAN_EDIT_LOOP: "server" });
    expect(draft.toolsDeny).toBe("http_post");
    const { digest: _digest, ...saved } = fast;
    expect(profileFrom(draft)).toEqual({ ...saved, sandwich: { plan: "high" }, tools_allow: [] });
  });

  it("leaves out an effort and a sandwich that are not set, and splits tool lists on commas and lines", () => {
    const draft = {
      ...draftFrom(undefined, ["MIZAN_EDIT_LOOP"]),
      name: " lean ",
      match: " vendor-* ",
      harness: { MIZAN_EDIT_LOOP: "on" as const },
      toolsAllow: "web_read, http_get\n\n  workspace_read ,",
    };
    expect(profileFrom(draft)).toEqual({
      name: "lean",
      match: "vendor-*",
      harness: { MIZAN_EDIT_LOOP: true },
      addendum: "",
      tools_allow: ["web_read", "http_get", "workspace_read"],
      tools_deny: [],
    });
  });

  it("adds, replaces and removes a profile in the list it sends, without digests", () => {
    const slow: HarnessProfile = { name: "slow", match: "vendor-*", digest: "b".repeat(64) };
    expect(withProfile([fast, slow], null, { name: "new", match: "x-*" }).map((p) => p.name)).toEqual([
      "fast",
      "slow",
      "new",
    ]);
    const replaced = withProfile([fast, slow], 1, { name: "slower", match: "vendor-*" });
    expect(replaced.map((p) => p.name)).toEqual(["fast", "slower"]);
    expect(replaced.every((p) => !("digest" in p))).toBe(true);
    expect(withoutProfile([fast, slow], 0)).toEqual([{ name: "slow", match: "vendor-*" }]);
  });

  it("puts each validation error on the field of the profile being edited", () => {
    const detail = [
      { loc: ["body", "profiles", 1, "match"], msg: "Value error, A pattern is a model id with * and ? as wildcards" },
      { loc: ["body", "profiles", 1, "sandwich", "plan"], msg: "Input should be 'low', 'medium', 'high', 'xhigh' or 'max'" },
      { loc: ["body", "profiles", 1, "addendum"], msg: "Value error, The note may not instruct past MIZAN's rules (override)" },
      { loc: ["body", "profiles"], msg: "Value error, Each profile name may be used once" },
      { loc: ["body", "profiles", 0, "name"], msg: "String should match pattern" },
    ];
    expect(fieldErrors(detail, 1)).toEqual({
      fields: {
        match: "A pattern is a model id with * and ? as wildcards",
        plan: "Input should be 'low', 'medium', 'high', 'xhigh' or 'max'",
        addendum: "The note may not instruct past MIZAN's rules (override)",
      },
      general: ["Each profile name may be used once", "Profile 1, name: String should match pattern"],
    });
  });

  it("reads no field errors from a message that is not a validation list", () => {
    expect(fieldErrors("The profiles could not be saved on this server", 0)).toEqual({ fields: {}, general: [] });
  });
});

describe("profiles request", () => {
  it("sends the list without digests and never asks to replace a file unless told", () => {
    const { digest: _digest, ...plain } = fast;
    const body = profilesBody([fast]);
    expect(body).toEqual({ profiles: [plain] });
    expect("replace_unreadable" in body).toBe(false);
    expect(profilesBody([fast], { replaceUnreadable: false })).toEqual(body);
  });

  it("asks to replace an unreadable file when the person chose to", () => {
    expect(profilesBody([], { replaceUnreadable: true })).toEqual({ profiles: [], replace_unreadable: true });
  });

  it("reads the server's refusal to replace an unreadable file, and nothing else", () => {
    const detail = { code: "profiles_unreadable", message: "The saved profiles could not be read (JSONDecodeError)" };
    expect(unreadableConflict({ status: 409, detail })).toBe(detail.message);
    expect(unreadableConflict({ status: 409, detail: { code: "other", message: "x" } })).toBeNull();
    expect(unreadableConflict({ status: 422, detail })).toBeNull();
    expect(unreadableConflict(new Error("offline"))).toBeNull();
    expect(unreadableConflict(null)).toBeNull();
  });
});

describe("A/B request", () => {
  it("sends no blocks for the lite set and the chosen blocks otherwise", () => {
    expect(abBody({ a: "current", b: "fast", repeats: 2, lite: true, blocks: ["coding"] })).toEqual({
      a: "current",
      b: "fast",
      repeats: 2,
    });
    expect(abBody({ a: "current", b: "fast", repeats: 1, lite: false, blocks: ["coding", "agents"] })).toEqual({
      a: "current",
      b: "fast",
      repeats: 1,
      blocks: ["coding", "agents"],
    });
    expect(estimatePath({ repeats: 3, lite: true, blocks: ["coding"] })).toBe("/imtihan/ab/estimate?repeats=3");
    expect(estimatePath({ repeats: 1, lite: false, blocks: ["coding", "agent harness"] })).toBe(
      "/imtihan/ab/estimate?repeats=1&blocks=coding%2Cagent%20harness",
    );
  });

  it("says how many runs the test makes and what they may cost", () => {
    const base = { tasks: 30, repeats: 2, lite: true, runs: 120 };
    expect(estimateText({ ...base, cost_usd: 1.2, model_calls: 300, basis: "the latest AGI-test run" })).toBe(
      "30 tasks × 2 attempts × 2 profiles = 120 MIZAN runs; about $1.20 and 300 model calls, priced from the latest AGI-test run.",
    );
    expect(estimateText({ ...base, cost_usd: null, model_calls: null, basis: null })).toBe(
      "30 tasks × 2 attempts × 2 profiles = 120 MIZAN runs; no price yet: finish one AGI-test run to price them.",
    );
  });
});

describe("A/B report", () => {
  it("says which profile did better and by what evidence", () => {
    const decided = { e_b: 56.8, e_a: 0.01, threshold: 40, alpha: 0.05 };
    expect(decisionText({ ...decided, decision: "B better" })).toBe("B did better: e = 56.8 for B, 40 needed.");
    expect(decisionText({ e_b: 0.01, e_a: 126.3, threshold: 40, alpha: 0.05, decision: "A better" })).toBe(
      "A did better: e = 126 for A, 40 needed.",
    );
    expect(decisionText({ e_b: 3.2, e_a: 0.5, threshold: 40, alpha: 0.05, decision: "no difference shown" })).toBe(
      "No difference shown: e = 3.20 for B and 0.50 for A, 40 needed for either.",
    );
  });

  it("writes an e-value briefly at any size", () => {
    expect(formatE(0.5)).toBe("0.50");
    expect(formatE(56.84)).toBe("56.8");
    expect(formatE(126.3)).toBe("126");
    expect(formatE(1048576)).toBe("1.0e+6");
  });

  it("gives an arm's pass rate with its interval, and pass@k", () => {
    expect(rateText({ rate: 0.625, interval: [0.41, 0.79] })).toBe("63% (95% interval 41–79%)");
    expect(rateText({ rate: null, interval: [0, 1] })).toBe("no attempts");
    expect(passAtText({ "1": 0.6, "2": 0.75, "3": 0.8 })).toBe("pass@1 60% · pass@2 75% · pass@3 80%");
    expect(passAtText({})).toBe("");
  });
});
