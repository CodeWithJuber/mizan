import { afterEach, describe, expect, it, vi } from "vitest";
import { draftLeft, siteError, siteLink, sitesApi, siteSummary, splitSites, type Site } from "./sites";

const NOW = Date.parse("2026-12-11T10:00:00Z");

function site(overrides: Partial<Site> = {}): Site {
  return {
    id: "a".repeat(32),
    workspace_id: "ws-1",
    status: "draft",
    url: `/sites/${"b".repeat(64)}/`,
    digest: "c".repeat(64),
    files: 2,
    bytes: 1536,
    paths: ["assets/app.js", "index.html"],
    indexable: false,
    created_at: "2026-12-11T09:55:00Z",
    published_at: null,
    expires_at: "2026-12-11T10:10:00Z",
    ...overrides,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("splitSites", () => {
  it("is empty for no sites", () => {
    expect(splitSites([], NOW)).toEqual({ draft: null, published: [] });
  });

  it("takes the newest draft still open and lists published sites newest first", () => {
    const older = site({ id: "1".repeat(32), created_at: "2026-12-11T09:50:00Z" });
    const newer = site({ id: "2".repeat(32), created_at: "2026-12-11T09:58:00Z" });
    const first = site({ id: "3".repeat(32), status: "published", published_at: "2026-12-01T00:00:00Z", expires_at: null });
    const last = site({ id: "4".repeat(32), status: "published", published_at: "2026-12-10T00:00:00Z", expires_at: null });
    const split = splitSites([older, first, newer, last], NOW);
    expect(split.draft?.id).toBe(newer.id);
    expect(split.published.map((item) => item.id)).toEqual([last.id, first.id]);
  });

  it("never offers an expired draft to publish", () => {
    const gone = site({ expires_at: "2026-12-11T10:00:00Z" });
    expect(splitSites([gone], NOW).draft).toBeNull();
  });
});

describe("draftLeft", () => {
  it("says how long the draft stays, rounding up to a minute", () => {
    expect(draftLeft(site(), NOW)).toBe("Expires in 10 minutes");
    expect(draftLeft(site({ expires_at: "2026-12-11T10:00:20Z" }), NOW)).toBe("Expires in 1 minute");
  });

  it("says when it has expired, or nothing for a published site", () => {
    expect(draftLeft(site({ expires_at: "2026-12-11T09:59:00Z" }), NOW)).toBe("Expired: make a new draft");
    expect(draftLeft(site({ status: "published", expires_at: null }), NOW)).toBe("");
  });
});

describe("siteLink and siteSummary", () => {
  it("makes the server's path a full link on this origin", () => {
    expect(siteLink("/sites/abc/", "https://mizan.example")).toBe("https://mizan.example/sites/abc/");
  });

  it("names the files, their size and whether search engines may list it", () => {
    expect(siteSummary(site())).toBe("2 files · 1.5 KB · hidden from search engines");
    expect(siteSummary(site({ files: 1, bytes: 10, indexable: true }))).toBe("1 file · 10 B · search engines may list it");
  });
});

describe("siteError", () => {
  it("says what to do for a project that was never built", () => {
    expect(siteError("site_not_built", "")).toMatch(/npm run build/);
  });

  it("keeps the server's own words otherwise, with a plain fallback", () => {
    expect(siteError("site_too_large", "dist/ is larger than the 10 MB a site may be.")).toBe(
      "dist/ is larger than the 10 MB a site may be.",
    );
    expect(siteError("", "")).toBe("The request failed. Try again.");
  });
});

describe("sitesApi", () => {
  it("reads the typed error the server sends", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(
      JSON.stringify({ detail: { code: "site_changed", message: "Look at it again." } }),
      { status: 409, headers: { "Content-Type": "application/json" } },
    )));
    await expect(sitesApi("ws-1", "/x/publish", { method: "POST" })).rejects.toMatchObject({
      status: 409, code: "site_changed", message: "Look at it again.",
    });
  });

  it("asks for the project's own sites", async () => {
    const seen: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      seen.push(String(input));
      return new Response(JSON.stringify({ sites: [], total: 0 }), { status: 200 });
    }));
    await sitesApi("ws 1", "?limit=100");
    expect(seen[0]).toMatch(/\/workspaces\/ws%201\/sites\?limit=100$/);
  });
});
