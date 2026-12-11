export const CHAT_INPUT_LIMIT = 50_000;

export type RunPhase = "accepted" | "context_preparation" | "queued" | "agent_execution" | "delivery";
export interface ChatRun {
  request_id: string;
  message_id?: string;
  session_id: string;
  status: string;
  phase?: RunPhase;
  elapsed_ms?: number;
  provider_attempt_count?: number;
}
export interface ChatRunState {
  state: "active" | "terminal" | "unknown" | "idle";
  request: ChatRun | null;
  history_saved: boolean | null;
}
export interface ChatRecoveryState {
  sessionId: string;
  requestId?: string;
  originRequestId?: string;
  state: ChatRunState["state"] | "checking";
  request?: ChatRun | null;
  checkedAt?: number;
  historySaved?: boolean | null;
  message?: string;
}

const object = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);
export const phaseLabel = (phase?: string): string => ({
  accepted: "Request accepted",
  context_preparation: "Preparing conversation context",
  queued: "Waiting for the agent",
  agent_execution: "Agent is working",
  delivery: "Saving and delivering the reply",
  receiving: "Receiving the reply",
}[phase ?? ""] ?? "Waiting for a response");

export function parseChatRun(value: unknown, sessionId: string): ChatRun | null {
  if (!object(value) || value.session_id !== sessionId ||
      typeof value.request_id !== "string" || !value.request_id || value.request_id.length > 100 ||
      typeof value.status !== "string") return null;
  const phase = ["accepted", "context_preparation", "queued", "agent_execution", "delivery"].includes(String(value.phase))
    ? value.phase as RunPhase : undefined;
  return {
    request_id: value.request_id, session_id: sessionId, status: value.status,
    message_id: typeof value.message_id === "string" ? value.message_id : undefined,
    phase,
    elapsed_ms: typeof value.elapsed_ms === "number" && Number.isFinite(value.elapsed_ms) && value.elapsed_ms >= 0
      ? value.elapsed_ms : undefined,
    provider_attempt_count: typeof value.provider_attempt_count === "number" && Number.isSafeInteger(value.provider_attempt_count) && value.provider_attempt_count >= 0
      ? value.provider_attempt_count : undefined,
  };
}

export function parseRunState(value: unknown, sessionId: string): ChatRunState {
  if (!object(value) || !["active", "terminal", "unknown", "idle"].includes(String(value.state)))
    throw new Error("The server did not return a valid run status.");
  const request = value.request === null ? null : parseChatRun(value.request, sessionId);
  if ((value.request != null && !request) || (value.state === "active" && !request))
    throw new Error("Run status did not match this conversation.");
  const history_saved = typeof value.history_saved === "boolean" ? value.history_saved : null;
  // A terminal receipt without confirmed history cannot establish safe recovery.
  const state = value.state === "terminal" && (!request || history_saved === null)
    ? "unknown" : value.state as ChatRunState["state"];
  if (state === "idle" && request) throw new Error("Idle run status contained an unexpected request.");
  return { state, request, history_saved };
}

/** Said of a run the server still has, whose stream this page no longer does. */
export const STILL_WORKING = "MIZAN is still working; the answer appears here when it is saved.";
/** A run cannot outlast MIZAN's default limit for one answer, so nothing is checked
 *  by itself for longer than this. */
export const RECOVERY_WINDOW_MS = 30 * 60_000;

/** How long to wait before checking an unconfirmed answer again: 2, 4, 8, 16, then 30 s
 *  each time; null once the window has passed (the person can still check by hand). */
export function recoveryRetryDelay(attempt: number, elapsedMs: number): number | null {
  if (elapsedMs >= RECOVERY_WINDOW_MS) return null;
  return Math.min(30_000, 2000 * 2 ** Math.min(Math.max(attempt, 0), 4));
}

export function recoveryBlocksSend(state: ChatRecoveryState | null, sessionId: string): boolean {
  return state?.sessionId === sessionId && ["checking", "active", "unknown"].includes(state.state);
}

/** A check of a chat opened from history (no local request behind it) speaks only when
 *  the person has something to know: a run still going, an unknown outcome, or a reply
 *  that was not saved. A finished run whose reply is saved needs no notice. */
export function recoveryWorthShowing(state: ChatRecoveryState | null, stoppedRequestId?: string): boolean {
  if (!state) return false;
  // After a Stop the person pressed, the stop note under the answer says what happened:
  // only a run the server still has, an unknown outcome or an unsaved reply needs more.
  if (stoppedRequestId && state.originRequestId === stoppedRequestId) {
    return state.state === "active" || state.state === "unknown"
      || (state.state === "terminal" && state.historySaved === false);
  }
  if (state.originRequestId) return true;
  if (state.state === "active" || state.state === "unknown") return true;
  return state.state === "terminal" && state.historySaved === false;
}

export function canDiscardRecoveredDraft(state: ChatRunState): boolean {
  return state.state === "terminal" && state.history_saved === true && state.request !== null;
}

export function chatFailureNeedsRecovery(event: Record<string, unknown>): boolean {
  const code = String(event.code);
  // Capacity rejection is definite non-execution, not an uncertain active run.
  if (["chat_capacity", "chat_capacity_reached"].includes(code)) return false;
  return event.history_saved === false || [
    "chat_transport_error", "chat_stream_active", "chat_request_conflict",
    "request_already_submitted", "history_save_failed", "delivery_stopped",
    "stream_failed", "provider_timeout", "chat_run_timeout",
  ].includes(code);
}

export const CHECK_FAILED = "Could not check on this answer. MIZAN checks again by itself; your message is never sent twice.";

/** All recovery operations are GETs. An uncertain POST is never repeated. */
export async function recoverChatRun(options: {
  sessionId: string;
  readState: () => Promise<Response>;
  readHistory: () => Promise<boolean>;
}): Promise<ChatRunState> {
  const response = await options.readState();
  if (!response.ok) throw new Error(CHECK_FAILED);
  const state = parseRunState(await response.json(), options.sessionId);
  const historyRead = await options.readHistory();
  if (!historyRead && state.state !== "active")
    return { ...state, state: "unknown" };
  return state;
}
