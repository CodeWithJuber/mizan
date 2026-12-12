import { CONNECTION_LOST, ConnectionLost, consumeChatStream, type ChatStreamEvent } from "./chatSse.ts";

/** Said when the request itself failed, so nothing shows that MIZAN received it. */
export const NOT_REACHED = "Could not reach MIZAN. Your message may not have arrived.";

/** One owned POST attempt. Transport failures are persistent chat events, never retries. */
export async function runChatRequest(options: {
  request: () => Promise<Response>;
  sessionId: string;
  requestId: string;
  signal: AbortSignal;
  isCurrent: () => boolean;
  /** Consume one-shot state synchronously, before the request can become stale. */
  onStart?: () => void;
  onEvent: (event: ChatStreamEvent) => void;
}): Promise<void> {
  const ownsRequest = () => !options.signal.aborted && options.isCurrent();
  if (!ownsRequest()) return;
  let reached = false;
  try {
    options.onStart?.();
    const response = await options.request();
    reached = true;
    if (!ownsRequest()) {
      await response.body?.cancel().catch(() => {});
      return;
    }
    await consumeChatStream(response, {
      sessionId: options.sessionId,
      requestId: options.requestId,
      signal: options.signal,
      onEvent: (event) => {
        if (ownsRequest()) options.onEvent(event);
      },
    });
  } catch (error) {
    // User Stop/session changes already settle their own UI; a late request
    // must never append an error to another session or stop its new request.
    if (!ownsRequest()) return;
    // The browser's own words for a network failure ("Failed to fetch", "Load failed")
    // tell a person nothing; whether a run is going is checked and shown beside this.
    const detail = error instanceof ConnectionLost ? CONNECTION_LOST
      : !reached && error instanceof TypeError ? NOT_REACHED
        : error instanceof Error && error.message.trim() ? error.message.trim().slice(0, 600)
          : CONNECTION_LOST;
    options.onEvent({
      type: "error",
      code: "chat_transport_error",
      message: detail,
      completion_status: "incomplete",
      answer_delivered: false,
      task_verified: false,
      session_id: options.sessionId,
      request_id: options.requestId,
    });
  }
}
