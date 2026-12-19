import { useEffect, useState } from "react";
import { STILL_WORKING, phaseLabel, type ChatRecoveryState } from "../utils/chatRecovery.ts";

export function ChatRunStatus({ progress, recovery, onRefresh, onStop, storageUnavailable, stopping }: {
  progress: { startedAt: number; phase?: string } | null;
  recovery: ChatRecoveryState | null;
  /** The run is one the person stopped: the server is still cancelling it. */
  stopping?: boolean;
  onRefresh: () => void;
  onStop?: () => void;
  storageUnavailable?: boolean;
}) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!progress) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [progress?.startedAt]);
  if (!progress && !recovery && !storageUnavailable) return null;
  const blocked = recovery && ["checking", "active", "unknown"].includes(recovery.state);
  return <div role="status" className="rounded-xl border bg-card p-3 text-sm">
    {storageUnavailable && <p role="alert" className="mb-2 text-xs text-amber-800 dark:text-warning">
      Your browser could not save all received text for local recovery. Copy any important text before reloading or leaving this conversation.
    </p>}
    {progress ? <>
      <p>{phaseLabel(progress.phase)} · {Math.max(0, Math.floor((now - progress.startedAt) / 1000))}s since send</p>
      <p className="mt-1 text-xs text-muted-foreground">Elapsed time is measured in this browser. No completion estimate is available.</p>
    </> : recovery && <>
      <p>{recovery.state === "checking" ? "Checking whether the answer is saved…"
        : recovery.state === "active" ? stopping ? "MIZAN is still stopping this run on the server." : STILL_WORKING
          : recovery.state === "unknown" ? "Not confirmed yet whether this answer finished. MIZAN checks again by itself."
            : recovery.state === "terminal" ? recovery.request?.status === "cancelled"
              ? "This run was stopped. You can send a new message."
              : recovery.historySaved === false
              ? "The run ended, but its answer was not saved. Your message is not sent again by itself."
              : "The run has ended. The saved answer is shown."
              : "No run is going in this chat. You can send a new message."}</p>
      {recovery.state === "active" && <p className="mt-1 text-xs text-muted-foreground">
        {phaseLabel(recovery.request?.phase)}{recovery.request?.elapsed_ms != null
          ? ` · ${Math.floor(recovery.request.elapsed_ms / 1000)}s on the server at the last check` : ""}.
      </p>}
      {blocked && <p className="mt-1 text-xs text-muted-foreground">
        {recovery.message ?? "Sending is paused until this answer is saved or stopped. Your message is never sent twice."}
      </p>}
      {recovery.state === "unknown" && <p className="mt-1 text-xs text-muted-foreground">
        You can also start a new chat; this one's saved messages stay.
      </p>}
      {blocked && <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" onClick={onRefresh} disabled={recovery.state === "checking"}
          className="btn-secondary btn-sm">
          Check now
        </button>
        {recovery.state === "active" && onStop && !stopping && <button type="button" onClick={onStop}
          className="btn-danger btn-sm">
          Stop this run
        </button>}
      </div>}
    </>}
  </div>;
}
