import { describe, expect, it } from "vitest";
import { connectionWords } from "./socket";

describe("the connection in words (#121)", () => {
  it("says Connecting, not Reconnecting, on the first try", () => {
    expect(connectionWords("connecting").label).toBe("Connecting…");
  });

  it("says Connected, with nothing to explain, when it is", () => {
    expect(connectionWords("connected")).toEqual({
      label: "Connected",
      tone: "success",
    });
  });

  it("says what still works and what waits while it reconnects", () => {
    const words = connectionWords("reconnecting");
    expect(words.label).toBe("Reconnecting…");
    expect(words.detail).toMatch(/Chats still work/);
    expect(words.detail).toMatch(/voice notes/);
  });

  it("calls a connection that keeps failing offline, and says MIZAN keeps trying", () => {
    const words = connectionWords("disconnected");
    expect(words.label).toBe("Live updates off");
    expect(words.detail).toMatch(/keeps trying/);
  });

  it("says Signed out when the server refused the sign-in", () => {
    expect(connectionWords("auth_required")).toMatchObject({
      label: "Signed out",
      tone: "destructive",
    });
  });
});
