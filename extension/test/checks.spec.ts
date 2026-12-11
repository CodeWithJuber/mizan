import { describe, expect, it } from "vitest";
import {
  hostOfPattern,
  isOwnServer,
  parseStep,
  patternsFor,
  serverOrigin,
  siteOf,
  sitesFrom,
  twin,
  whoAmI,
} from "../src/lib/checks";
import { Refusal } from "../src/lib/protocol";

function refusal(fn: () => unknown): Refusal {
  try {
    fn();
  } catch (error) {
    if (error instanceof Refusal) return error;
    throw error;
  }
  throw new Error("expected a refusal");
}

describe("siteOf", () => {
  it("gives the host of an http or https page", () => {
    expect(siteOf("https://Shop.Example.org/cart?x=1")).toBe("shop.example.org");
    expect(siteOf("http://127.0.0.1:8080/")).toBe("127.0.0.1");
  });

  it("refuses browser pages, files, scripts and data", () => {
    for (const url of [
      "chrome://settings",
      "edge://flags",
      "about:blank",
      "file:///etc/passwd",
      "javascript:alert(1)",
      "data:text/html,hi",
      "moz-extension://abc/popup.html",
      "chrome-extension://abc/popup.html",
      "view-source:https://example.org/",
    ]) {
      expect(siteOf(url), url).toBe("");
    }
  });

  it("refuses a link with a name or password written in it", () => {
    const withName = new URL("https://example.org/");
    withName.username = "me";
    expect(siteOf(withName.href)).toBe("");
  });

  it("refuses empty, broken, spaced and over-long addresses", () => {
    expect(siteOf("")).toBe("");
    expect(siteOf("not a url")).toBe("");
    expect(siteOf("https://exa mple.org/")).toBe("");
    expect(siteOf(`https://example.org/${"a".repeat(2001)}`)).toBe("");
    expect(siteOf("https://[::1]/")).toBe("");
  });
});

describe("sites", () => {
  it("pairs a host with its www twin, never for an address or a bare name", () => {
    expect(twin("example.org")).toBe("www.example.org");
    expect(twin("www.example.org")).toBe("example.org");
    expect(twin("127.0.0.1")).toBe("");
    expect(twin("localhost")).toBe("");
    expect(patternsFor("example.org")).toEqual(["*://example.org/*", "*://www.example.org/*"]);
  });

  it("reads a host back from a permission pattern and ignores wide ones", () => {
    expect(hostOfPattern("*://shop.example.org/*")).toBe("shop.example.org");
    expect(hostOfPattern("https://shop.example.org/*")).toBe("shop.example.org");
    expect(hostOfPattern("*://*/*")).toBe("");
    expect(hostOfPattern("<all_urls>")).toBe("");
    expect(hostOfPattern("*://*.example.org/*")).toBe("");
  });

  it("keeps only listed sites the browser granted, never MIZAN's own server", () => {
    const granted = ["*://shop.example.org/*", "*://mizan.example.com/*", "*://news.example.com/*"];
    const listed = ["shop.example.org", "mizan.example.com", "gone.example.net"];
    expect(sitesFrom(listed, granted, "mizan.example.com")).toEqual(["shop.example.org"]);
    expect(sitesFrom([], granted, "")).toEqual([]);
  });
});

describe("MIZAN's own server", () => {
  it("is never a site, by any name it answers on", () => {
    for (const host of [
      "mizan.example.com",
      "www.mizan.example.com",
      "localhost",
      "dev.localhost",
      "127.0.0.1",
      "127.8.0.1",
      "0.0.0.0",
    ]) {
      expect(isOwnServer(host, "mizan.example.com"), host).toBe(true);
    }
    expect(isOwnServer("www.example.org", "example.org")).toBe(true);
    expect(isOwnServer("example.org", "www.example.org")).toBe(true);
    for (const host of ["shop.example.org", "mizan.example.com.evil.net", "128.0.0.1", "localhost.example.org"]) {
      expect(isOwnServer(host, "mizan.example.com"), host).toBe(false);
    }
    // With no server saved yet, only loopback is refused.
    expect(isOwnServer("shop.example.org", "")).toBe(false);
    expect(isOwnServer("localhost", "")).toBe(true);
    const granted = ["*://www.mizan.example.com/*", "*://localhost/*", "*://127.0.0.1/*", "*://shop.example.org/*"];
    const listed = ["www.mizan.example.com", "localhost", "127.0.0.1", "shop.example.org"];
    expect(sitesFrom(listed, granted, "mizan.example.com")).toEqual(["shop.example.org"]);
  });
});

