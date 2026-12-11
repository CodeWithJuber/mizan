/**
 * Try an agent before saving it (docs/personal-agents.md): one message at a time to the
 * agent as it is defined right now, in the dialog or not yet saved. A try runs with the
 * same checks as a saved agent and is charged like a chat, but it is stateless: nothing
 * is remembered, learned or saved, and nothing it would change is allowed (plan mode).
 *
 * Wiring in `AgentModal.tsx` (owned by another change): render
 *   <TryAgent definition={{ agent_id: editingAgent?.id, name, type, provider, model,
 *     system_prompt, settings }} />
 * in a "Try it" section or tab of the dialog, passing the form's current values.
 */
import { useRef, useState } from "react";
import { Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { agentContextApi, type PreviewDefinition } from "../context/api";

interface Turn {
  id: number;
  said: string;
  answer: string;
  problem: string;
}

const REFUSALS: Record<string, string> = {
  budget_exhausted: "Your spending limit is reached, so this try did not run. Settings → Spending shows your limits and when they renew.",
  preview_timeout: "The try took too long. Try a shorter message.",
};

function problemWords(code: string | null): string {
  if (!code) return "The agent could not answer this time.";
  return REFUSALS[code] ?? `The agent could not answer this time (${code}).`;
}

export function TryAgent({ definition }: { definition: PreviewDefinition }) {
  const [said, setSaid] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const next = useRef(1);

  const send = async () => {
    const message = said.trim();
    if (!message || busy) return;
    setBusy(true);
    const id = next.current++;
    try {
      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
      const result = await agentContextApi.preview(definition, message, timezone);
      const answer = result.success ? result.answer : "";
      setTurns((all) => [...all, { id, said: message, answer, problem: result.success ? "" : problemWords(result.error_code) }]);
      setSaid("");
    } catch (exc) {
      setTurns((all) => [...all, { id, said: message, answer: "", problem: exc instanceof Error ? exc.message : "Network error" }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="try-agent-title" className="space-y-3">
      <div className="space-y-1">
        <h3 id="try-agent-title" className="text-sm font-medium">Try this agent</h3>
        <p className="text-xs text-muted-foreground">
          Nothing is saved: no memory, no history, and nothing it would change is allowed. A try is charged like a
          chat. Each message is answered on its own.
        </p>
      </div>
      {turns.length > 0 && (
        <ol className="space-y-3" aria-live="polite">
          {turns.map((turn) => (
            <li key={turn.id} className="space-y-1.5 text-sm">
              <p dir="auto" className="rounded-lg bg-muted px-3 py-2">{turn.said}</p>
              {turn.answer && <p dir="auto" className="whitespace-pre-wrap px-1">{turn.answer}</p>}
              {turn.problem && <p role="alert" className="px-1 text-destructive">{turn.problem}</p>}
            </li>
          ))}
        </ol>
      )}
      <div className="space-y-2">
        <label htmlFor="try-agent-message" className="sr-only">Say something to this agent</label>
        <Textarea
          id="try-agent-message"
          dir="auto"
          rows={2}
          value={said}
          maxLength={20000}
          placeholder="Say something to this agent"
          disabled={busy}
          onChange={(event) => setSaid(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void send();
            }
          }}
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button disabled={busy || !said.trim()} onClick={() => void send()}>
            <Send aria-hidden /> {busy ? "Trying…" : "Try it"}
          </Button>
          {turns.length > 0 && (
            <Button variant="ghost" onClick={() => setTurns([])}>Start over</Button>
          )}
        </div>
      </div>
    </section>
  );
}
