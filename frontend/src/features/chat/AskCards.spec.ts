import { describe, expect, it } from "vitest";
import { askFromReply, parseAsks } from "./AskCards";

describe("parseAsks", () => {
  it("reads one request per line", () => {
    expect(parseAsks("search the web for constrained decoding\nrun this code\n")).toEqual([
      "search the web for constrained decoding",
      "run this code",
    ]);
  });

  it("strips bullets, numbers, quotes and backticks", () => {
    expect(parseAsks('- `search the web for x`\n2. "build a todo app"\n• use my GitHub to list issues')).toEqual([
      "search the web for x",
      "build a todo app",
      "use my GitHub to list issues",
    ]);
  });

  it("drops empty, duplicate and overlong lines and keeps at most four", () => {
    const long = "a".repeat(201);
    expect(parseAsks(`one\n\nOne\n${long}\ntwo\nthree\nfour\nfive`)).toEqual(["one", "two", "three", "four"]);
  });

  it("keeps only finished lines while the block streams", () => {
    expect(parseAsks("search the web for x\nrun th", true)).toEqual(["search the web for x"]);
  });

  it("reads Urdu and Hindi requests as written", () => {
    expect(parseAsks("web par dhoondo: quantum decoding\nیہ کوڈ چلاؤ")).toEqual(["web par dhoondo: quantum decoding", "یہ کوڈ چلاؤ"]);
  });
});

describe("askFromReply", () => {
  const answer = "No tool here.\n\n```ask\nsearch the web for a\nsearch the web for b\n```";
  it("maps a bare number to that ask line", () => {
    expect(askFromReply("1", answer)).toBe("search the web for a");
    expect(askFromReply(" 2) ", answer)).toBe("search the web for b");
  });
  it("leaves other replies and missing lines alone", () => {
    expect(askFromReply("3", answer)).toBeNull();
    expect(askFromReply("1 please explain", answer)).toBeNull();
    expect(askFromReply("1", "an answer with no ask block")).toBeNull();
    expect(askFromReply("1", undefined)).toBeNull();
  });
});
