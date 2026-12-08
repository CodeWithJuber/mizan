import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CONNECTION_LOST, ConnectionLost, STREAM_IDLE_MS, STREAM_WAKE_GRACE_MS, consumeChatStream } from "./chatSse.ts";

const frame = (type: string, data: Record<string, unknown> = {}) =>
  `event: ${type}\ndata: ${JSON.stringify({ ...data, type, session_id: "s", request_id: "r" })}\n\n`;
const HEARTBEAT = ": heartbeat\n\n";

/** One open chat stream whose bytes the test sends by hand. */
function open() {
  let push!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (controller) => { push = controller; } });
  const response = new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  const events: string[] = [];
  const result: { settled: boolean; error?: unknown } = { settled: false };
  void consumeChatStream(response, {
    sessionId: "s", requestId: "r", signal: new AbortController().signal,
    onEvent: (event) => { events.push(event.type); },
  }).then(() => { result.settled = true; }, (error: unknown) => { result.settled = true; result.error = error; });
  return {
    events, result,
    send: (text: string) => push.enqueue(new TextEncoder().encode(text)),
    close: () => push.close(),
    fail: (error: unknown) => push.error(error),
  };
}

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });

describe("a chat stream that goes quiet", () => {
  it("is a lost connection once three heartbeats are missed", async () => {
    const stream = open();
    stream.send(frame("chat_stream", { chunk: "Half an ans" }));
    await vi.advanceTimersByTimeAsync(STREAM_IDLE_MS - 1);
    expect(stream.result.settled).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    expect(stream.result.error).toBeInstanceOf(ConnectionLost);
    expect((stream.result.error as Error).message).toBe(CONNECTION_LOST);
    expect(stream.events).toEqual(["chat_stream"]);
  });

  it("stays open through a long quiet run while heartbeats arrive", async () => {
    const stream = open();
    for (let beat = 0; beat < 12; beat++) {
      await vi.advanceTimersByTimeAsync(15_000);
      stream.send(HEARTBEAT);
    }
    expect(stream.result.settled).toBe(false);
    stream.send(frame("chat_complete", { response: "Done." }));
    await vi.advanceTimersByTimeAsync(0);
    expect(stream.result).toEqual({ settled: true });
    expect(stream.events).toEqual(["chat_complete"]);
  });

  it("gives a page that slept a moment for the bytes that waited with its timers", async () => {
    const stream = open();
    stream.send(frame("chat_stream", { chunk: "Half" }));
    await vi.advanceTimersByTimeAsync(1000);
    // The phone locks: the clock moves on, no timer runs until the page wakes.
    vi.setSystemTime(Date.now() + 10 * 60_000);
    await vi.advanceTimersByTimeAsync(STREAM_IDLE_MS);
    expect(stream.result.settled).toBe(false);
    stream.send(frame("chat_stream", { chunk: " an answer" }));
    await vi.advanceTimersByTimeAsync(STREAM_WAKE_GRACE_MS);
    expect(stream.result.settled).toBe(false);
    expect(stream.events).toEqual(["chat_stream", "chat_stream"]);
  });

  it("is lost when a page that slept wakes to a dead connection", async () => {
    const stream = open();
    stream.send(frame("chat_stream", { chunk: "Half" }));
    await vi.advanceTimersByTimeAsync(1000);
    vi.setSystemTime(Date.now() + 10 * 60_000);
    await vi.advanceTimersByTimeAsync(STREAM_IDLE_MS + STREAM_WAKE_GRACE_MS);
    expect(stream.result.error).toBeInstanceOf(ConnectionLost);
  });
});

describe("a chat stream that breaks", () => {
  it("is a lost connection when it ends without its last event", async () => {
    const stream = open();
    stream.send(frame("chat_stream", { chunk: "Half" }));
    stream.close();
    await vi.advanceTimersByTimeAsync(0);
    expect(stream.result.error).toBeInstanceOf(ConnectionLost);
    expect((stream.result.error as Error).message).toBe(CONNECTION_LOST);
  });

  it("is a lost connection when the network fails in the middle", async () => {
    const stream = open();
    stream.send(frame("chat_stream", { chunk: "Half" }));
    stream.fail(new TypeError("network error"));
    await vi.advanceTimersByTimeAsync(0);
    expect(stream.result.error).toBeInstanceOf(ConnectionLost);
  });

  it("keeps a protocol error as what it is", async () => {
    const stream = open();
    stream.send(`event: chat_stream\ndata: ${JSON.stringify({ type: "chat_stream", session_id: "s", request_id: "another" })}\n\n`);
    await vi.advanceTimersByTimeAsync(0);
    expect(stream.result.error).not.toBeInstanceOf(ConnectionLost);
    expect((stream.result.error as Error).message).toBe("Chat stream belongs to another request");
  });

  it("leaves no timer behind once it has ended", async () => {
    const stream = open();
    stream.send(frame("chat_complete", { response: "Done." }));
    await vi.advanceTimersByTimeAsync(0);
    expect(stream.result).toEqual({ settled: true });
    expect(vi.getTimerCount()).toBe(0);
  });
});
