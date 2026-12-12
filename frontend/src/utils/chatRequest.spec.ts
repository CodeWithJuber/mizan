import { describe, expect, it } from "vitest";
import { NOT_REACHED, runChatRequest } from "./chatRequest.ts";
import { CONNECTION_LOST } from "./chatSse.ts";

const sse = (text: string) => new Response(
  new ReadableStream<Uint8Array>({ start: (controller) => { controller.enqueue(new TextEncoder().encode(text)); controller.close(); } }),
  { status: 200, headers: { "Content-Type": "text/event-stream" } },
);

async function failure(request: () => Promise<Response>) {
  const events: Record<string, unknown>[] = [];
  let posts = 0;
  await runChatRequest({
    request: () => { posts++; return request(); },
    sessionId: "s", requestId: "r", signal: new AbortController().signal,
    isCurrent: () => true, onEvent: (event) => { events.push(event); },
  });
  return { event: events[events.length - 1], posts };
}

describe("what a person reads when the connection fails", () => {
  it("says MIZAN is still working when the stream had begun", async () => {
    const { event, posts } = await failure(async () => sse(
      `event: chat_stream\ndata: ${JSON.stringify({ type: "chat_stream", chunk: "Half", session_id: "s", request_id: "r" })}\n\n`,
    ));
    expect(event).toMatchObject({ type: "error", code: "chat_transport_error", message: CONNECTION_LOST });
    expect(CONNECTION_LOST).toBe("Connection lost.");
    expect(posts).toBe(1);
  });

  it("does not claim a run when the message may never have arrived", async () => {
    for (const browserWords of ["Failed to fetch", "Load failed", "NetworkError when attempting to fetch resource."]) {
      const { event, posts } = await failure(async () => { throw new TypeError(browserWords); });
      expect(event).toMatchObject({ type: "error", code: "chat_transport_error", message: NOT_REACHED });
      expect(String(event?.message)).not.toContain(browserWords);
      expect(posts).toBe(1);
    }
  });

  it("keeps the server's own words for an error it explained", async () => {
    const { event } = await failure(async () => new Response(JSON.stringify({ detail: "The chat is full" }), {
      status: 500, headers: { "Content-Type": "application/json" },
    }));
    expect(event).toMatchObject({ code: "chat_transport_error", message: "The chat is full" });
  });
});
