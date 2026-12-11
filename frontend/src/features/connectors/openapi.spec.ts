import { describe, expect, it } from "vitest";
import { createBody, draftFromConnector, draftFromPreset, emptyDraft, newRow, patchBody, redirectAddress, validateDraft } from "./logic";
import { normalizeConnector, normalizePreset } from "./types";

const key = () => `k-${Math.random().toString(36).slice(2)}`;

describe("an API connector (OpenAPI)", () => {
  it("sends the document's address, the key header and an optional server URL", () => {
    const secret = key();
    const draft = {
      ...emptyDraft("openapi"),
      name: "Pets",
      headers: [newRow({ key: "X-API-Key", value: secret })],
      openapi: { source: "url" as const, spec_url: "https://api.example.com/openapi.json", document: "", file_name: "" },
    };
    expect(validateDraft(draft, true)).toEqual({});
    expect(createBody(draft)).toEqual({
      name: "Pets", transport: "openapi", source: "",
      headers: { "X-API-Key": secret },
      openapi: { spec_url: "https://api.example.com/openapi.json" },
    });
    expect(createBody({ ...draft, url: "https://api.example.com/v2" }).url).toBe("https://api.example.com/v2");
  });

  it("sends a chosen file's text instead of an address", () => {
    const draft = {
      ...emptyDraft("openapi"),
      name: "Pets",
      openapi: { source: "file" as const, spec_url: "", document: "openapi: 3.1.0\npaths: {}\n", file_name: "pets.yaml" },
    };
    expect(createBody(draft).openapi).toEqual({ document: "openapi: 3.1.0\npaths: {}\n" });
  });

  it("says what is missing: the document, an https address, a file small enough", () => {
    const base = { ...emptyDraft("openapi"), name: "Pets" };
    expect(validateDraft(base, true).openapi).toBe("Enter the address of the API's OpenAPI document, or choose the file.");
    expect(validateDraft({ ...base, openapi: { ...base.openapi, spec_url: "http://api.example.com/openapi.json" } }, true).openapi)
      .toBe("Use an https:// address for the document.");
    expect(validateDraft({ ...base, url: "ftp://x", openapi: { ...base.openapi, spec_url: "https://a.example/o.json" } }, true).url)
      .toBe("Use an https:// address.");
    const big = { ...base.openapi, source: "file" as const, document: "x".repeat(2_000_001), file_name: "big.json" };
    expect(validateDraft({ ...base, openapi: big }, true).openapi).toBe("The file is larger than 2 MB.");
  });

  it("an edit never sends the address or a new type: they are fixed once added", () => {
    const connector = normalizeConnector({
      id: "c1", name: "Pets", transport: "openapi", url: "https://api.example.com/v1", header_names: ["X-API-Key"], tools: [],
    });
    const draft = { ...draftFromConnector(connector), name: "My pets", url: "https://elsewhere.example/v1" };
    expect(patchBody(draft, connector)).toEqual({ name: "My pets" });
  });
});

describe("a preset whose vendor needs a client made first", () => {
  const slack = normalizePreset({
    id: "slack", name: "Slack", transport: "http", url: "https://mcp.slack.com/mcp", auth: "oauth", official: true,
    registration: "client", scopes: ["search:read.public", "chat:write"], client_setup: "Create a Slack app.", checked: "2026-12-11",
  });

  it("prefills its scopes and asks for the client ID", () => {
    const draft = draftFromPreset(slack);
    expect(draft.oauth.scopes).toBe("search:read.public chat:write");
    expect(draft.origin).toMatchObject({ registration: "client", client_setup: "Create a Slack app." });
    expect(validateDraft({ ...draft }, true).oauth).toBe("Slack needs a client you make first: enter its client ID.");
    expect(validateDraft({ ...draft, oauth: { ...draft.oauth, client_id: "123.456" } }, true).oauth).toBeUndefined();
  });

  it("a preset that registers by itself needs no client", () => {
    const notion = normalizePreset({ id: "notion", name: "Notion", transport: "http", url: "https://mcp.notion.com/mcp", auth: "oauth", registration: "dcr" });
    expect(validateDraft(draftFromPreset(notion), true)).toEqual({});
  });

  it("gives the address to enter as the client's redirect", () => {
    expect(redirectAddress("https://mizan.example")).toBe("https://mizan.example/api/connectors/oauth/callback");
    expect(redirectAddress("https://mizan.example/")).toBe("https://mizan.example/api/connectors/oauth/callback");
  });
});
