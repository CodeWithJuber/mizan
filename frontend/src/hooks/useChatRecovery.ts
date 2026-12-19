import { useCallback, useEffect, useRef, useState } from "react";
import { authFetch } from "../utils/authFetch";
import { config } from "../config";
import { CHECK_FAILED, canDiscardRecoveredDraft, parseRunState, recoverChatRun, recoveryBlocksSend, recoveryRetryDelay, type ChatRecoveryState } from "../utils/chatRecovery.ts";

/** After Stop, the server may take a moment to cancel (a provider call or tool in flight).
 *  It is read quietly this often, this many times, before anything is shown. */
export const STOP_SETTLE_INTERVAL_MS = 1000;
export const STOP_SETTLE_CHECKS = 15;

export function useChatRecovery(options: {
  sessionId: string;
  authRevision: number;
  readHistory: (sessionId: string) => Promise<boolean>;
  onResolved: (sessionId: string, requestId?: string) => void;
}) {
  const [state, setState] = useState<ChatRecoveryState | null>(null);
  const stateRef = useRef(state);
  const optionsRef = useRef(options);
  optionsRef.current = options;
  const sequence = useRef(0);
  const controller = useRef<AbortController | null>(null);
  // Checks of this run that confirmed nothing, in a row, and when its checking began.
  const unconfirmed = useRef(0);
  const since = useRef(0);
  const previousScope = useRef({ sessionId: options.sessionId, authRevision: options.authRevision });
  const update = useCallback((next: ChatRecoveryState | null) => { stateRef.current = next; setState(next); }, []);
  const reset = useCallback(() => {
    sequence.current++;
    controller.current?.abort();
    update(null);
  }, [update]);
  useEffect(() => {
    const changedOwner = previousScope.current.authRevision !== options.authRevision;
    previousScope.current = { sessionId: options.sessionId, authRevision: options.authRevision };
    // Cache hydration may already have begun a check for the newly selected
    // session before this effect runs. Do not abort that new scoped check.
    if (changedOwner || stateRef.current?.sessionId !== options.sessionId) reset();
  }, [options.sessionId, options.authRevision, reset]);
  useEffect(() => () => { sequence.current++; controller.current?.abort(); }, []);

  const refresh = useCallback(async (requestId?: string, originRequestId?: string, targetSessionId?: string) => {
    const sessionId = targetSessionId ?? optionsRef.current.sessionId;
    const token = localStorage.getItem("mizan_token");
    if (!token) return;
    const target = requestId ?? (stateRef.current?.sessionId === sessionId ? stateRef.current.requestId : undefined);
    const origin = originRequestId ?? (stateRef.current?.sessionId === sessionId ? stateRef.current.originRequestId : undefined) ?? target;
    const id = ++sequence.current;
    controller.current?.abort();
    const abort = new AbortController();
    controller.current = abort;
    update({ ...stateRef.current, sessionId, requestId: target, originRequestId: origin, state: "checking", message: undefined });
    const current = () => !abort.signal.aborted && sequence.current === id &&
      sessionId === optionsRef.current.sessionId && token === localStorage.getItem("mizan_token");
    const deadline = setTimeout(() => {
      if (!current()) return;
      update({ sessionId, requestId: target, originRequestId: origin, state: "unknown",
        message: "The check took too long. MIZAN checks again by itself; your message is never sent twice." });
      sequence.current++;
      abort.abort();
    }, 15_000);
    try {
      const result = await recoverChatRun({
        sessionId,
        readState: () => authFetch(`${config.API_URL}/chat/${encodeURIComponent(sessionId)}/run-state${target ? `?request_id=${encodeURIComponent(target)}` : ""}`, { signal: abort.signal }),
        readHistory: () => current() ? optionsRef.current.readHistory(sessionId) : Promise.resolve(false),
      });
      if (!current()) return;
      if (result.state !== "unknown") unconfirmed.current = 0;
      update({ sessionId, requestId: result.request?.request_id ?? target, originRequestId: origin, request: result.request,
        state: result.state, historySaved: result.history_saved, checkedAt: Date.now() });
      // A local run can end without saving its reply. Keep the browser draft
      // until primary history is confirmed; unlocking Send is independent.
      if (canDiscardRecoveredDraft(result))
        optionsRef.current.onResolved(sessionId, result.request!.request_id);
    } catch (error) {
      if (current()) update({ sessionId, requestId: target, originRequestId: origin, state: "unknown",
        message: error instanceof Error && !(error instanceof TypeError) ? error.message : CHECK_FAILED });
    } finally { clearTimeout(deadline); }
  }, [update]);

  // A confirmed active run is read every 5 s. An unconfirmed outcome (the check failed,
  // or the server could not say) is read again after 2, 4, 8, 16, then every 30 s, for
  // as long as a run could still be going. Every one is a GET: none unlocks Send or
  // sends the message again.
  useEffect(() => {
    if (state?.state === "active") {
      const timer = setTimeout(() => void refresh(), 5000);
      return () => clearTimeout(timer);
    }
    if (state?.state !== "unknown") return;
    const delay = recoveryRetryDelay(unconfirmed.current, Date.now() - since.current);
    if (delay === null) return;
    const timer = setTimeout(() => { unconfirmed.current++; void refresh(); }, delay);
    return () => clearTimeout(timer);
  }, [state, refresh]);

  // A phone that locks or loses its network stops these timers. When the person is
  // back (the page is shown, the network returns, the page is restored), check at once.
  useEffect(() => {
    const comeBack = () => {
      if (document.visibilityState === "hidden") return;
      const current = stateRef.current;
      if (!current || current.sessionId !== optionsRef.current.sessionId) return;
      if (current.state !== "unknown" && current.state !== "active") return;
      unconfirmed.current = 0;
      void refresh();
    };
    document.addEventListener("visibilitychange", comeBack);
    window.addEventListener("online", comeBack);
    window.addEventListener("pageshow", comeBack);
    return () => {
      document.removeEventListener("visibilitychange", comeBack);
      window.removeEventListener("online", comeBack);
      window.removeEventListener("pageshow", comeBack);
    };
  }, [refresh]);

  const begin = useCallback((requestId?: string, originRequestId?: string, sessionId?: string) => {
    unconfirmed.current = 0;
    since.current = Date.now();
    void refresh(requestId, originRequestId, sessionId);
  }, [refresh]);
  /** A run the person stopped: read quietly until the server has finished it, without
   *  pausing Send (the server holds a new message until the stop lands). Only a run
   *  still going after that is checked out loud. Sending again, or any other check,
   *  cancels this. */
  const settleStop = useCallback(async (requestId: string, sessionId: string) => {
    const id = ++sequence.current;
    controller.current?.abort();
    const current = () => sequence.current === id && sessionId === optionsRef.current.sessionId;
    const read = () => authFetch(`${config.API_URL}/chat/${encodeURIComponent(sessionId)}/run-state?request_id=${encodeURIComponent(requestId)}`);
    for (let attempt = 0; attempt < STOP_SETTLE_CHECKS; attempt++) {
      await new Promise((resolve) => setTimeout(resolve, attempt ? STOP_SETTLE_INTERVAL_MS : 0));
      if (!current()) return;
      try {
        const response = await read();
        if (!current()) return;
        if (!response.ok) continue;
        const result = parseRunState(await response.json(), sessionId);
        if (!current()) return;
        if (result.state === "active") continue;
        if (canDiscardRecoveredDraft(result)) optionsRef.current.onResolved(sessionId, requestId);
        return;
      } catch {
        // A failed read is read again; after the last one the full check says what is known.
      }
    }
    if (current()) begin(requestId, requestId, sessionId);
  }, [begin]);
  const isBlocked = useCallback(() => recoveryBlocksSend(stateRef.current, optionsRef.current.sessionId), []);
  const blocked = recoveryBlocksSend(state, options.sessionId);
  return { state: state?.sessionId === options.sessionId ? state : null, blocked, isBlocked, begin, settleStop, refresh, reset };
}
