import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const authFetch = vi.fn();
vi.mock("../utils/authFetch", () => ({ authFetch: (...args: unknown[]) => authFetch(...args) }));

import { VoiceInput } from "./VoiceInput";

const STATUS = { available: true, max_seconds: 90, max_bytes: 2_000_000, seconds_left: null };

function reply(body: unknown) {
  return Promise.resolve({ ok: true, json: () => Promise.resolve(body), statusText: "OK" });
}

class FakeRecorder {
  static isTypeSupported = () => true;
  state = "inactive";
  mimeType = "audio/webm";
  stream: { getTracks: () => { stop: () => void }[] };
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  constructor(stream: FakeRecorder["stream"]) {
    this.stream = stream;
  }
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.onstop?.();
  }
}

beforeEach(() => {
  vi.stubGlobal("MediaRecorder", FakeRecorder);
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getUserMedia: () => Promise.resolve({ getTracks: () => [{ stop: () => {} }] }) },
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  authFetch.mockReset();
});

async function recordAndStop() {
  render(<VoiceInput sessionId="chat-1" onHeard={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: /Speak instead of typing/ }));
  expect(await screen.findByText(/Recording 0:00 \/ 1:30/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Stop and turn into text/ }));
}

describe("voice input", () => {
  it("says it heard nothing when the recording is empty, instead of returning silently", async () => {
    authFetch.mockImplementation(() => reply(STATUS));
    await recordAndStop();
    expect(await screen.findByText("Didn't hear anything. Try again.")).toBeTruthy();
    expect(authFetch).toHaveBeenCalledTimes(1); // nothing sent for an empty recording
  });

  it("says it heard nothing when the server hears no words", async () => {
    authFetch.mockImplementation((url: string) => (url.endsWith("/voice") ? reply(STATUS) : reply({ text: "  " })));
    const original = FakeRecorder.prototype.start;
    FakeRecorder.prototype.start = function start(this: FakeRecorder) {
      original.call(this);
      this.ondataavailable?.({ data: new Blob(["sound"]) });
    };
    try {
      await recordAndStop();
      await waitFor(() => expect(screen.getByText("Didn't hear anything. Try again.")).toBeTruthy());
    } finally {
      FakeRecorder.prototype.start = original;
    }
  });
});
