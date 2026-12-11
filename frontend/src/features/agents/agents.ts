/**
 * The person's agents and which one answers each chat. A chat answers with, in
 * order: the agent it is bound to, the person's default agent, MIZAN's own agent
 * (the server decides the same way, D-0087). The binding is the server's: chat
 * history (`agent_id`) overwrites what this browser holds; the browser holds it
 * only for a chat with no message yet, until its first message binds it there.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { create } from "zustand";
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";
import { useAuth } from "../../app/auth";
import { useChatSummary } from "../chat/liveStore";
import { looksLikeRawId } from "../../utils/agentDisplay";
import type { Agent } from "../../types";

/** The one global pick from before chats kept their agent; read nowhere, removed once. */
const LEGACY_KEY = "mizan_selected_agent";
try {
  localStorage.removeItem(LEGACY_KEY);
} catch {
  // Nothing to remove where storage is closed.
}

/** At most this many chats are held here (the server keeps every binding). */
export const MAX_BOUND_CHATS = 200;

interface ChatAgents {
  /** chat id -> agent id, oldest first. */
  bound: Record<string, string>;
  /** Bind a chat to an agent; null forgets it here (the chat then follows the default). */
  bind: (sessionId: string, agentId: string | null) => void;
}

export const useChatAgents = create<ChatAgents>((set) => ({
  bound: {},
  bind: (sessionId, agentId) =>
    set(({ bound }) => {
      if (!sessionId) return { bound };
      const { [sessionId]: _previous, ...rest } = bound;
      if (!agentId) return { bound: rest };
      const entries = [...Object.entries(rest), [sessionId, agentId] as const];
      return { bound: Object.fromEntries(entries.slice(-MAX_BOUND_CHATS)) };
    }),
}));

/** The agent this chat is bound to in this browser, if any (read when a message is sent). */
export const boundAgentId = (sessionId: string): string | undefined => useChatAgents.getState().bound[sessionId];

export function agentsQueryKey(revision: number) {
  return ["agents", revision] as const;
}

/** GET /api/agents, refreshed while the page is open (levels and state change as agents work). */
export function useAgents() {
  const { token, revision } = useAuth();
  return useQuery({
    queryKey: agentsQueryKey(revision),
    enabled: Boolean(token),
    refetchInterval: 15_000,
    queryFn: async (): Promise<Agent[]> => {
      const response = await authFetch(`${config.API_URL}/agents`);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      return (data.agents || []) as Agent[];
    },
  });
}

/** MIZAN's own agent, when the server names it (older servers do not). */
export function mizanOwnAgent(agents: Agent[] | undefined): Agent | null {
  return agents?.find((agent) => agent.mizan_own) ?? null;
}

/** The agent that answers: the chat's while it still exists, else the default, MIZAN's own, the first. */
export function pickSelectedAgent(agents: Agent[] | undefined, boundId: string | null | undefined): Agent | null {
  if (!agents?.length) return null;
  return agents.find((agent) => agent.id === boundId)
    ?? agents.find((agent) => agent.is_default)
    ?? mizanOwnAgent(agents)
    ?? agents[0];
}

/** The agent that answers this chat. */
export function useChatAgent(sessionId: string): Agent | null {
  const { data: agents } = useAgents();
  const bound = useChatAgents((state) => state.bound[sessionId]);
  return pickSelectedAgent(agents, bound);
}

/** The agent that answers the chat open now. */
export function useSelectedAgent(): Agent | null {
  return useChatAgent(useChatSummary((state) => state.sessionId));
}

/** Why this agent answers: the chat is bound to it, it is the person's default, or it is MIZAN's own. */
export type AnswerSource = "chat" | "default" | "mizan";

/** Who answers the chat and why (as `pickSelectedAgent` and the server decide, D-0087). */
export function whoAnswers(agents: Agent[] | undefined, boundId: string | null | undefined): { agent: Agent | null; source: AnswerSource } {
  const bound = boundId ? agents?.find((agent) => agent.id === boundId) : undefined;
  if (bound) return { agent: bound, source: "chat" };
  const fallback = agents?.find((agent) => agent.is_default);
  if (fallback) return { agent: fallback, source: "default" };
  return { agent: pickSelectedAgent(agents, null), source: "mizan" };
}

export type AnsweringAgent =
  | { kind: "agent"; agent: Agent }
  | { kind: "deleted" }
  | { kind: "named"; name: string }
  | { kind: "unknown" };

/**
 * Who wrote an answer, from the id a saved answer records or the name a live one
 * carries. It is a deleted agent only once the agents have loaded and none has that id
 * (a name that is not an id is kept as it was written: an older answer's).
 */
export function answeringAgent(
  { id, name }: { id?: string | null; name?: string | null }, agents: Agent[] | undefined, loaded: boolean,
): AnsweringAgent {
  const known = loaded && !!agents?.length;
  const key = id?.trim();
  if (key) {
    const agent = agents?.find((item) => item.id === key);
    if (agent) return { kind: "agent", agent };
    return known ? { kind: "deleted" } : { kind: "unknown" };
  }
  const label = name?.trim();
  if (!label) return { kind: "unknown" };
  const agent = agents?.find((item) => item.id === label) ?? agents?.find((item) => item.name === label);
  if (agent) return { kind: "agent", agent };
  if (looksLikeRawId(label)) return known ? { kind: "deleted" } : { kind: "unknown" };
  return { kind: "named", name: label };
}

/** How an answer's writer is shown: MIZAN (its own agent), an agent, a deleted agent, or a name. */
export type Answerer =
  | { kind: "mizan"; agent: Agent | null }
  | { kind: "agent"; agent: Agent }
  | { kind: "deleted" }
  | { kind: "named"; name: string };

/** `fallback` (the chat's agent) is shown for an answer that names no agent we can read yet. */
export function answererOf(found: AnsweringAgent, fallback: Agent | null): Answerer {
  if (found.kind === "deleted") return found;
  if (found.kind === "named") return found.name === "MIZAN" ? { kind: "mizan", agent: null } : found;
  const agent = found.kind === "agent" ? found.agent : fallback;
  if (!agent || agent.mizan_own) return { kind: "mizan", agent };
  return { kind: "agent", agent };
}

export function useRefreshAgents() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: ["agents"] });
}
