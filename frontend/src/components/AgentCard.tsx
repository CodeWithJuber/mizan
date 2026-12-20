import { MessageSquare, ShieldCheck, Star, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Agent, AgentMartaba } from "../types";
import { AGENT_AVATAR_MAX, agentSettingsFrom, agentTools, textLength } from "../utils/agentSettings.ts";
import { levelWords, roleWords } from "../features/agents/words";

export const NAFS_LEVELS: Record<
  number,
  { latin: string; color: string; desc: string }
> = {
  1: { latin: "Ammara", color: "#ef4444", desc: "Raw potential" },
  2: { latin: "Lawwama", color: "#f97316", desc: "Self-correcting" },
  3: { latin: "Mulhama", color: "#f59e0b", desc: "Inspired" },
  4: { latin: "Mutmainna", color: "#84cc16", desc: "Tranquil" },
  5: { latin: "Radiya", color: "#10b981", desc: "Content" },
  6: { latin: "Mardiyya", color: "#06b6d4", desc: "Pleasing" },
  7: { latin: "Kamila", color: "#a78bfa", desc: "Perfected" },
};

// The agent's state as a pill in the semantic tokens, always with its word.
const STATE_TONES: Record<string, string> = {
  resting: "bg-muted text-muted-foreground",
  thinking: "bg-info/10 text-info",
  acting: "bg-warning/10 text-foreground",
  learning: "bg-success/10 text-success",
  error: "border border-destructive/40 text-destructive",
};

/** The agent's own avatar (an emoji or a few letters), else its initial. */
export function AgentAvatar({ agent, className }: { agent: Pick<Agent, "name" | "settings">; className?: string }) {
  // A longer avatar (an image link from another client) shows as the initial here.
  const saved = agentSettingsFrom(agent.settings).avatar;
  const avatar = saved && textLength(saved) <= AGENT_AVATAR_MAX ? saved : null;
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex shrink-0 items-center justify-center overflow-hidden rounded-full border border-border bg-muted font-semibold text-brand",
        className,
      )}
    >
      {avatar ?? (agent.name[0]?.toUpperCase() || "A")}
    </span>
  );
}

/** The record behind an agent's Martaba stage, in words (report only: it limits nothing). */
export function martabaRecord(martaba: AgentMartaba): string {
  const counted = martaba.counted
    ? `${martaba.verified} of ${martaba.counted} checked runs verified`
    : "No checked runs yet";
  const next = martaba.stage < 7 ? `; ${martaba.to_next} more in a row for stage ${martaba.stage + 1}` : "";
  return `${counted}${next}. Shown only: it never limits what the agent may do.`;
}

interface AgentCardProps {
  agent: Agent;
  /** Start a new chat this agent answers. */
  onChat?: () => void;
}

