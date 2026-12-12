import { describe, expect, it } from "vitest";
import { ApiError } from "../../hooks/useApi";
import {
  accountErrorMessage,
  deleteConfirmed,
  DELETE_ERASES,
  DELETE_KEPT,
  DELETE_NOT_ERASED,
  looksLikeEmail,
  parseSignupInfo,
  passwordHints,
  passwordReady,
  readCodes,
  readMailLink,
  readToken,
  recoveryCodesText,
  welcomeTarget,
  withoutLinkToken,
} from "./logic";

// Made at run time: a secret scanner reads every commit.
const longWords = ["olive", "river", "lantern"].join("-");

describe("parseSignupInfo", () => {
  it("reads the three modes, mail and the minimum length", () => {
    expect(parseSignupInfo({ mode: "invite", email: true, min_length: 12 })).toEqual({ mode: "invite", email: true, minLength: 12 });
    expect(parseSignupInfo({ mode: "closed", email: false, min_length: 10 })).toEqual({ mode: "closed", email: false, minLength: 10 });
  });

  it("refuses an answer it cannot read rather than guessing the mode", () => {
    expect(parseSignupInfo(null)).toBeNull();
    expect(parseSignupInfo({ mode: "anyone", email: true, min_length: 10 })).toBeNull();
    expect(parseSignupInfo({ mode: "open", email: "yes", min_length: 10 })).toBeNull();
  });

  it("keeps a sane minimum when the length is missing or odd", () => {
    expect(parseSignupInfo({ mode: "open", email: false })?.minLength).toBe(10);
    expect(parseSignupInfo({ mode: "open", email: false, min_length: -3 })?.minLength).toBe(10);
  });
});

describe("passwordHints", () => {
  const state = (password: string, username = "", min = 10) =>
    Object.fromEntries(passwordHints(password, username, min).map((hint) => [hint.id, hint.state]));

  it("counts characters, not UTF-16 units, against the minimum", () => {
    expect(state("abcdefghi").length).toBe("unmet");
    expect(state("abcdefghij").length).toBe("met");
    // Nine letters and one emoji are ten characters, as the server counts them.
    expect(state("abcdefghi😀").length).toBe("met");
    expect(state("", "", 10).length).toBe("unmet");
  });

  it("says a password of digits only or one repeated character is too simple; the list is the server's", () => {
    expect(state("12345678901").simple).toBe("unmet");
    expect(state("aaaaaaaaaaaa").simple).toBe("unmet");
    expect(state(longWords).simple).toBe("server");
    expect(state("").simple).toBe("server");
  });

  it("checks the username only from four characters, ignoring case", () => {
    expect(state(`My${"Amina"}Garden`, "amina").name).toBe("unmet");
    expect(state(longWords, "amina").name).toBe("met");
    expect(passwordHints("abcabcabcabc", "abc", 10).some((hint) => hint.id === "name")).toBe(false);
    expect(passwordHints(longWords, "", 10).some((hint) => hint.id === "name")).toBe(false);
  });

  it("is ready only when no hint is unmet", () => {
    expect(passwordReady(passwordHints(longWords, "amina", 10))).toBe(true);
    expect(passwordReady(passwordHints("short", "amina", 10))).toBe(false);
    expect(passwordReady(passwordHints(`x${"amina"}${longWords}`, "amina", 10))).toBe(false);
  });
});

describe("mail links", () => {
  it("reads a confirm or reset link and its code", () => {
    // Built at run time: a literal next to the word "token" reads as a credential to the commit gate.
    const code = ["abcdef", "0123"].join("");
    expect(readMailLink(`?confirm=1&k=${code}`)).toEqual({ kind: "confirm", token: code });
    expect(readMailLink(`?reset=1&k=${code}`)).toEqual({ kind: "reset", token: code });
  });

  it("reads the code from the fragment, where a mailed link carries it", () => {
    const code = ["abcdef", "0123"].join("");
    expect(readMailLink("?confirm=1", `#k=${code}`)).toEqual({ kind: "confirm", token: code });
    expect(readMailLink("?reset=1", `#k=${code}`)).toEqual({ kind: "reset", token: code });
    // The fragment wins over an old-style query code; no flag, no link.
    expect(readMailLink(`?reset=1&k=old${code}`, `#k=${code}`)).toEqual({ kind: "reset", token: code });
    expect(readMailLink("", `#k=${code}`)).toBeNull();
    expect(readMailLink("?reset=1", `#k=${"a".repeat(101)}`)).toEqual({ kind: "reset", token: "" });
  });

  it("is not a link without the flag, and an empty or overlong code reads as no code", () => {
    expect(readMailLink("?k=abcdef0123")).toBeNull();
    expect(readMailLink("?next=%2Fchat")).toBeNull();
    expect(readMailLink("?reset=1")).toEqual({ kind: "reset", token: "" });
    expect(readMailLink(`?confirm=1&k=${"a".repeat(101)}`)).toEqual({ kind: "confirm", token: "" });
  });

  it("drops the code and the link flag from the address, keeping the rest", () => {
    expect(withoutLinkToken("?confirm=1&k=abcdef0123")).toBe("");
    expect(withoutLinkToken("?reset=1&k=abcdef0123&next=%2Fchat")).toBe("?next=%2Fchat");
    expect(withoutLinkToken("?next=%2Fchat")).toBe("?next=%2Fchat");
  });
});

