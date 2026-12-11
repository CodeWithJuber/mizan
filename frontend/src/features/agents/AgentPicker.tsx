/**
 * The chat header's one control for who answers: it says which agent answers now and
 * why, uses another agent in this chat (MIZAN's own first), makes the agent that
 * answers the person's default, and leads to the Agents page.
 */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronDown, Settings2, Star } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel,
  DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { AgentAvatar } from "../../components/AgentCard";
import { addToast } from "../../components/Toast";
import { useApi } from "../../hooks/useApi";
import type { Agent } from "../../types";
import { useChatSummary } from "../chat/liveStore";
import { MizanMark } from "./AnsweredBy";
import { mizanOwnAgent, useAgents, useChatAgents, useRefreshAgents, whoAnswers, type AnswerSource } from "./agents";
import { roleWords } from "./words";

/** The name a person reads: MIZAN for MIZAN's own agent. */
const shownName = (agent: Agent | null) => (!agent || agent.mizan_own ? "MIZAN" : agent.name);

function whyItAnswers(agent: Agent | null, source: AnswerSource): string {
  const who = !agent || agent.mizan_own ? "MIZAN's own agent" : agent.name;
  if (source === "chat") return `${who} answers in this chat.`;
  if (source === "default") return `${who} answers: it is your default agent.`;
  return `${who} answers.`;
}

function AgentRow({ agent }: { agent: Agent }) {
  const own = agent.mizan_own === true;
  const role = roleWords(agent.role);
  return (
    <>
      {own ? <MizanMark className="size-6" /> : <AgentAvatar agent={agent} className="size-6 text-xs font-medium" />}
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1">
          <span className="truncate">{own ? "MIZAN" : agent.name}</span>
          {agent.is_default && <Star className="size-3 text-brand" aria-label="your default" />}
        </span>
        <span className="block truncate text-xs text-muted-foreground" title={own ? agent.name : role.term ?? undefined}>
          {own ? "MIZAN's own agent" : role.plain}
        </span>
      </span>
    </>
  );
}

export function AgentPicker() {
  const api = useApi();
  const navigate = useNavigate();
  const refresh = useRefreshAgents();
  const { data: agents = [] } = useAgents();
  const sessionId = useChatSummary((state) => state.sessionId);
  const hasMessages = useChatSummary((state) => state.hasMessages);
  const bound = useChatAgents((state) => state.bound[sessionId]);
  const [saving, setSaving] = useState(false);
  const { agent, source } = whoAnswers(agents, bound);
  const own = mizanOwnAgent(agents);
  const others = agents.filter((item) => item.id !== own?.id);
  const name = shownName(agent);

  const choose = async (value: unknown) => {
    const target = agents.find((item) => item.id === value);
    if (!target || !sessionId || saving) return;
    const bind = useChatAgents.getState().bind;
    // A chat with no message yet is not on the server: its first message names the agent.
    if (!hasMessages) return bind(sessionId, target.id);
    setSaving(true);
    try {
      // null asks for MIZAN's own agent; the answer names the agent the chat is bound to now.
      const answer = await api.patch(`/chat/${encodeURIComponent(sessionId)}`, { agent_id: target.mizan_own ? null : target.id });
      const saved = answer.agent_id;
      bind(sessionId, typeof saved === "string" ? saved : saved === null ? null : target.id);
    } catch (error) {
      addToast({ type: "error", title: "Who answers was not changed", description: (error as Error).message });
    } finally {
      setSaving(false);
    }
  };

  const makeDefault = async (target: Agent) => {
    try {
      await api.put("/agents/default", { agent_id: target.id });
      refresh();
      addToast({
        type: "success", title: `${shownName(target)} is your default agent`,
        description: "It answers every chat you have not given an agent of its own.",
      });
    } catch (error) {
      addToast({ type: "error", title: "Default not changed", description: (error as Error).message });
    }
  };

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={<Button variant="ghost" size="sm" className="max-w-48 gap-1.5" aria-label={`Who answers: ${name}`} disabled={saving} />}
      >
        {!agent || agent.mizan_own ? <MizanMark className="size-5 [&_svg]:size-3" /> : <AgentAvatar agent={agent} className="size-5 text-micro" />}
        <span className="truncate">{name}</span>
        <ChevronDown className="size-3.5 text-muted-foreground" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-72">
        <DropdownMenuGroup>
          <DropdownMenuLabel>
            <span className="block text-foreground">Who answers</span>
            <span className="block font-normal">{whyItAnswers(agent, source)}</span>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Use in this chat</DropdownMenuLabel>
          <DropdownMenuRadioGroup value={agent?.id ?? ""} onValueChange={(value) => void choose(value)}>
            {[...(own ? [own] : []), ...others].map((item) => (
              <DropdownMenuRadioItem key={item.id} value={item.id} closeOnClick>
                <AgentRow agent={item} />
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
          {agents.length === 0 && <DropdownMenuItem disabled>No agents loaded</DropdownMenuItem>}
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        {agent && !agent.is_default && source !== "mizan" && (
          <DropdownMenuItem onClick={() => void makeDefault(agent)}>
            <Star /> Make {name} my default
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onClick={() => navigate("/agents")}>
          <Settings2 /> Manage agents
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
