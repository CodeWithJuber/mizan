import { describe, expect, it } from "vitest";
import { errorText, grouped, minutesLeft, platformLabel, seenWords, serverAddress } from "./logic";

const NOW = Date.parse("2026-12-11T10:00:00Z");

describe("devices page logic", () => {
  it("names each platform, and an unknown one as Other", () => {
    expect(platformLabel("firefox-android")).toBe("Firefox for Android");
    expect(platformLabel("macos")).toBe("macOS");
    expect(platformLabel("")).toBe("Other");
    expect(platformLabel("toaster")).toBe("Other");
  });

  it("gives the API's own origin as the server address", () => {
    expect(serverAddress("/api", "https://mizan.example.org/settings/devices")).toBe("https://mizan.example.org");
    expect(serverAddress("http://localhost:8000/api", "http://localhost:5173/x")).toBe("http://localhost:8000");
    expect(serverAddress("http://[bad", "not a url")).toBe("");
  });

  it("says when a device was last connected", () => {
    expect(seenWords({ online: true, last_seen: null }, NOW)).toBe("Connected now");
    expect(seenWords({ online: false, last_seen: null }, NOW)).toBe("Never connected yet");
    expect(seenWords({ online: false, last_seen: "2026-12-11T09:55:00Z" }, NOW)).toBe("Last connected 5 minutes ago");
    expect(seenWords({ online: false, last_seen: "2026-12-11T09:59:30Z" }, NOW)).toBe("Last connected a minute ago");
    expect(seenWords({ online: false, last_seen: "2026-12-09T10:00:00Z" }, NOW)).toBe("Last connected 2 days ago");
    // A time in the future (a clock ahead) is not shown as negative.
    expect(seenWords({ online: false, last_seen: "2026-12-11T10:05:00Z" }, NOW)).toBe("Last connected a minute ago");
    expect(seenWords({ online: false, last_seen: "yesterday" }, NOW)).toBe("Not connected");
  });

  it("counts a code's minutes up, and never below zero", () => {
    expect(minutesLeft("2026-12-11T10:10:00Z", NOW)).toBe(10);
    expect(minutesLeft("2026-12-11T10:00:01Z", NOW)).toBe(1);
    expect(minutesLeft("2026-12-11T09:59:00Z", NOW)).toBe(0);
    expect(minutesLeft("soon", NOW)).toBe(0);
  });

  it("reads the error envelope's sentence", () => {
    expect(errorText({ detail: { code: "too_many_devices", message: "At most 20 devices" } }, 409)).toBe("At most 20 devices");
    expect(errorText({ detail: "Authentication required" }, 401)).toBe("Authentication required");
    expect(errorText({ detail: [{ loc: ["body"] }], error: { message: "The request is not valid" } }, 422)).toBe("The request is not valid");
    expect(errorText(null, 502)).toBe("Request failed (502)");
  });

  it("groups a code in fours", () => {
    expect(grouped("0123456789ABCDEFGHJKMNPQRS")).toBe("0123 4567 89AB CDEF GHJK MNPQ RS");
    expect(grouped("")).toBe("");
  });
});
