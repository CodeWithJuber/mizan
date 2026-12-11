/**
 * The coding status bar (FR-003): what the next message runs with (agent, model, effort,
 * permission mode) and what the session has cost (context fill, this chat's spend,
 * today's money left), plus whether the project's current files are verified.
 * Model, effort and mode change the next message only, as the composer's controls do.
 */
import { lazy, Suspense } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bot, ChevronDown, Gauge, ShieldCheck, Wallet } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuLabel, DropdownMenuRadioGroup,
  DropdownMenuRadioItem, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { useChatActions, useChatState } from "../chat/ChatProvider";
import { useSelectedAgent } from "../agents/agents";
import { PERMISSION_LABELS } from "../../components/PermissionModeSwitch";
import { PERMISSION_MODES, type PermissionMode } from "../../utils/agentActivity";
import { AGENT_EFFORTS } from "../../utils/agentSettings";
import type { AgentEffort, MessageUsageMeta } from "../../types";
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";
import { type Project, workspaceApi } from "./projects";
import { budgetLabel, chatCost, contextLabel, costLabel, verifiedLabel, type Tone, type Verification } from "./statusLabels";

// Loaded when the model menu opens, so the Code page stays within its size budget.
const ModelPicker = lazy(() => import("../models/ModelPicker"));

const TONES: Record<Tone, string> = {
  success: "text-success",
  warning: "text-warning",
  destructive: "text-destructive",
  muted: "text-muted-foreground",
};

const EFFORT_WORDS: Record<AgentEffort, string> = {
  low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max",
};

const chip = "inline-flex h-7 max-w-56 items-center gap-1 rounded-md px-2 text-xs text-muted-foreground hover:bg-muted hover:text-foreground focus-ring";

async function spending(): Promise<{ remaining_usd?: { day?: number | null } }> {
  const response = await authFetch(`${config.API_URL}/iqtisad`);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.json();
}

