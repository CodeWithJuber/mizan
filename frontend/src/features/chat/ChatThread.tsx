/**
 * The conversation: earlier messages, the live reply, and the notices that
 * belong to the chat (history failed to load, the answer hit its length
 * limit, a run is being recovered).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowDown, LoaderCircle, RotateCcw, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ChatMessageBubble } from "../../components/ChatMessage";
import { StreamingMarkdown } from "../../components/StreamingMarkdown";
import { ChatRunStatus } from "../../components/ChatRunStatus";
import { recoveryWorthShowing } from "../../utils/chatRecovery.ts";
import { routeForLegacyTab } from "../../app/legacyTabs";
import { useIsAdmin } from "../../app/auth";
import { AnswererMark, AnswererName, useAnswerer } from "../agents/AnsweredBy";
import { useChatActions, useChatState } from "./ChatProvider";
import { RunTimeline } from "./RunTimeline";
import { useLiveText } from "./liveStore";
import { EmptyState } from "./EmptyState";
import { RegressionDialog } from "./RegressionDialog";
import { LazyShareDialog } from "../share/LazyShareDialog";
import { addToast } from "../../components/Toast";
import { writingApi } from "../writing/api";

/** The reply that is arriving right now. Only this re-renders on each chunk. */
function LiveReply({ onNear }: { onNear: () => void }) {
  const text = useLiveText((state) => state.text);
  // The chat's agent writes it (the server answers with the same one, D-0087).
  const answerer = useAnswerer();
  const { activity, thinkingTraces, activeThinkingId, runProgress, awaitingText, sessionId } = useChatState();
  const { decideApproval, answerElicitation, stopGeneration } = useChatActions();
  const startedAt = useRef(Date.now());
  useEffect(onNear, [text, activity, onNear]);
  return (
    <div className="chat-message-row">
      <div className="chat-message-container">
        <div className="flex gap-3">
          <AnswererMark answerer={answerer} className="mt-0.5" />
          <div className="min-w-0 flex-1">
            <div className="mb-1 flex h-7 items-center">
              <AnswererName answerer={answerer} />
            </div>
            <RunTimeline
              activity={activity}
              trace={activeThinkingId ? thinkingTraces[activeThinkingId] : undefined}
              progress={runProgress ?? { startedAt: startedAt.current }}
              awaitingText={awaitingText || !text}
              onDecision={decideApproval}
              onElicitation={answerElicitation}
              onStop={stopGeneration}
              chatId={sessionId}
            />
            {text && <StreamingMarkdown content={text} />}
          </div>
        </div>
      </div>
    </div>
  );
}

