import { describe, expect, it } from "vitest";
import {
  callCost, codeReady, digits, duration, errorOf, heard, linkStep, money, priceLine, readiness, statusTone,
  statusWords, textKind, usageLine, type Call, type PhoneStatus,
} from "./logic";

const STATUS: PhoneStatus = {
  enabled: true, texts: true, calls: true, number: "+15550100", number_display: "+1 555 0100",
  sms_usd: 0.0083, call_minute_usd: 0.014, call_max_minutes: 5, daily_limit: 10,
  linked: null, code_waiting: false, used_today: 2, name: "Alice Khan", name_suggested: "alice",
};

describe("money", () => {
  it("keeps the fractions of a cent a text costs, and at least two decimals", () => {
    expect(money(0.0083)).toBe("$0.0083");
    expect(money(0.04)).toBe("$0.04");
    expect(money(1.5)).toBe("$1.50");
    expect(money(0)).toBe("$0.00");
  });
  it("never shows a negative or missing amount", () => {
    expect(money(null)).toBe("$0.00");
    expect(money(undefined)).toBe("$0.00");
    expect(money(-2)).toBe("$0.00");
    expect(money(Number.NaN)).toBe("$0.00");
  });
});

describe("statuses", () => {
  it("names every Twilio status in words, never by colour alone", () => {
    expect(statusWords("delivered")).toBe("Delivered");
    expect(statusWords("no-answer")).toBe("No answer");
    expect(statusWords("in-progress")).toBe("On the call");
    expect(statusWords("unknown")).toBe("Not known yet");
    expect(statusWords("something-new")).toBe("something-new");
    for (const status of ["delivered", "completed", "failed", "busy", "queued", "unknown", "odd"]) {
      expect(statusTone(status)).toMatch(/text-(foreground|muted-foreground)/);
    }
  });
  it("puts normal text on a tint, never red text on red", () => {
    expect(statusTone("failed")).toBe("bg-destructive/10 text-foreground");
    expect(statusTone("delivered")).toBe("bg-success/10 text-foreground");
  });
  it("says what kind of text a row is", () => {
    expect(textKind("code")).toBe("Link code");
    expect(textKind("out")).toBe("Text");
    expect(textKind("reply")).toBe("Reply to your phone");
  });
});

describe("duration", () => {
  it("reads seconds as minutes and seconds", () => {
    expect(duration(61)).toBe("1 min 1 s");
    expect(duration(120)).toBe("2 min");
    expect(duration(9)).toBe("9 s");
    expect(duration(0)).toBe("0 s");
  });
  it("says nothing for a call that has no length yet", () => {
    expect(duration(null)).toBe("");
    expect(duration(-1)).toBe("");
  });
});

describe("the link code", () => {
  it("is ready only at exactly six digits", () => {
    expect(codeReady("12345")).toBe(false);
    expect(codeReady("1234567")).toBe(false);
    expect(codeReady("12a456")).toBe(false);
    expect(codeReady(String(100000 + 42))).toBe(true);
  });
  it("keeps only the digits a person types or pastes, six at most", () => {
    expect(digits(" 12-34 56 78")).toBe("123456");
    expect(digits("")).toBe("");
  });
  it("asks for the number, then the code, then shows the linked phone", () => {
    expect(linkStep(STATUS, false)).toBe("number");
    expect(linkStep(STATUS, true)).toBe("code");
    expect(linkStep({ ...STATUS, code_waiting: true }, false)).toBe("code");
    const linked = { ...STATUS, linked: { number: "+447700900123", display: "+44 7700 900123", linked: "2026-12-01T09:00:00+00:00" } };
    expect(linkStep(linked, true)).toBe("linked");
  });
});

describe("readiness", () => {
  it("says what is missing when texts or calls are off", () => {
    expect(readiness(STATUS)).toBeNull();
    expect(readiness({ ...STATUS, enabled: false, texts: false, calls: false })).toMatch(/not set up on this server/);
    expect(readiness({ ...STATUS, calls: false })).toMatch(/Calls are off/);
    expect(readiness({ ...STATUS, texts: false, calls: false })).toMatch(/not set up on this server/);
  });
  it("gives the prices and today's count", () => {
    expect(priceLine(STATUS)).toBe("A text costs $0.0083 a part. A call costs $0.014 a minute, at most 5 minutes ($0.07).");
    expect(priceLine({ ...STATUS, calls: false })).toBe("A text costs $0.0083 a part.");
    expect(usageLine(STATUS)).toBe("Today: 2 of 10 texts and calls.");
    expect(usageLine({ ...STATUS, daily_limit: 0 })).toBe("This server allows no texts or calls a day.");
  });
});

describe("a call's cost", () => {
  const call = { status: "completed", cost_usd: 0.028, reserved_usd: 0.07, duration_s: 75 } as Call;
  it("is what it cost once it ended", () => {
    expect(callCost(call)).toBe("$0.028 for 1 min 15 s");
    expect(callCost({ ...call, status: "no-answer", cost_usd: 0, duration_s: 0 })).toBe("$0.00");
  });
  it("is the most held while it runs or when Twilio never said", () => {
    expect(callCost({ ...call, status: "ringing", cost_usd: 0 })).toBe("Up to $0.07 held while the call runs");
    expect(callCost({ ...call, status: "unknown", cost_usd: 0 })).toBe("Up to $0.07 held: Twilio has not said how it ended");
  });
  it("says how sure the transcription was", () => {
    expect(heard(0.823)).toBe("heard with 82% confidence");
    expect(heard(null)).toBe("");
  });
});

describe("errorOf", () => {
  it("reads the server's typed refusal", () => {
    expect(errorOf({ detail: { code: "quiet_hours", message: "It is 23:30 where this phone is" } }, 409)).toEqual({
      code: "quiet_hours", message: "It is 23:30 where this phone is",
    });
  });
  it("names the phone field a validation error is about", () => {
    const body = { detail: [{ loc: ["body", "code"], msg: "String should match pattern" }] };
    expect(errorOf(body, 422)).toEqual({ code: "invalid_request", message: "Code: String should match pattern" });
    const number = { detail: [{ loc: ["body", "number"], msg: "too short" }] };
    expect(errorOf(number, 422).message).toBe("Phone number: too short");
  });
  it("says the status when the body says nothing", () => {
    expect(errorOf(null, 503).message).toMatch(/status 503/);
  });
});
