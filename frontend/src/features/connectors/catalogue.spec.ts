import { describe, expect, it } from "vitest";
import { matches, plainWords, searchCatalogue } from "./catalogue";
import { normalizeConnector, normalizePreset } from "./types";

const tool = (name: string, extra: Record<string, unknown> = {}) => ({
  name, exposed: `mcp__pets__${name}`, description: `${name} tool`, read_only: false, enabled: true,
  held: false, held_reason: null, new: false, policy: "ask", ...extra,
});

const pets = normalizeConnector({
  id: "c1", name: "Pets", slug: "pets", transport: "openapi", url: "https://api.example.com/v1",
  openapi: { title: "Pet store", spec_url: "https://api.example.com/openapi.json" },
  tools: [
    tool("listPets", { read_only: true, policy: "allow", description: "GET /pets: List every pet" }),
    tool("createPet", { description: "POST /pets: Add a pet" }),
    tool("deletePets", { held: true, held_reason: "new" }),
  ],
});
const notion = normalizeConnector({ id: "c2", name: "Notion", slug: "notion", source: "preset:notion", transport: "http", url: "https://mcp.notion.com/mcp", tools: [] });
const presets = [
  normalizePreset({ id: "notion", name: "Notion", description: "Pages and databases in your workspace", transport: "http", url: "https://mcp.notion.com/mcp", auth: "oauth", official: true }),
  normalizePreset({ id: "slack", name: "Slack", description: "Search channels and send messages", transport: "http", url: "https://mcp.slack.com/mcp", auth: "oauth", official: true }),
  normalizePreset({ id: "gmail", name: "Gmail", description: "Read, draft and label your email", transport: "http", url: "https://gmailmcp.googleapis.com/mcp/v1", auth: "oauth", official: true }),
];

describe("searching your connectors and the catalogue", () => {
  it("matches every word, ignoring case and accents", () => {
    expect(matches("pet LIST", ["Pets", "listPets"])).toBe(true);
    expect(matches("café", ["Cafe menu"])).toBe(true);
    expect(matches("pets slack", ["Pets"])).toBe(false);
    expect(matches("   ", ["anything"])).toBe(true);
  });

  it("finds your own connectors by name, tool and what a tool does", () => {
    expect(searchCatalogue("pet store", [pets, notion], presets).mine.map((c) => c.id)).toEqual(["c1"]);
    expect(searchCatalogue("add a pet", [pets, notion], presets).mine.map((c) => c.id)).toEqual(["c1"]);
    expect(searchCatalogue("", [pets, notion], presets).mine).toHaveLength(2);
  });

  it("lists catalogue apps once, marking those already added", () => {
    const found = searchCatalogue("", [notion], presets).presets;
    expect(found.map((hit) => [hit.preset.id, hit.added])).toEqual([["notion", true], ["slack", false], ["gmail", false]]);
    expect(searchCatalogue("email", [notion], presets).presets.map((hit) => hit.preset.id)).toEqual(["gmail"]);
    expect(searchCatalogue("nothing like it", [notion], presets)).toEqual({ mine: [], presets: [] });
  });
});

describe("what a connector lets MIZAN do, in plain words", () => {
  it("separates looking up from changing, and says which ask first", () => {
    expect(plainWords(pets)).toBe(
      "Lets MIZAN look things up (listPets) and make changes after asking you (createPet). 1 tool is held until you trust it.",
    );
  });

  it("says when a change runs without asking", () => {
    const free = normalizeConnector({ ...pets, tools: [tool("createPet", { policy: "allow" })] });
    expect(plainWords(free)).toBe("Lets MIZAN make changes without asking (createPet).");
  });

  it("shortens long lists and explains a connector with nothing usable", () => {
    const many = normalizeConnector({
      id: "c3", name: "Many", transport: "http",
      tools: ["a", "b", "c", "d", "e"].map((name) => tool(name, { read_only: true, policy: "allow" })),
    });
    expect(plainWords(many)).toBe("Lets MIZAN look things up (a, b, c and 2 more).");
    expect(plainWords(notion)).toBe("Connect it to see what it lets MIZAN do.");
    const off = normalizeConnector({ id: "c4", name: "Off", transport: "http", tools: [tool("x", { policy: "never" })] });
    expect(plainWords(off)).toBe("MIZAN can use none of its tools now: each is off, held or set to never.");
    const agent = normalizeConnector({ id: "c5", name: "Agent", transport: "agui", tools: [] });
    expect(plainWords(agent)).toBe("Lets MIZAN send this outside agent a message and read its answer.");
  });
});