export function AgentCard({ agent, onChat }: AgentCardProps) {
  const nafs = NAFS_LEVELS[agent.nafs_level] || NAFS_LEVELS[1];
  const tools = agentTools(agent);
  const role = roleWords(agent.role);
  const level = levelWords(agent.nafs_level);
  const level7 = Math.min(7, Math.max(1, agent.nafs_level || 1));

  return (
    <article className="card flex h-full flex-col" aria-label={`Agent ${agent.name}`}>
      <div className="mb-3 flex items-start gap-3">
        <AgentAvatar agent={agent} className="size-10 text-sm" />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold text-foreground">{agent.name}</div>
          <div className="text-xs text-muted-foreground" title={role.term ?? undefined}>{role.plain}</div>
          {(agent.is_default || agent.mizan_own || agent.shared !== undefined || agent.martaba) && (
            <div className="mt-1 flex flex-wrap gap-1">
              {agent.mizan_own && (
                <Badge variant="secondary" title="Answers when you have chosen no other agent">MIZAN's own</Badge>
              )}
              {agent.is_default && (
                <Badge>
                  <Star /> Default
                </Badge>
              )}
              {agent.shared !== undefined && (
                <Badge variant="outline" title={agent.shared ? "Everyone on this server can chat with it" : "Only you can see it"}>
                  {agent.shared ? "Shared" : "Private"}
                </Badge>
              )}
              {agent.martaba && (
                <Badge variant="secondary" title={martabaRecord(agent.martaba)} data-testid="martaba-stage">
                  <ShieldCheck /> Stage {agent.martaba.stage}/7 · {agent.martaba.name}
                </Badge>
              )}
            </div>
          )}
        </div>
        <span className={cn("rounded-full px-2 py-0.5 text-xs font-medium", STATE_TONES[agent.state] || STATE_TONES.resting)}>
          {agent.state}
        </span>
      </div>

      <div className="mb-2 flex items-center gap-2">
        <span className="min-w-[72px] text-xs text-muted-foreground" title={level.term}>
          {level.plain}
        </span>
        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
          <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${(level7 / 7) * 100}%` }} />
        </div>
        <span className="whitespace-nowrap text-xs italic text-muted-foreground">{nafs.desc}</span>
      </div>

      {/* Internal Ruh workload counter — backend sends 0-100 already. */}
      {agent.ruh_energy != null && (
        <div className="mb-3 flex items-center gap-2">
          <span
            className="min-w-[72px] text-xs text-muted-foreground"
            title="Ruh: an internal task/idle counter; not training progress, CPU usage, or capability."
          >
            Workload
          </span>
          <div className="h-1 flex-1 overflow-hidden rounded-full bg-muted">
            <div
              className={cn(
                "h-full rounded-full transition-all",
                agent.ruh_energy > 60 ? "bg-success" : agent.ruh_energy > 30 ? "bg-warning" : "bg-destructive",
              )}
              style={{ width: `${Math.min(100, agent.ruh_energy)}%` }}
            />
          </div>
          <span className="whitespace-nowrap font-mono text-xs tabular-nums text-muted-foreground">
            {agent.ruh_energy.toFixed(0)}/100
          </span>
        </div>
      )}

      <div className="grid grid-cols-3 gap-2">
        {[
          { label: "Tasks", value: agent.total_tasks, good: undefined as boolean | undefined, title: "Tasks it has done" },
          {
            label: "Success", value: `${(agent.success_rate * 100).toFixed(0)}%`, good: agent.success_rate > 0.7,
            title: "Share of its tasks that succeeded",
          },
          { label: "Lessons", value: agent.hikmah_count, good: undefined, title: "Hikmah: lessons it learned from its work" },
        ].map((stat) => (
          <div key={stat.label} className="rounded border border-border/60 bg-muted/50 px-1 py-1.5 text-center" title={stat.title}>
            <span
              className={cn(
                "block font-mono text-sm",
                // A high rate stays in the text colour: --success on this tint is under 4.5:1.
                stat.good === false ? "text-destructive" : "text-foreground",
              )}
            >
              {stat.value}
            </span>{" "}
            <span className="block text-xs text-muted-foreground">{stat.label}</span>
          </div>
        ))}
      </div>

      {tools.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1" title={tools.join(", ")}>
          {tools.slice(0, 4).map((t) => (
            <span key={t} className="tool-tag">
              {t}
            </span>
          ))}
          {tools.length > 4 && (
            <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-muted-foreground">+{tools.length - 4}</span>
          )}
        </div>
      )}

      {agent.model && (
        <div className="mt-2 flex items-center gap-1.5">
          {agent.follows_default ? (
            <span className="truncate rounded border border-border bg-muted px-2 py-0.5 text-xs text-muted-foreground" title={`Now ${agent.model}`}>
              MIZAN's default model
            </span>
          ) : (
            <span className="truncate rounded border border-border bg-muted px-2 py-0.5 font-mono text-xs text-muted-foreground">
              {agent.model}
            </span>
          )}
        </div>
      )}

      {agent.martaba && (
        <p className="mt-2 text-xs text-muted-foreground" data-testid="martaba-record">
          {martabaRecord(agent.martaba)}
        </p>
      )}

      {agent.provider_warning && (
        <p className="mt-2 flex items-start gap-1.5 rounded-md border border-warning/40 bg-warning/10 px-2 py-1.5 text-xs text-foreground">
          <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-warning" />
          <span className="min-w-0 wrap-break-word">{agent.provider_warning}</span>
        </p>
      )}

      {onChat && (
        <div className="mt-auto pt-3">
          <Button variant="outline" size="sm" className="w-full" onClick={onChat}>
            <MessageSquare /> Chat with this agent<span className="sr-only"> ({agent.name})</span>
          </Button>
        </div>
      )}
    </article>
  );
}
