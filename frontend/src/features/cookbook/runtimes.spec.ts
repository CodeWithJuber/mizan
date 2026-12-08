import { describe, expect, it } from "vitest";
import type { RuntimeSetting } from "../../utils/runtimeSettings";
import { LOCAL_RUNTIMES, isOn, runtimeChanges, runtimeSettings } from "./runtimes";

const setting = (key: string, over: Partial<RuntimeSetting> = {}): RuntimeSetting => ({
  key,
  group: "Local models",
  label: key,
  kind: key.endsWith("_URL") ? "url" : "secret",
  description: "",
  default: "",
  choices: [],
  minimum: null,
  maximum: null,
  apply: "provider",
  source: "default",
  restart_pending: false,
  value: key.endsWith("_URL") ? "" : null,
  is_set: false,
  ...over,
});

const vllm = LOCAL_RUNTIMES.find((runtime) => runtime.name === "vllm")!;

describe("LOCAL_RUNTIMES", () => {
  it("names the three runtimes and the settings the server keeps for them", () => {
    expect(LOCAL_RUNTIMES.map((runtime) => runtime.name)).toEqual(["llamacpp", "vllm", "lmstudio"]);
    for (const runtime of LOCAL_RUNTIMES) {
      expect(runtime.urlKey).toMatch(/_URL$/);
      expect(runtime.keyKey).toMatch(/_API_KEY$/);
      expect(runtime.example).toMatch(/^http:\/\/(127\.0\.0\.1|localhost):\d+/);
    }
  });
});

describe("runtimeSettings", () => {
  it("finds a runtime's URL and key, or nothing on a server that has neither", () => {
    const settings = [setting("VLLM_URL"), setting("VLLM_API_KEY"), setting("OLLAMA_URL")];
    expect(runtimeSettings(settings, vllm)?.url.key).toBe("VLLM_URL");
    expect(runtimeSettings(settings, vllm)?.key.key).toBe("VLLM_API_KEY");
    expect(runtimeSettings([setting("VLLM_URL")], vllm)).toBeNull();
    expect(runtimeSettings([], vllm)).toBeNull();
  });
});

describe("runtimeChanges", () => {
  const pair = { url: setting("VLLM_URL"), key: setting("VLLM_API_KEY") };

  it("sends a new URL, trimmed, and a key only when one is typed", () => {
    expect(runtimeChanges(pair, " http://127.0.0.1:8000 ", "")).toEqual({ VLLM_URL: "http://127.0.0.1:8000" });
    expect(runtimeChanges(pair, "http://127.0.0.1:8000", "  ")).toEqual({ VLLM_URL: "http://127.0.0.1:8000" });
    const typed = ["typed", "by", "the", "admin"].join("-");
    expect(runtimeChanges(pair, "", typed)).toEqual({ VLLM_API_KEY: typed });
  });

  it("sends nothing when nothing changed", () => {
    const on = { ...pair, url: setting("VLLM_URL", { value: "http://127.0.0.1:8000", source: "admin" }) };
    expect(runtimeChanges(on, "http://127.0.0.1:8000", "")).toEqual({});
    expect(runtimeChanges(pair, "", "")).toEqual({});
  });

  it("removes a saved URL when cleared, and overrides one from .env with empty", () => {
    const saved = { ...pair, url: setting("VLLM_URL", { value: "http://10.0.0.5:8000", source: "admin" }) };
    expect(runtimeChanges(saved, "  ", "")).toEqual({ VLLM_URL: null });
    const fromEnv = { ...pair, url: setting("VLLM_URL", { value: "http://10.0.0.5:8000", source: "environment" }) };
    expect(runtimeChanges(fromEnv, "", "")).toEqual({ VLLM_URL: "" });
  });
});

describe("isOn", () => {
  it("is on once a URL is set", () => {
    expect(isOn({ url: setting("VLLM_URL", { value: "http://127.0.0.1:8000" }) })).toBe(true);
    expect(isOn({ url: setting("VLLM_URL", { value: " " }) })).toBe(false);
    expect(isOn({ url: setting("VLLM_URL", { value: null }) })).toBe(false);
  });
});
