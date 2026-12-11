/**
 * Choose one of the person's agents by name (shared ones and their own), or none: their
 * default agent then does the work. The server checks the choice when it is saved and
 * again at each run (docs/personal-agents.md, The default agent).
 */
import { useEffect, useState } from "react";
import type { ApiClient } from "../../types";

export interface AgentChoice {
  id: string;
  name: string;
}

/** The agents the person may choose (`GET /api/agents`), by name. */
export function useAgentChoices(api: ApiClient): { agents: AgentChoice[]; failed: boolean; loading: boolean } {
  const [agents, setAgents] = useState<AgentChoice[]>([]);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let live = true;
    api
      .get("/agents?detail=false")
      .then((data) => {
        if (!live) return;
        const list = Array.isArray(data.agents) ? data.agents : [];
        setAgents(
          list.flatMap((agent: { id?: unknown; name?: unknown }) =>
            typeof agent?.id === "string" ? [{ id: agent.id, name: typeof agent.name === "string" && agent.name ? agent.name : agent.id }] : [],
          ),
        );
      })
      .catch(() => live && setFailed(true))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [api]);
  return { agents, failed, loading };
}

export function AgentSelect({
  id,
  label,
  value,
  onChange,
  agents,
  failed = false,
  disabled = false,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (agentId: string) => void;
  agents: AgentChoice[];
  failed?: boolean;
  disabled?: boolean;
}) {
  // A choice no longer listed (deleted, or no longer theirs) stays visible as such, so
  // the person sees why MIZAN's own agent ran it.
  const unknown = value && !agents.some((agent) => agent.id === value);
  return (
    <div className="space-y-1">
      <label className="form-label" htmlFor={id}>
        {label}
      </label>
      <select
        id={id}
        className="form-select min-h-[44px] w-full"
        value={value}
        disabled={disabled}
        aria-describedby={failed ? `${id}-failed` : undefined}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">Your default agent</option>
        {agents.map((agent) => (
          <option key={agent.id} value={agent.id}>
            {agent.name}
          </option>
        ))}
        {unknown && <option value={value}>An agent no longer yours (MIZAN's own runs it)</option>}
      </select>
      {failed && (
        <p id={`${id}-failed`} className="text-xs text-muted-foreground">
          Your agents could not be listed: your default agent will be used. Reload the page to choose another.
        </p>
      )}
    </div>
  );
}