describe("serverOrigin", () => {
  it("takes an https address, with or without the scheme", () => {
    expect(serverOrigin("mizan.example.com")).toBe("https://mizan.example.com");
    expect(serverOrigin(" https://mizan.example.com:8443/settings/devices ")).toBe(
      "https://mizan.example.com:8443",
    );
  });

  it("takes plain http only on this computer", () => {
    expect(serverOrigin("http://127.0.0.1:8000")).toBe("http://127.0.0.1:8000");
    expect(serverOrigin("http://localhost:8000/")).toBe("http://localhost:8000");
    expect(() => serverOrigin("http://mizan.example.com")).toThrow(/https/);
  });

  it("refuses an address with a name in it, other schemes and nothing at all", () => {
    expect(() => serverOrigin("")).toThrow();
    expect(() => serverOrigin("ftp://mizan.example.com")).toThrow();
    const withName = new URL("https://mizan.example.com/");
    withName.username = "me";
    expect(() => serverOrigin(withName.href)).toThrow();
  });
});

describe("parseStep", () => {
  const expectSite = { site: "shop.example.org", label: "Apply coupon" };

  it("keeps a well-formed step", () => {
    expect(parseStep({ action: "goto", url: "https://shop.example.org/" })).toEqual({
      action: "goto",
      url: "https://shop.example.org/",
    });
    expect(parseStep({ action: "click", ref: "e12", expect: expectSite, send: false })).toEqual({
      action: "click",
      ref: "e12",
      expect: expectSite,
      send: false,
    });
    expect(
      parseStep({ action: "fill", ref: "e2", value: "SAVE10", expect: { site: "shop.example.org" } }),
    ).toMatchObject({ action: "fill", value: "SAVE10" });
  });

  it("caps what a read and a wait may ask for", () => {
    expect(parseStep({ action: "read", max_chars: 10 ** 9, max_elements: 10 ** 9 })).toEqual({
      action: "read",
      max_chars: 20000,
      max_elements: 300,
    });
    expect(parseStep({ action: "wait", ms: 10 ** 9 })).toEqual({ action: "wait", ms: 10000 });
    expect(parseStep({ action: "wait" })).toEqual({ action: "wait", ms: 1000 });
  });

  it("refuses an act that does not carry what MIZAN checked", () => {
    expect(refusal(() => parseStep({ action: "click", ref: "e1" })).code).toBe("bad_step");
    expect(
      refusal(() => parseStep({ action: "press", key: "Enter", expect: { site: "" } })).code,
    ).toBe("bad_step");
  });

  it("refuses unknown actions, refs, keys and values", () => {
    for (const raw of [
      null,
      "goto",
      { action: "eval" },
      { action: "goto" },
      { action: "click", ref: "button.buy", expect: expectSite },
      { action: "press", key: "Control+a", expect: expectSite },
      { action: "fill", ref: "e1", value: "", expect: expectSite },
      { action: "fill", ref: "e1", value: "x".repeat(2001), expect: expectSite },
      { action: "fill", ref: "e1", value: 5, expect: expectSite },
      { action: "click", ref: "e1", expect: expectSite, send: "yes" },
      { action: "wait", ms: -1 },
    ]) {
      expect(refusal(() => parseStep(raw)).code, JSON.stringify(raw)).toBe("bad_step");
    }
  });
});

describe("whoAmI", () => {
  it("names the browser and its system for Settings → Devices", () => {
    expect(
      whoAmI(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36 Edg/143.0",
      ),
    ).toEqual({ name: "Edge on Windows", platform: "windows" });
    expect(whoAmI("Mozilla/5.0 (Android 15; Mobile; rv:146.0) Gecko/146.0 Firefox/146.0")).toEqual({
      name: "Firefox on Android",
      platform: "android",
    });
    expect(
      whoAmI(
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Safari/605.1.15",
      ),
    ).toEqual({ name: "Safari on macOS", platform: "macos" });
    expect(whoAmI("")).toEqual({ name: "Browser", platform: "other" });
  });
});