export function StatusBar({ projectId, project }: { projectId: string; project?: Project }) {
  const state = useChatState();
  const actions = useChatActions();
  const agent = useSelectedAgent();
  const answers = state.messages
    .filter((message) => message.role === "assistant" && message.meta)
    .map((message) => message.meta as MessageUsageMeta);
  const latest = [...answers].reverse().find((meta) => meta.context);
  const context = contextLabel(latest?.context);
  const cost = costLabel(chatCost(answers));
  // Refreshed after each answer: the count of answers is part of each key.
  const budget = useQuery({ queryKey: ["iqtisad", "summary", answers.length], queryFn: spending, staleTime: 15_000 });
  const verification = useQuery({
    queryKey: ["code", "verification", projectId, answers.length],
    queryFn: () => workspaceApi<{ verification?: Verification | null }>(`/${encodeURIComponent(projectId)}/checkpoints`),
  });
  const verified = verifiedLabel(verification.data?.verification ?? null);
  const left = budgetLabel(budget.data);
  // The next message's values: the chat's choice, else the project's default, else the agent's.
  const defaults = project?.defaults ?? {};
  const model = state.chatModelOverride || defaults.model || agent?.model || "Agent's model";
  const agentEffort = defaults.effort ?? agent?.settings?.effort ?? null;
  const effort = state.chatEffort || agentEffort;
  const mode = state.permissionMode;

  return (
    <section
      aria-label="Session status"
      className="flex flex-wrap items-center gap-x-1 gap-y-0.5 border-t px-2 py-1"
    >
      <span className={cn(chip, "hover:bg-transparent hover:text-muted-foreground")} title="The agent that answers in this chat">
        <Bot className="size-3.5 shrink-0" aria-hidden />
        <span className="truncate">{agent?.name ?? "MIZAN"}</span>
      </span>

      <Popover>
        <PopoverTrigger render={<button type="button" className={chip} aria-label={`Model: ${model}. Change it for the next message`} />}>
          <span className="truncate font-mono">{model}</span>
          <ChevronDown className="size-3 shrink-0" aria-hidden />
        </PopoverTrigger>
        <PopoverContent side="top" align="start" className="w-80 max-w-[calc(100vw-2rem)] space-y-2 p-3">
          <Suspense fallback={<output className="text-xs text-muted-foreground">Loading…</output>}>
            <ModelPicker
              idPrefix="status-model"
              value={state.chatModelOverride}
              onChange={(id) => actions.setChatModelOverride(id)}
              ownModel={defaults.model || agent?.model}
            />
          </Suspense>
        </PopoverContent>
      </Popover>

      <DropdownMenu>
        <DropdownMenuTrigger render={<button type="button" className={chip} aria-label={`Effort: ${effort ? EFFORT_WORDS[effort] : "default"}. Change it for the next message`} />}>
          <Gauge className="size-3.5 shrink-0" aria-hidden />
          {/* The visible words begin the accessible name (WCAG 2.5.3, label in name). */}
          <span>Effort: {effort ? EFFORT_WORDS[effort] : "default"}</span>
          <ChevronDown className="size-3 shrink-0" aria-hidden />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-56">
          <DropdownMenuGroup>
            <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">How hard the next message thinks</DropdownMenuLabel>
            <DropdownMenuRadioGroup
              value={state.chatEffort || "agent"}
              onValueChange={(value) => actions.setChatEffort(value === "agent" ? "" : (value as AgentEffort))}
            >
              <DropdownMenuRadioItem value="agent">
                Agent's own{agentEffort ? ` (${EFFORT_WORDS[agentEffort]})` : ""}
              </DropdownMenuRadioItem>
              {AGENT_EFFORTS.map((level) => (
                <DropdownMenuRadioItem key={level} value={level}>{EFFORT_WORDS[level]}</DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuGroup>
        </DropdownMenuContent>
      </DropdownMenu>

      <DropdownMenu>
        <DropdownMenuTrigger
          disabled={state.streaming}
          render={<button type="button" className={chip} aria-label={`Permission mode: ${PERMISSION_LABELS[mode].title}. Change it`} />}
        >
          <ShieldCheck className="size-3.5 shrink-0" aria-hidden />
          <span>{PERMISSION_LABELS[mode].title}</span>
          <ChevronDown className="size-3 shrink-0" aria-hidden />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-72">
          <DropdownMenuGroup>
            <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">What MIZAN may do without asking</DropdownMenuLabel>
            <DropdownMenuRadioGroup value={mode} onValueChange={(value) => actions.setPermissionMode(value as PermissionMode)}>
              {PERMISSION_MODES.map((item) => (
                <DropdownMenuRadioItem key={item} value={item}>
                  <span className="min-w-0">
                    <span className="block">{PERMISSION_LABELS[item].title}</span>
                    <span className="block text-xs text-muted-foreground">{PERMISSION_LABELS[item].hint}</span>
                  </span>
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuGroup>
        </DropdownMenuContent>
      </DropdownMenu>

      <span className="mx-1 hidden h-4 w-px bg-border sm:block" aria-hidden />

      <span className="inline-flex h-7 items-center gap-1.5 px-2 text-xs text-muted-foreground" title="How full the model's window got in the last answer's run (its fullest call)">
        {context.share !== null && (
          <span className="inline-flex h-1.5 w-10 overflow-hidden rounded-full bg-muted" aria-hidden>
            <span className={cn("h-full", context.share >= 0.8 ? "bg-warning" : "bg-primary")} style={{ width: `${Math.round(context.share * 100)}%` }} />
          </span>
        )}
        <span>{context.text}</span>
      </span>

      <span className="inline-flex h-7 items-center gap-1 px-2 text-xs text-muted-foreground" title="What this chat's answers cost, and today's money left">
        <Wallet className="size-3.5 shrink-0" aria-hidden />
        <span>
          {cost}{left ? ` · ${left}` : ""}
          {project?.run_usd ? ` · Cap $${project.run_usd.toFixed(2)} a run` : ""}
        </span>
      </span>

      <span className={cn("inline-flex h-7 items-center gap-1 px-2 text-xs", TONES[verified.tone])} title="Whether the project's own tests and checks passed on its files as they are now (ForgeKit verify)">
        <ShieldCheck className="size-3.5 shrink-0" aria-hidden />
        <span>{verified.text}</span>
      </span>
    </section>
  );
}
