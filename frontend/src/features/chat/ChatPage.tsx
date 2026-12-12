/**
 * /chat and /chat/:sessionId. The URL names the open chat: opening a link
 * switches to it, a new chat is /chat until its first message, and Back and
 * Forward move between chats. /chat?new=1 starts a new chat and sends the
 * Tasks home's task (router state, never the URL) as its first message, once.
 */
import { useEffect, useRef } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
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
  const { switchSession, startNewSession, sendMessage } = useChatActions();
  const hasChat = messages.length > 0 || streaming;
  const [params, setParams] = useSearchParams();
  const newParam = params.get("new") === "1";
  const location = useLocation();
  const pendingTask = useRef<string | null>(
    typeof (location.state as { task?: unknown } | null)?.task === "string"
      ? (location.state as { task: string }).task.trim() || null
      : null,
  );
  // The chat that was open when ?new=1 started a new one: the task waits until it is gone.
  const replaced = useRef<string | null>(null);

  // The URL changed (a link, Back/Forward, the sidebar): open that chat.
  const lastParam = useRef<string | undefined | typeof UNSET>(UNSET);
  // The URL's chat while the switch to it has not landed: the effect below still sees the
  // chat open before, and must not move the address away from the one being opened.
  const opening = useRef<string | null>(null);
  useEffect(() => {
    if (param === lastParam.current) return;
    lastParam.current = param;
    if (param) {
      if (param !== sessionId) {
        const open = param;
        opening.current = open;
        void switchSession(open).then((found) => {
          if (opening.current === open) opening.current = null;
          // The server does not know it (gone, or another person's), and it is still the
          // chat open: a new chat takes its place, so a first message never goes to that
          // id. The effect below moves the address to /chat, and only while this page is
          // shown: a person who left it meanwhile stays where they went.
          if (!found) startNewSession();
        });
      }
    } else if (hasChat && !streaming) {
      startNewSession();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [param]);

  // The chat changed (first message sent, /new, deleted): the URL follows.
  useEffect(() => {
    if (opening.current === param) {
      if (sessionId !== param) return;
      opening.current = null;
    }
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

  // /chat?new=1: a new chat starts even while another run streams (that run goes on, and
  // the task is never sent into it), as New chat does.
  useEffect(() => {
    if (!newParam) return;
    replaced.current = sessionId;
    startNewSession();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [newParam]);

  // The send waits for the new chat's render, so it never goes into the one open before.
  // Sending moves the URL to /chat/<id>; with no task, "new" leaves the URL so a reload
  // does not start yet another chat.
  useEffect(() => {
    if (replaced.current === null || replaced.current === sessionId) return;
    replaced.current = null;
    const task = pendingTask.current;
    pendingTask.current = null;
    if (task) {
      void sendMessage(task);
      return;
    }
    setParams((current) => {
      const next = new URLSearchParams(current);
      next.delete("new");
      return next;
    }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId]);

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