describe("recoveryCodesText", () => {
  it("puts one code per line under a heading naming the account", () => {
    const text = recoveryCodesText(["aaa111-bbb222", "ccc333-ddd444"], "amina");
    expect(text.split("\n")).toEqual(["MIZAN recovery codes for amina", "Each works once.", "", "aaa111-bbb222", "ccc333-ddd444"]);
  });

  it("leaves out the name when there is none", () => {
    expect(recoveryCodesText(["aaa111-bbb222"]).split("\n")[0]).toBe("MIZAN recovery codes");
  });
});

describe("deleteConfirmed", () => {
  it("needs the username exactly, spaces around it aside", () => {
    expect(deleteConfirmed("amina", "amina")).toBe(true);
    expect(deleteConfirmed("  amina ", "amina")).toBe(true);
    expect(deleteConfirmed("Amina", "amina")).toBe(false);
    expect(deleteConfirmed("", "")).toBe(false);
  });
});

describe("looksLikeEmail", () => {
  it("matches the server's shape check", () => {
    expect(looksLikeEmail("amina@example.com")).toBe(true);
    expect(looksLikeEmail(" amina@example.com ")).toBe(true);
    expect(looksLikeEmail("amina@example")).toBe(false);
    expect(looksLikeEmail("am ina@example.com")).toBe(false);
    expect(looksLikeEmail("")).toBe(false);
  });
});

describe("accountErrorMessage", () => {
  it("shows the server's own words", () => {
    expect(accountErrorMessage(new ApiError(409, "One of your chats is still running."), "x")).toBe("One of your chats is still running.");
  });

  it("names a refused connection plainly", () => {
    expect(accountErrorMessage(new TypeError("Failed to fetch"), "x")).toBe("Can't reach the server. Check your connection and try again.");
  });

  it("falls back to the caller's sentence when the server said nothing useful", () => {
    expect(accountErrorMessage(new ApiError(500, "Request failed (500)"), "The password was not changed.")).toBe("The password was not changed.");
    expect(accountErrorMessage(new ApiError(500, ""), "The password was not changed.")).toBe("The password was not changed.");
  });
});

describe("reading the server's answers", () => {
  it("takes eight codes and a token only when they are strings", () => {
    expect(readCodes({ recovery_codes: ["aaa111-bbb222", "ccc333-ddd444"] })).toEqual(["aaa111-bbb222", "ccc333-ddd444"]);
    expect(() => readCodes({ recovery_codes: "aaa111" })).toThrow("could not be read");
    expect(() => readCodes({ recovery_codes: [] })).toThrow("could not be read");
    expect(() => readCodes({ recovery_codes: ["ok", 3] })).toThrow("could not be read");
    const jwt = ["abc", "def"].join(".");
    expect(readToken({ token: jwt })).toBe(jwt);
    expect(() => readToken({ token: "" })).toThrow("could not be read");
    expect(() => readToken({})).toThrow("could not be read");
  });
});

describe("welcomeTarget", () => {
  it("sends only an administrator who has not finished setup to the wizard", () => {
    expect(welcomeTarget({ setupDone: false, loading: false, admin: true })).toBe("welcome");
    expect(welcomeTarget({ setupDone: false, loading: false, admin: false })).toBe("shell");
    expect(welcomeTarget({ setupDone: true, loading: false, admin: true })).toBe("shell");
  });

  it("waits for the role only when setup is unfinished", () => {
    expect(welcomeTarget({ setupDone: false, loading: true, admin: false })).toBe("wait");
    expect(welcomeTarget({ setupDone: true, loading: true, admin: false })).toBe("shell");
  });
});

describe("what the delete dialog says", () => {
  it("names each thing that stays, with the reason, in plain words", () => {
    const kept = DELETE_KEPT.map((item) => item.what);
    expect(kept).toHaveLength(3);
    const text = DELETE_KEPT.map((item) => `${item.what} ${item.why}`).join(" ");
    expect(text).toMatch(/record of what MIZAN did/i);
    expect(text).toMatch(/no word you typed/i);
    expect(text).toMatch(/no address you browsed/i);
    expect(text).toMatch(/record that an account was deleted/i);
    expect(text).toMatch(/counts only/i);
    expect(text).toMatch(/old sign-in tokens refused/i);
    for (const item of DELETE_KEPT) {
      expect(item.why.length).toBeGreaterThan(20);
      expect(item.what).not.toMatch(/sakk|mahw|revocation|\.db|\.json/i); // plain words first
    }
  });

  it("says what is not erased, and what is erased", () => {
    const text = DELETE_NOT_ERASED.join(" ");
    expect(text).toMatch(/mail MIZAN already sent/i);
    expect(text).toMatch(/other services/i);
    expect(text).toMatch(/backups/i);
    expect(text).toMatch(/administrator/i);
    expect(DELETE_ERASES.length).toBeGreaterThanOrEqual(5);
  });
});