export function ChatThread() {
  const state = useChatState();
  const actions = useChatActions();
  const navigate = useNavigate();
  const scrollRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const [showScrollDown, setShowScrollDown] = useState(false);
  const admin = useIsAdmin();
  // The answer an admin is turning into a regression task, by its message id.
  const [regression, setRegression] = useState<string | null>(null);
  // The answer being shared by link, by its message id.
  const [sharing, setSharing] = useState<string | null>(null);

  const scrollToEnd = useCallback((smooth = false) => {
    const element = scrollRef.current;
    if (!element) return;
    element.scrollTo({ top: element.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  }, []);
  // Follow new text only while the reader is at the bottom: never yank them
  // away from history they scrolled up to read.
  const followIfNear = useCallback(() => {
    if (nearBottom.current) scrollToEnd();
  }, [scrollToEnd]);
  useEffect(followIfNear, [state.messages, state.streaming, followIfNear]);
  // A different chat opens at its end.
  useEffect(() => {
    nearBottom.current = true;
    requestAnimationFrame(() => scrollToEnd());
  }, [state.sessionId, scrollToEnd]);

  const onScroll = useCallback(() => {
    const element = scrollRef.current;
    if (!element) return;
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight;
    nearBottom.current = distance < 150;
    setShowScrollDown(distance > 300);
  }, []);

  const onNavigateTab = useCallback((tab: string) => navigate(routeForLegacyTab(tab)), [navigate]);
  const onEdit = useCallback((text: string) => {
    actions.setInput(text);
    actions.focusComposer();
    // An edit is a new turn, not a branch: say so before it is sent (#129).
    addToast({
      type: "info",
      title: "Your message is in the box",
      description: "Sending it asks again at the end of this chat. The earlier answer stays as it is.",
    });
  }, [actions]);
  const onRewind = useCallback((checkpoint: { workspace_id: string; id: string }) => {
    void import("../code/rewind").then(({ rewindTo }) => rewindTo(checkpoint));
  }, []);
  const onCompare = useCallback((text: string) => {
    actions.setDebugPrompt(text);
    navigate("/settings/developer/debug");
  }, [actions, navigate]);

  const onRegression = useCallback((messageId: string) => setRegression(messageId), []);
  const onShare = useCallback((messageId: string) => setSharing(messageId), []);
  const sessionId = state.sessionId;
  const onSaveDocument = useCallback((messageId: string) => {
    if (!sessionId) return;
    writingApi.fromChat(sessionId, messageId).then(
      (doc) =>
        addToast({
          type: "success",
          title: "Saved as a document",
          description: doc.title,
          action: { label: "Open", onClick: () => navigate(`/library/writing/${encodeURIComponent(doc.id)}`) },
        }),
      (error: unknown) =>
        addToast({ type: "error", title: "Not saved as a document", description: error instanceof Error ? error.message : "Network error" }),
    );
  }, [sessionId, navigate]);

  const { messages, streaming } = state;
  const regressionAt = regression ? messages.findIndex((message) => message.messageId === regression) : -1;
  const regressionRequest =
    messages.slice(0, Math.max(0, regressionAt)).reverse().find((message) => message.role === "user")?.content ?? "";
  const lastAssistant = messages.reduce((last, message, index) => (message.role === "assistant" ? index : last), -1);
  const retryText = (() => {
    for (let index = lastAssistant - 1; index >= 0; index--) {
      if (messages[index].role === "user") return messages[index].content;
    }
    return "";
  })();
  const empty = messages.length === 0 && !streaming;
  // The request the person stopped last: its ended run needs no recovery notice.
  const stoppedRequestId = [...messages].reverse().find((message) => message.role === "assistant")?.stopped
    ? messages[lastAssistant]?.requestId : undefined;
  // For a stopped or interrupted answer: the project before its request, for Rewind.
  const rewindPointOf = (index: number) => {
    const message = messages[index];
    if (message.role !== "assistant" || !(message.stopped || message.interrupted)) return undefined;
    for (let at = index - 1; at >= 0; at--) {
      if (messages[at].role === "user") return messages[at].checkpoint;
    }
    return undefined;
  };

  return (
    <div className="relative min-h-0 flex-1">
      <div ref={scrollRef} onScroll={onScroll} className="absolute inset-0 overflow-y-auto [scrollbar-gutter:stable]">
        {state.historyLoadError && (
          <div className="chat-message-row">
            <div className="chat-message-container flex items-center gap-3 rounded-xl border border-destructive/30 bg-destructive/8 p-3">
              <TriangleAlert className="size-5 shrink-0 text-destructive" />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">Could not load this chat</p>
                <p className="text-xs text-muted-foreground">Check the connection, then try again.</p>
              </div>
              <Button size="sm" variant="outline" onClick={actions.reloadHistory}>
                <RotateCcw /> Retry
              </Button>
            </div>
          </div>
        )}

        {empty ? (
          state.historyLoading ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 text-sm text-muted-foreground">
              <LoaderCircle className="size-6 animate-spin text-brand" />
              Loading chat…
            </div>
          ) : (
            <EmptyState />
          )
        ) : (
          <div className="pb-6 pt-4">
            {state.hasOlderHistory && (
              <div className="flex justify-center pb-3">
                <Button variant="outline" size="sm" onClick={() => void actions.loadOlderHistory()} disabled={state.olderHistoryLoading}>
                  {state.olderHistoryLoading ? "Loading…" : "Load earlier messages"}
                </Button>
              </div>
            )}
            {messages.map((message, index) => (
              <ChatMessageBubble
                key={message.id}
                msg={message}
                debug={state.debugAllowed && state.debugOn}
                onNavigateTab={onNavigateTab}
                trace={message.thinkingMessageId ? state.thinkingTraces[message.thinkingMessageId] : undefined}
                onEdit={message.role === "user" && !streaming ? onEdit : undefined}
                onCompare={message.role === "user" && state.debugAllowed && state.debugOn ? onCompare : undefined}
                onRewind={!streaming && (message.role === "user" ? message.checkpoint : rewindPointOf(index)) ? onRewind : undefined}
                rewindPoint={rewindPointOf(index)}
                chatId={state.sessionId}
                onRetry={index === lastAssistant && !streaming && retryText ? () => void actions.sendMessage(retryText) : undefined}
                onRegression={admin && message.role === "assistant" && message.messageId && !streaming ? onRegression : undefined}
                onSaveDocument={message.role === "assistant" && message.messageId && !streaming ? onSaveDocument : undefined}
                onShare={message.role === "assistant" && message.messageId && !streaming ? onShare : undefined}
              />
            ))}
            {streaming && <LiveReply onNear={followIfNear} />}
            {state.truncatedContinue && !streaming && (
              <div className="chat-message-row">
                <div className="chat-message-container flex flex-wrap items-center gap-3 rounded-xl border border-primary/40 bg-primary/8 p-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium">The answer reached its length limit</p>
                    <p className="text-xs text-muted-foreground">Continue to get the rest of it.</p>
                  </div>
                  <Button size="sm" onClick={actions.continueAnswer}>Continue</Button>
                  <Button size="sm" variant="ghost" onClick={actions.dismissContinue}>Dismiss</Button>
                </div>
              </div>
            )}
          </div>
        )}

        <div className="chat-message-row pb-2">
          <div className="chat-message-container">
            <ChatRunStatus
              progress={null}
              recovery={recoveryWorthShowing(state.recovery.state, stoppedRequestId) ? state.recovery.state : null}
              stopping={!!stoppedRequestId && state.recovery.state?.originRequestId === stoppedRequestId}
              storageUnavailable={state.draftStorageFailed}
              onRefresh={() => void state.recovery.refresh()}
              onStop={actions.stopRecoveredRun}
            />
          </div>
        </div>
      </div>

      {showScrollDown && (
        <Button
          variant="outline"
          size="icon"
          aria-label="Scroll to the latest message"
          onClick={() => {
            nearBottom.current = true;
            scrollToEnd(true);
          }}
          className="absolute bottom-3 left-1/2 z-10 -translate-x-1/2 rounded-full bg-background shadow-md"
        >
          <ArrowDown />
        </Button>
      )}
      {regression && regressionAt >= 0 && (
        <RegressionDialog
          sessionId={state.sessionId}
          messageId={regression}
          request={regressionRequest}
          open
          onOpenChange={(open) => !open && setRegression(null)}
        />
      )}
      <LazyShareDialog
        target={sharing && sessionId ? { chatId: sessionId, messageId: sharing } : null}
        onClose={() => setSharing(null)}
      />
    </div>
  );
}
