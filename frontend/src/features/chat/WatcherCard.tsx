/**
 * A watcher the chat just made (`usage.watcher`, docs/muraqabah.md): what it does, when,
 * which agent, with Open (the Watchers page, this watcher picked) and Pause.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, buttonVariants } from "@/components/ui/button";
import { useApi } from "../../hooks/useApi";
import { useAgents } from "../agents/agents";
import type { MessageUsageMeta } from "../../types";

export type WatcherCardData = NonNullable<MessageUsageMeta["watcher"]>;

export function isWatcherCard(value: unknown): value is WatcherCardData {
  if (!value || typeof value !== "object") return false;
  const card = value as Record<string, unknown>;
  return typeof card.id === "string" && typeof card.title === "string" && typeof card.when === "string";
}

function nextLabel(next: string | null): string {
  if (!next) return "";
  const date = new Date(next);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function WatcherCardView({
  watcher,
  onPause,
  agentName,
}: {
  watcher: WatcherCardData;
  onPause: (id: string) => Promise<unknown>;
  agentName?: string;
}) {
  const [state, setState] = useState<"on" | "pausing" | "paused">(watcher.enabled ? "on" : "paused");
  const [error, setError] = useState("");
  const next = nextLabel(watcher.next);

  const pause = async () => {
    setState("pausing");
    setError("");
    try {
      await onPause(watcher.id);
      setState("paused");
    } catch (failure) {
      setState("on");
      setError(`It could not be paused: ${(failure as Error).message || "no answer"}. Try again, or open it.`);
    }
  };

  return (
    <section
      aria-label={`Watcher made: ${watcher.title}`}
      className="mt-2 rounded-xl border border-border bg-card p-3 text-sm"
    >
      <p className="text-xs text-muted-foreground">Watcher made</p>
      {/* The region is named by the title: a heading here would skip a level under the chat's h1. */}
      <p className="font-semibold text-foreground wrap-break-word">{watcher.title}</p>
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
        <dt className="text-muted-foreground">What</dt>
        <dd className="text-foreground wrap-break-word">{watcher.does}</dd>
        <dt className="text-muted-foreground">When</dt>
        <dd className="text-foreground">
          {watcher.when}
          {next && state !== "paused" ? ` · next ${next}` : ""}
        </dd>
        <dt className="text-muted-foreground">Agent</dt>
        <dd className="text-foreground">
          {watcher.by_agent === false ? "None: MIZAN does it itself, with no model" : agentName || "Your default agent"}
        </dd>
      </dl>
      <div className="mt-2 flex flex-wrap items-center gap-2" aria-live="polite">
        <Link
          to={`/automations/watchers?watcher=${encodeURIComponent(watcher.id)}`}
          className={buttonVariants({ variant: "outline", size: "sm" })}
        >
          Open
        </Link>
        {state === "paused" ? (
          <span className="text-xs text-muted-foreground">Paused. Resume it on the Watchers page.</span>
        ) : (
          <Button variant="ghost" size="sm" disabled={state === "pausing"} onClick={() => void pause()}>
            Pause
          </Button>
        )}
        {error && <span className="text-xs text-foreground">{error}</span>}
      </div>
    </section>
  );
}

/** The card in a chat answer: pausing it changes the watcher (`PATCH {enabled: false}`). */
export function WatcherCard({ watcher }: { watcher: WatcherCardData }) {
  const api = useApi();
  // The watcher's agent by name, from the list the chat keeps for who answers.
  const { data: agents } = useAgents();
  const agentName = watcher.agent_id ? agents?.find((agent) => agent.id === watcher.agent_id)?.name : undefined;
  return (
    <WatcherCardView
      watcher={watcher}
      agentName={agentName}
      onPause={(id) => api.patch(`/muraqabah/watchers/${encodeURIComponent(id)}`, { enabled: false })}
    />
  );
}
