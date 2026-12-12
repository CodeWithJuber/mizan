import { describe, expect, it } from "vitest";
import { groupByProvider, normalizeModels, priceText } from "./logic";

const raw = {
  default: "claude-opus-5-5",
  total: 3,
  models: [
    { id: "claude-opus-5-5", name: "Claude Opus 5.5", provider: "anthropic", provider_name: "Anthropic", input_per_million: 5, output_per_million: 25, context: 200000, vision: true, default: true },
    { id: "gpt-x", name: "", provider: "openai", provider_name: "OpenAI", input_per_million: 1.25, output_per_million: 10, context: 400000, vision: true, default: false },
    { id: "llama3.3", name: "Llama 3.3", provider: "ollama", provider_name: "Ollama", input_per_million: null, output_per_million: null, context: 0, vision: false, default: false },
    { name: "no id" },
  ],
};

describe("the models a person may pick", () => {
  it("reads the list defensively: a model without an id is dropped, a missing name is its id", () => {
    const list = normalizeModels(raw);
    expect(list.default).toBe("claude-opus-5-5");
    expect(list.models.map((model) => model.id)).toEqual(["claude-opus-5-5", "gpt-x", "llama3.3"]);
    expect(list.models[1].name).toBe("gpt-x");
    expect(normalizeModels({}).models).toEqual([]);
  });

  it("says the price per million tokens, or that it is unknown or free", () => {
    const [opus, gpt, llama] = normalizeModels(raw).models;
    expect(priceText(opus)).toBe("$5 in · $25 out per million tokens");
    expect(priceText(gpt)).toBe("$1.25 in · $10 out per million tokens");
    expect(priceText(llama)).toBe("Price unknown");
    expect(priceText({ ...llama, input_per_million: 0, output_per_million: 0 })).toBe("Free (runs on a server you run)");
  });

  it("groups by provider, in the order the server gave", () => {
    const groups = groupByProvider(normalizeModels(raw).models);
    expect(groups.map((group) => [group.provider, group.models.length])).toEqual([["Anthropic", 1], ["OpenAI", 1], ["Ollama", 1]]);
  });
});
