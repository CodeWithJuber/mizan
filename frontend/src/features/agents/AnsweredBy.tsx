/**
 * The picture and name on an answer: the agent that wrote it, MIZAN for MIZAN's own
 * agent, or "A deleted agent" for one that no longer exists.
 */
import { Scale, UserX } from "lucide-react";
import { cn } from "@/lib/utils";
import { AgentAvatar } from "../../components/AgentCard";
import { answererOf, answeringAgent, useAgents, useSelectedAgent, type Answerer } from "./agents";

/** MIZAN's own mark (the scales). */
export function MizanMark({ className = "" }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn("inline-flex size-7 shrink-0 items-center justify-center rounded-full bg-primary/15 text-brand", className)}
    >
      <Scale className="size-4" />
    </span>
  );
}

/** Who wrote an answer: `id` is what a saved answer records, `name` what a live one carries. */
export function useAnswerer(id?: string | null, name?: string | null): Answerer {
  const { data: agents, isSuccess } = useAgents();
  const chatAgent = useSelectedAgent();
  return answererOf(answeringAgent({ id, name }, agents, isSuccess), chatAgent);
}

export function AnswererMark({ answerer, className }: { answerer: Answerer; className?: string }) {
  if (answerer.kind === "agent") return <AgentAvatar agent={answerer.agent} className={cn("size-7 text-xs", className)} />;
  if (answerer.kind === "deleted") {
    return (
      <span
        aria-hidden="true"
        data-answerer="deleted"
        className={cn("inline-flex size-7 shrink-0 items-center justify-center rounded-full border border-border bg-muted text-muted-foreground", className)}
      >
        <UserX className="size-3.5" />
      </span>
    );
  }
  if (answerer.kind === "named") {
    return <AgentAvatar agent={{ name: answerer.name, settings: {} }} className={cn("size-7 text-xs", className)} />;
  }
  return <MizanMark className={className} />;
}

export function AnswererName({ answerer, className }: { answerer: Answerer; className?: string }) {
  const base = cn("text-sm font-medium text-foreground", className);
  if (answerer.kind === "agent") return <span className={base}>{answerer.agent.name}</span>;
  if (answerer.kind === "named") return <span className={base}>{answerer.name}</span>;
  if (answerer.kind === "deleted") {
    return (
      <span className={cn(base, "text-muted-foreground")} title="The agent that wrote this answer has been deleted">
        A deleted agent
      </span>
    );
  }
  return (
    <span className={base} title={answerer.agent ? `MIZAN's own agent (${answerer.agent.name})` : "MIZAN's own agent"}>
      MIZAN
    </span>
  );
}
