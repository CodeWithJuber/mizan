import { describe, expect, it } from "vitest";
import { shareError } from "./api";
import {
  expiryDays, expiryWords, hiddenWords, kindWords, shareCode, shareUrl, sizeWords, stepLine, takenWords, viewsWords,
  webLink,
} from "./logic";

// Built at run time: 22 characters of the code alphabet, not a real code.
const CODE = `${"a".repeat(10)}_-${"B".repeat(10)}`;

describe("shareCode", () => {
  it("reads the code of a share page only", () => {
    expect(shareCode(`/s/${CODE}`)).toBe(CODE);
    expect(shareCode(`/s/${CODE}/`)).toBe(CODE);
    expect(shareCode("/s/short")).toBeNull();
    expect(shareCode(`/s/${CODE}x`)).toBeNull();
    expect(shareCode(`/chat/${CODE}`)).toBeNull();
    expect(shareCode(`/s/${CODE}/more`)).toBeNull();
    expect(shareCode(`/s/${CODE.slice(0, 19)}%2F`)).toBeNull();
    expect(shareCode("")).toBeNull();
  });
});

describe("shareUrl", () => {
  it("joins the origin and the page path once", () => {
    expect(shareUrl("https://mizan.example/", CODE)).toBe(`https://mizan.example/s/${CODE}`);
    expect(shareUrl("http://127.0.0.1:4189", CODE)).toBe(`http://127.0.0.1:4189/s/${CODE}`);
  });
});

describe("expiry", () => {
  it("maps each choice to days, never to null by mistake", () => {
    expect(expiryDays("1")).toBe(1);
    expect(expiryDays("30")).toBe(30);
    expect(expiryDays("never")).toBeNull();
    expect(expiryDays("bogus")).toBe(7);
  });

  it("says when a link stops opening", () => {
    expect(expiryWords({ expires: null, expired: false })).toBe("Never stops opening");
    expect(expiryWords({ expires: "2026-12-16T10:00:00+00:00", expired: false })).toMatch(/^Stops opening on /);
    expect(expiryWords({ expires: "2026-12-01T10:00:00+00:00", expired: true })).toMatch(/^Expired on /);
  });
});

describe("words", () => {
  it("counts views and names kinds", () => {
    expect(viewsWords(0)).toBe("0 views");
    expect(viewsWords(1)).toBe("1 view");
    expect(kindWords("message")).toBe("One answer");
  });

  it("writes a step in plain words", () => {
    expect(stepLine({ label: "Searched the web", count: 2, ok: true })).toBe("Searched the web (2)");
    expect(stepLine({ label: "Ran Python code", count: 1, ok: false })).toBe("Ran Python code, did not succeed");
  });

  it("gives sizes and the snapshot's date", () => {
    expect(sizeWords(15)).toBe("15 bytes");
    expect(sizeWords(2048)).toBe("2.0 KB");
    expect(sizeWords(3 * 1024 * 1024)).toBe("3.0 MB");
    expect(takenWords(null)).toBe("Shared snapshot");
    expect(takenWords("not a date")).toBe("Shared snapshot");
    expect(takenWords("2026-12-09T10:42:00+00:00")).toMatch(/^Shared snapshot taken on /);
  });

  it("keeps only web addresses as links", () => {
    expect(webLink("https://a.example/p")).toBe("https://a.example/p");
    expect(webLink("javascript:alert(1)")).toBeUndefined();
    expect(webLink(undefined)).toBeUndefined();
  });
});

describe("shareError", () => {
  it("reads the server's code and message", () => {
    const error = shareError(422, { detail: { code: "nothing_to_share", message: "This chat has no messages yet" } });
    expect(error.code).toBe("nothing_to_share");
    expect(error.message).toBe("This chat has no messages yet");
    expect(shareError(404, { detail: "No link with that id", error: { code: "not_found" } }).code).toBe("not_found");
    expect(shareError(502, null).message).toBe("Request failed (502)");
  });
});

describe("hiddenWords", () => {
  it("says how many values the copy hides, and nothing when none", () => {
    expect(hiddenWords(0)).toBe("");
    expect(hiddenWords(undefined)).toBe("");
    expect(hiddenWords(1)).toBe(
      "1 value that looks like a key, a code or a private link is hidden in this copy: it reads [redacted…].",
    );
    expect(hiddenWords(3)).toBe(
      "3 values that look like keys, codes or private links are hidden in this copy: they read [redacted…].",
    );
  });
});
