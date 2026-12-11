/**
 * Starter agents by kind of work (GET /api/agents/starters): each is made yours with
 * the same import an exported agent uses, then changed like any agent of yours.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import type { ApiClient } from "../types";
import { addToast } from "./Toast";

interface Starter {
  id: string;
  summary: string;
  review_points?: string[];
  import: { format: string; agent: { name: string; settings?: { permission_mode?: string } } };
}

const MODE_WORDS: Record<string, string> = {
  ask: "asks before every change",
  auto_edits: "edits its project, asks before anything else",
};

export function StarterAgents({ api, onMade }: { api: ApiClient; onMade: () => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const starters = useQuery({
    queryKey: ["agent-starters"],
    queryFn: async () => ((await api.get("/agents/starters")).starters as Starter[] | undefined) ?? [],
    enabled: open,
  });

  const use = async (starter: Starter) => {
    setBusy(starter.id);
    try {
      await api.post("/agents/import", starter.import);
      addToast({ type: "success", title: `${starter.import.agent.name} is yours`, description: "Change its instructions, tools and connectors in its settings." });
      setOpen(false);
      onMade();
    } catch (error) {
      addToast({ type: "error", title: "Not made", description: (error as Error).message });
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        <Sparkles /> From a starter
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Start from a starter agent</DialogTitle>
            <DialogDescription>
              Plain starting points by kind of work. Each begins careful and becomes yours to change.
            </DialogDescription>
          </DialogHeader>
          {starters.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
          {starters.isError && <p className="text-sm text-muted-foreground">The starters could not be loaded. Try again.</p>}
          <ul className="space-y-2">
            {(starters.data ?? []).map((starter) => (
              <li key={starter.id} className="flex items-center gap-3 rounded-lg border p-3">
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{starter.import.agent.name}</p>
                  <p className="text-xs text-muted-foreground">
                    {starter.summary} It {MODE_WORDS[starter.import.agent.settings?.permission_mode ?? ""] ?? "asks before acting"}.
                  </p>
                  {!!starter.review_points?.length && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      <span className="font-medium text-foreground">Stops to ask you before:</span> {starter.review_points.join("; ")}.
                    </p>
                  )}
                </div>
                <Button size="sm" disabled={busy !== null} onClick={() => void use(starter)}>
                  {busy === starter.id ? "Making…" : "Use"}
                </Button>
              </li>
            ))}
          </ul>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** What to check before an agent is given tools, connectors or a freer mode. */
export function AccessChecklist() {
  return (
    <details className="rounded-lg border p-3 text-sm">
      <summary className="cursor-pointer font-medium">Before you give this agent more access</summary>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-muted-foreground">
        <li>Check what it may do without asking (its permission mode, under Advanced settings) and which tools it has.</li>
        <li>Give it only the connectors it needs: each one can read or change what that account can.</li>
        <li>Keep secrets and other people&apos;s data out of its instructions and starter prompts.</li>
        <li>Try it first on small, low-risk tasks, in Plan or Ask mode, and read its run records (Settings → Oversight).</li>
        <li>Keep a person&apos;s approval for anything that sends, pays, deletes or publishes.</li>
      </ul>
    </details>
  );
}
