/** Authenticated chat uses fetch streams; a POST is never retried automatically. */
import { failureEnvelope } from "./chatFailure.ts";
import { isRestarting } from "./restarting.ts";
export type ChatStreamEvent = Record<string, unknown> & { type: string };
const MAX_FRAME_CHARS = 8 * 1024 * 1024;

/** Said of an answer whose stream broke after it had begun. Whether the run is still
 *  going is told beside it, from a check of the server (`STILL_WORKING`). */
export const CONNECTION_LOST = "Connection lost.";
/** The server sends a heartbeat every 15 s. Three missed in a row is a connection that
 *  died without closing: a phone that changed network, a proxy that dropped the stream. */
export const STREAM_IDLE_MS = 45_000;
/** A page that slept wakes with its timers already due; the bytes that waited with them
 *  get this long to arrive before the connection is called dead. */
export const STREAM_WAKE_GRACE_MS = 5_000;

export class ConnectionLost extends Error {
  constructor() {
    super(CONNECTION_LOST);
    this.name = "ConnectionLost";
  }
}

/** One read of the stream that gives up once it has been silent too long. */
function readOrLost(
  reader: ReadableStreamDefaultReader<Uint8Array>,
): Promise<ReadableStreamReadResult<Uint8Array>> {
  return new Promise((resolve, reject) => {
    let timer: ReturnType<typeof setTimeout>;
    const arm = (ms: number, woke: boolean) => {
      const due = Date.now() + ms;
      timer = setTimeout(() => {
        // Running long after it was due means the page slept (a locked phone).
        if (!woke && Date.now() - due > STREAM_WAKE_GRACE_MS) arm(STREAM_WAKE_GRACE_MS, true);
        else reject(new ConnectionLost());
      }, ms);
    };
    arm(STREAM_IDLE_MS, false);
    reader.read().then(
      (result) => { clearTimeout(timer); resolve(result); },
      // A browser reports a network failure in the body as a TypeError.
      (error: unknown) => { clearTimeout(timer); reject(error instanceof TypeError ? new ConnectionLost() : error); },
    );
  });
}

export class SseDecoder {
  private buffered = "";

  push(text: string): ChatStreamEvent[] {
    this.buffered += text;
    const events: ChatStreamEvent[] = [];
    for (;;) {
      const separator = /\r?\n\r?\n/.exec(this.buffered);
      if (!separator) break;
      const frame = this.buffered.slice(0, separator.index);
      this.buffered = this.buffered.slice(
        separator.index + separator[0].length,
      );
      if (frame.length > MAX_FRAME_CHARS)
        throw new Error("Chat event exceeded the size limit");
      let type = "message";
      const data: string[] = [];
      for (const line of frame.split(/\r?\n/)) {
        if (!line || line.startsWith(":")) continue;
        const colon = line.indexOf(":");
        const field = colon < 0 ? line : line.slice(0, colon);
        const value = colon < 0 ? "" : line.slice(colon + 1).replace(/^ /, "");
        if (field === "event") type = value;
        if (field === "data") data.push(value);
      }
      if (!data.length) continue;
      const parsed: unknown = JSON.parse(data.join("\n"));
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("Invalid chat event");
      }
      const event = parsed as Record<string, unknown>;
      if (event.type != null && event.type !== type)
        throw new Error("Chat event type mismatch");
      events.push({ ...event, type });
    }
    if (this.buffered.length > MAX_FRAME_CHARS)
      throw new Error("Chat event exceeded the size limit");
    return events;
  }
}

export async function consumeChatStream(
  response: Response,
  options: {
    sessionId: string;
    requestId: string;
    signal: AbortSignal;
    onEvent: (event: ChatStreamEvent) => void;
  },
): Promise<void> {
  const isStream = response.headers.get("content-type")?.includes("text/event-stream");
  if (!response.ok || !isStream) {
    let detail = "";
    let failure: Record<string, unknown> | undefined;
    try {
      const body = await response.json();
      failure = failureEnvelope(body);
      if (typeof body.detail === "string") detail = body.detail.slice(0, 300);
      else if (typeof body.detail?.message === "string")
        detail = `${body.detail.message.slice(0, 300)} Check chat history before retrying.`;
    } catch {
      /* HTTP status remains useful */
    }
    if (failure) {
      if ((failure.session_id != null && failure.session_id !== options.sessionId) ||
          (failure.request_id != null && failure.request_id !== options.requestId))
        throw new Error("Chat response belongs to another request");
      options.onEvent({
        ...failure, type: "error",
        http_status: response.status,
        session_id: options.sessionId, request_id: options.requestId,
      });
      return;
    }
    if (isRestarting(response)) {
      // The proxy answered for MIZAN, so the message may or may not have
      // reached it; the chat history shows which once MIZAN is back.
      options.onEvent({
        type: "error", code: "server_restarting",
        message: "MIZAN was restarting after an update when this was sent. Check this chat in a minute; " +
          "if no answer has appeared, send it again.",
        http_status: response.status, session_id: options.sessionId, request_id: options.requestId,
      });
      return;
    }
    if (response.status === 409) {
      options.onEvent({
        type: "error", code: detail === "A chat stream is already active; read session history"
          ? "chat_stream_active" : "chat_request_conflict",
        message: detail || "The request conflicts with an earlier run. Check its status before sending again.",
        http_status: 409, session_id: options.sessionId, request_id: options.requestId,
      });
      return;
    }
    if (response.ok) throw new Error("The server did not return a chat stream");
    throw new Error(detail || `Chat request failed (${response.status})`);
  }
  if (!response.body) {
    throw new Error("The server did not return a chat stream");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  const frames = new SseDecoder();
  let terminal = false;
  try {
    while (!terminal) {
      if (options.signal.aborted)
        throw new DOMException("Generation stopped", "AbortError");
      const { value, done } = await readOrLost(reader);
      const events = frames.push(decoder.decode(value, { stream: !done }));
      for (const event of events) {
        if (
          event.session_id !== options.sessionId ||
          event.request_id !== options.requestId
        ) {
          throw new Error("Chat stream belongs to another request");
        }
        options.onEvent(event);
        if (event.type === "chat_complete" || event.type === "error") {
          terminal = true;
          break;
        }
      }
      if (done) break;
    }
    if (!terminal) throw new ConnectionLost();
  } finally {
    // Any parse/protocol error also closes this owned stream and cancels its producer.
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
