import { describe, expect, it } from "vitest";
import {
  IDLE,
  contextLength,
  engineWords,
  gb,
  memoryShare,
  params,
  pullPercent,
  pullStep,
  sourceWords,
  type Measured,
  type PullState,
} from "./logic";

describe("gb", () => {
  it("shows one decimal below 100 GB, whole numbers above", () => {
    expect(gb(7.849)).toBe("7.8 GB");
    expect(gb(31.25)).toBe("31.3 GB");
    expect(gb(192.4)).toBe("192 GB");
  });

  it("shows MB below one GB and a dash for what is unknown", () => {
    expect(gb(0.5)).toBe("512 MB");
    expect(gb(0)).toBe("0 MB");
    expect(gb(null)).toBe("—");
    expect(gb(undefined)).toBe("—");
    expect(gb(Number.NaN)).toBe("—");
    expect(gb(-1)).toBe("—");
  });
});

describe("memoryShare", () => {
  it("is the share of the memory the model needs", () => {
    expect(memoryShare(8, 32)).toBe(0.25);
    expect(memoryShare(0, 32)).toBe(0);
  });

  it("never passes 1", () => {
    expect(memoryShare(40, 32)).toBe(1);
  });

  it("is unknown when the memory is unknown, never a full bar", () => {
    expect(memoryShare(8, null)).toBeNull();
    expect(memoryShare(8, 0)).toBeNull();
    expect(memoryShare(Number.NaN, 8)).toBeNull();
  });
});

describe("params and contextLength", () => {
  it("writes sizes the way model cards do", () => {
    expect(params(8.03)).toBe("8B");
    expect(params(0.6)).toBe("0.6B");
    expect(params(1.54)).toBe("1.5B");
    expect(params(1500)).toBe("1.5T");
    expect(params(0)).toBe("—");
    expect(contextLength(8192)).toBe("8K");
    expect(contextLength(131072)).toBe("128K");
    expect(contextLength(1048576)).toBe("1M");
    expect(contextLength(0)).toBe("—");
  });
});

describe("sourceWords", () => {
  const field = (over: Partial<Measured<number>>): Measured<number> => ({
    value: 31.2,
    source: "probe",
    available: true,
    reason: null,
    ...over,
  });

  it("says whether a value was measured or set by an administrator", () => {
    expect(sourceWords(field({}))).toBe("measured");
    expect(sourceWords(field({ source: "override" }))).toBe("set by an administrator");
  });

  it("gives the probe's reason when it could not be read", () => {
    expect(sourceWords(field({ value: null, available: false, reason: "nvidia-smi is not installed" }))).toBe(
      "nvidia-smi is not installed",
    );
    expect(sourceWords(field({ value: null, available: false, reason: "" }))).toBe("could not be read");
  });
});

describe("engineWords", () => {
  it("names llmfit with its version, or MIZAN's estimate with its catalogue", () => {
    expect(engineWords({ engine: "llmfit", engine_version: "llmfit 1.1.22", llmfit: { available: true, reason: "" } }))
      .toBe("llmfit 1.1.22");
    expect(engineWords({ engine: "llmfit", engine_version: "1.1.22", llmfit: { available: true, reason: "" } }))
      .toBe("llmfit 1.1.22");
    expect(engineWords({ engine: "llmfit", engine_version: "", llmfit: { available: true, reason: "" } }))
      .toBe("llmfit");
    expect(engineWords({ engine: "mizan", engine_version: "catalogue 95bfc5abfa21", llmfit: { available: false, reason: "" } }))
      .toBe("MIZAN's estimate (catalogue 95bfc5abfa21)");
  });
});

describe("pullStep", () => {
  const run = (...events: (Record<string, unknown> & { type: string })[]): PullState =>
    events.reduce(pullStep, IDLE);

  it("follows Ollama's progress and ends done on success", () => {
    const halfway = run({ type: "progress", status: "pulling manifest" }, {
      type: "progress",
      status: "pulling 6a0746a1ec1a",
      total: 4000,
      completed: 2000,
    });
    expect(halfway).toEqual({ status: "pulling", message: "pulling 6a0746a1ec1a", total: 4000, completed: 2000 });
    expect(pullPercent(halfway)).toBe(50);
    const done = run({ type: "progress", status: "success" }, { type: "done", status: "success" });
    expect(done.status).toBe("done");
  });

  it("drops the last layer's size on a step that has none", () => {
    const next = run(
      { type: "progress", status: "pulling layer", total: 10, completed: 10 },
      { type: "progress", status: "verifying sha256 digest" },
    );
    expect(next.total).toBeNull();
    expect(pullPercent(next)).toBeNull();
  });

  it("fails with Ollama's words, or says it stopped early", () => {
    expect(run({ type: "error", message: "pull model manifest: file does not exist" })).toMatchObject({
      status: "failed",
      message: "pull model manifest: file does not exist",
    });
    expect(run({ type: "error" }).message).toBe("Ollama refused the pull");
    expect(run({ type: "progress", status: "pulling" }, { type: "done", status: "incomplete" })).toMatchObject({
      status: "failed",
      message: "pulling",
    });
    expect(run({ type: "done", status: "incomplete" }).message).toBe("Ollama stopped before it finished");
  });

  it("ignores events it does not know and bad sizes", () => {
    expect(run({ type: "ping" })).toEqual(IDLE);
    const odd = run({ type: "progress", status: "x", total: -5, completed: 3 });
    expect(odd.total).toBeNull();
    expect(pullPercent({ ...IDLE, total: 10, completed: 25 })).toBe(100);
  });
});
