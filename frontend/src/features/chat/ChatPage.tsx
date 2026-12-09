/**
 * /chat and /chat/:sessionId. The URL names the open chat: opening a link
 * switches to it, a new chat is /chat until its first message, and Back and
 * Forward move between chats.
 */
import { useEffect, useRef } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";
import { useChatActions, useChatState } from "./ChatProvider";
import { ChatHeader } from "./ChatHeader";
import { ChatThread } from "./ChatThread";
import { Composer } from "./Composer";
import { PushOffer } from "./PushOffer";

const UNSET = Symbol("unset");

export default function ChatPage() {
  const { sessionId: param } = useParams();
  const navigate = useNavigate();
  const { sessionId, messages, streaming } = useChatState();
  const { switchSession, startNewSession } = useChatActions();
  const hasChat = messages.length > 0 || streaming;

  // The URL changed (a link, Back/Forward, the sidebar): open that chat.
  const lastParam = useRef<string | undefined | typeof UNSET>(UNSET);
  useEffect(() => {
    if (param === lastParam.current) return;
    lastParam.current = param;
    if (param) {
      if (param !== sessionId) void switchSession(param);
    } else if (hasChat && !streaming) {
      startNewSession();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [param]);

  // The chat changed (first message sent, /new, deleted): the URL follows.
  useEffect(() => {
    if (hasChat) {
      if (param !== sessionId) {
        lastParam.current = sessionId;
        navigate(`/chat/${encodeURIComponent(sessionId)}`, { replace: true });
      }
    } else if (param && param !== sessionId) {
      lastParam.current = undefined;
      navigate("/chat", { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, hasChat]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <ChatHeader />
      <ChatThread />
      <PushOffer />
      <ContinueRun />
      <Composer />
    </div>
  );
}

interface InterruptedRun {
  id: string;
  session: string;
  request: string;
  status: string | null;
  steps: unknown[];
}

/** /chat/<id>?continue=<run>: a run of this chat that a restart cut off. The person
 * chooses to continue it; the calls it finished are not run again (Siyaq). */
function ContinueRun() {
  const [params, setParams] = useSearchParams();
  const runId = params.get("continue") ?? "";
  const { sessionId, streaming } = useChatState();
  const { sendMessage } = useChatActions();
  const run = useQuery({
    queryKey: ["chat", "continue", runId],
    enabled: /^[0-9a-f]{32}$/.test(runId),
    queryFn: async () => {
      const response = await authFetch(`${config.API_URL}/runs/${runId}`);
      if (!response.ok) throw new Error(`Request failed (${response.status})`);
      return (await response.json()) as InterruptedRun;
    },
  });
  const close = () => setParams((current) => {
    current.delete("continue");
    return current;
  }, { replace: true });
  const data = run.data;
  if (!data || data.status !== "interrupted" || data.session !== sessionId) return null;
  const done = data.steps.filter((step) => (step as { kind?: string }).kind === "tool").length;
  return (
    <div role="region" aria-label="Interrupted run" className="mx-auto mb-2 w-full max-w-3xl rounded-lg border bg-muted px-3 py-2 text-sm">
      <p>
        A restart cut off the run on “<span className="font-medium">{data.request.slice(0, 120)}</span>” after {done} tool
        {done === 1 ? " call" : " calls"}. Continuing it does not repeat a call that finished.
      </p>
      <div className="mt-2 flex gap-2">
        <Button size="sm" disabled={streaming} onClick={() => {
          close();
          void sendMessage(data.request, { continueRun: data.id });
        }}>Continue the run</Button>
        <Button size="sm" variant="ghost" onClick={close}>Not now</Button>
      </div>
    </div>
  );
}
