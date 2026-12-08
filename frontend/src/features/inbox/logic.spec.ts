import { describe, expect, it } from "vitest";
import {
  PRESETS, TRIAGES, accountState, canEdit, draftStatusWords, errorOf, fieldFor, percent, presetFor, remindAt,
  replyToNote, tomorrowMorning, triageLabel, triageTone, triageWords,
} from "./logic";

describe("replyToNote", () => {
  const sender = { reply_to: "", sender_address: "bilal@example.net" };
  it("names both addresses when the reply goes to a Reply-To that is not the sender", () => {
    const other = { ...sender, reply_to: "Billing@Pay.example.org" };
    expect(replyToNote("billing@pay.example.org", other)).toBe(
      "Replies go to Billing@Pay.example.org, not the sender bilal@example.net.",
    );
  });
  it("says nothing when there is no Reply-To, it is the sender, or the reply goes elsewhere", () => {
    expect(replyToNote("bilal@example.net", sender)).toBeNull();
    expect(replyToNote("bilal@example.net", { ...sender, reply_to: "BILAL@example.net" })).toBeNull();
    expect(replyToNote("bilal@example.net", { ...sender, reply_to: "x@pay.example.org" })).toBeNull();
    expect(replyToNote("x@pay.example.org", { reply_to: "x@pay.example.org", sender_address: "" })).toBeNull();
  });
});

describe("triage words", () => {
  it("names every label in words, never by colour alone", () => {
    expect(TRIAGES.map(triageWords)).toEqual(["To do", "Reply", "Read later", "Ignore"]);
    for (const label of TRIAGES) expect(triageTone(label)).toMatch(/text-(foreground|muted-foreground)/);
  });

  it("says when MIZAN is unsure and when the label is the person's own", () => {
    expect(triageLabel({ triage: "reply", unsure: true, labelled_by: "mizan" })).toBe("Reply (unsure)");
    expect(triageLabel({ triage: "reply", unsure: false, labelled_by: "mizan" })).toBe("Reply");
    expect(triageLabel({ triage: "ignore", unsure: true, labelled_by: "you" })).toBe("Ignore (yours)");
  });

  it("keeps a probability between 0% and 100%", () => {
    expect(percent(0.456)).toBe("46%");
    expect(percent(-1)).toBe("0%");
    expect(percent(2)).toBe("100%");
  });
});

describe("presets", () => {
  it("fills Gmail and Outlook servers on encrypted ports, with the app-password hint", () => {
    expect(presetFor(" Amina@Gmail.com ")).toBe(PRESETS.gmail);
    expect(presetFor("a@hotmail.com")).toBe(PRESETS.outlook);
    expect(presetFor("a@example.com")).toBeNull();
    expect(presetFor("no-at-sign")).toBeNull();
    expect(PRESETS.gmail.imap_port).toBe(993);
    expect([465, 587]).toContain(PRESETS.outlook.smtp_port);
    expect(PRESETS.gmail.hint).toMatch(/app password/);
    expect(PRESETS.gmail.hint).toMatch(/Gmail connector/);
    expect(PRESETS.outlook.hint).toMatch(/Outlook connector/);
  });
});

describe("errorOf", () => {
  it("reads a typed Inbox error", () => {
    const body = { detail: { code: "auth_failed", message: "The server refused the user name or password" } };
    expect(errorOf(body, 422)).toEqual({ code: "auth_failed", message: "The server refused the user name or password" });
  });

  it("names the field of a validation error", () => {
    const body = { detail: [{ loc: ["body", "imap_host"], msg: "String should have at least 1 character" }] };
    expect(errorOf(body, 422).message).toBe("IMAP server: String should have at least 1 character");
  });

  it("reads a plain message, a rate limit, and an empty body", () => {
    expect(errorOf({ detail: "Too many requests; wait a moment" }, 429).message).toBe("Too many requests; wait a moment");
    expect(errorOf({}, 429).code).toBe("rate_limited");
    expect(errorOf(null, 500).message).toMatch(/status 500/);
    expect(errorOf({ detail: [] }, 422).message).toMatch(/status 422/);
  });

  it("maps account errors to the form field they are about", () => {
    expect(fieldFor("auth_failed")).toBe("password");
    expect(fieldFor("host_refused")).toBe("imap");
    expect(fieldFor("account_exists")).toBe("address");
    expect(fieldFor("store_unavailable")).toBeNull();
  });
});

describe("drafts", () => {
  it("edits only a draft that was not sent or handed over", () => {
    expect(canEdit({ status: "draft" })).toBe(true);
    expect(canEdit({ status: "failed" })).toBe(true);
    expect(canEdit({ status: "sent" })).toBe(false);
    expect(canEdit({ status: "sending" })).toBe(false);
    expect(canEdit({ status: "uncertain" })).toBe(false);
    expect(draftStatusWords({ status: "uncertain" })).toBe("May have been sent");
  });
});

describe("reminder times", () => {
  it("offers tomorrow at 09:00 local, across a month end", () => {
    expect(tomorrowMorning(new Date(2026, 0, 31, 22, 15))).toBe("2026-02-01T09:00");
    expect(tomorrowMorning(new Date(2028, 1, 28, 8, 0))).toBe("2028-02-29T09:00");
  });

  it("turns a local time into the UTC ISO time the API takes", () => {
    const iso = remindAt("2026-12-09T09:00");
    expect(iso).toBe(new Date(2026, 11, 9, 9, 0).toISOString());
    expect(remindAt("")).toBeNull();
    expect(remindAt("tomorrow")).toBeNull();
    expect(remindAt("2026-13-40T99:99")).toBeNull();
  });
});

describe("accountState", () => {
  it("says what went wrong at the last check in words", () => {
    expect(accountState({ last_error: "auth_failed", last_poll: 1 })).toBe("Last check failed: the server refused the password");
    expect(accountState({ last_error: "something_new", last_poll: null })).toBe("Last check failed: an error");
    expect(accountState({ last_error: null, last_poll: null })).toBe("Not checked yet");
  });
});
