/**
 * An agent's edit history with undo (docs/personal-agents.md): every saved change of its
 * name, instructions, settings or model is a version, newest first, with what changed
 * from what to what. Restoring one brings its fields back and is itself a new version, so
 * a restore can be undone too. A shared agent's history is its administrators'.
 *
 * Wiring in `AgentModal.tsx` (owned by another change): render
 *   <AgentHistory agentId={editingAgent.id} userId={me?.user_id} onRestored={reloadAgent} />
 * in a "History" section or tab of the dialog for an agent that is already saved.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Undo2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { addToast } from "../../components/Toast";
import { agentContextApi, type AgentChange, type AgentVersion } from "../context/api";

const PAGE = 20;
const KEY = ["agent-versions"] as const;

const LABELS: Record<string, string> = {
  name: "Name",
  provider: "Provider",
  model: "Model",
  system_prompt: "Instructions",
  shared: "Shared with everyone",
};

export function fieldWords(field: string): string {
  if (LABELS[field]) return LABELS[field];
  const key = field.startsWith("settings.") ? field.slice("settings.".length) : field;
  const words = key.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function valueWords(value: unknown): string {
  if (value === null || value === undefined || value === "") return "not set";
  if (typeof value === "boolean") return value ? "yes" : "no";
  const text = typeof value === "string" ? value : Array.isArray(value) ? value.join(", ") : JSON.stringify(value);
  return text.length > 120 ? `${text.slice(0, 119)}…` : text;
}

export function actionWords(version: AgentVersion): string {
  switch (version.action) {
    case "created": return "Made";
    case "edited": return "Edited";
    case "model": return "Model changed";
    case "restored": return version.restored_from ? `Restored from version ${version.restored_from}` : "Restored";
    default: return "Before history began";
  }
}

function when(seconds: number): string {
  const date = new Date(seconds * 1000);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function Change({ change }: { change: AgentChange }) {
  return (
    <li className="space-y-0.5 text-xs">
      <p className="font-medium text-foreground">{fieldWords(change.field)}</p>
      <p dir="auto" className="break-words text-muted-foreground">
        <span>{valueWords(change.before)}</span> → <span>{valueWords(change.after)}</span>
      </p>
    </li>
  );
}

export function AgentHistory({ agentId, userId, onRestored }: {
  agentId: string;
  /** The signed-in person, so a change reads "you". */
  userId?: string;
  onRestored?: () => void;
}) {
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const list = useQuery({
    queryKey: [...KEY, agentId, offset],
    queryFn: () => agentContextApi.versions(agentId, PAGE, offset),
  });
  const versions = list.data?.versions ?? [];
  const total = list.data?.total ?? 0;
  const newest = versions.length && offset === 0 ? versions[0].version : null;

  const restore = async (version: AgentVersion) => {
    const ok = await confirmDialog({
      title: `Restore version ${version.version}?`,
      description: "Its name, instructions and settings come back. The restore is saved as a new version, so you can undo it.",
      confirmLabel: "Restore",
    });
    if (!ok) return;
    setBusy(true);
    try {
      const made = await agentContextApi.restore(agentId, version.version);
      addToast({
        type: "success",
        title: `Version ${version.version} is back as version ${made.version?.version ?? "?"}`,
        ...(made.model_kept ? { description: "Its model cannot start here now, so the agent keeps its current model." } : {}),
      });
      setOffset(0);
      onRestored?.();
    } catch (exc) {
      addToast({ type: "error", title: "The version was not restored", description: exc instanceof Error ? exc.message : "Network error" });
    } finally {
      setBusy(false);
      void queryClient.invalidateQueries({ queryKey: KEY });
    }
  };

  return (
    <section aria-labelledby="agent-history-title" className="space-y-2">
      <h3 id="agent-history-title" className="flex items-center gap-1.5 text-sm font-medium">
        <History className="size-4" aria-hidden /> History{list.data ? ` (${total})` : ""}
      </h3>
      {list.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Loading…</p>}
      {list.isError && (
        <p role="alert" className="text-sm text-muted-foreground">
          The history could not be loaded.{" "}
          <button type="button" className="underline" onClick={() => void list.refetch()}>Try again</button>
        </p>
      )}
      {list.data && total === 0 && (
        <p className="text-sm text-muted-foreground">
          No changes kept yet. History begins with the next change you save.
        </p>
      )}
      {versions.length > 0 && (
        <ul className="divide-y divide-border">
          {versions.map((version) => (
            <li key={version.version} className="space-y-1.5 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <p className="min-w-0 flex-1 text-sm">
                  <span className="font-medium">Version {version.version}</span>
                  {version.version === newest && <span className="ms-2 text-xs text-muted-foreground">Current</span>}
                </p>
                {version.version !== newest && (
                  <Button size="sm" variant="outline" disabled={busy} aria-label={`Restore version ${version.version}`} onClick={() => void restore(version)}>
                    <Undo2 aria-hidden /> Restore
                  </Button>
                )}
              </div>
              <p className="text-xs text-muted-foreground">
                {actionWords(version)} · {when(version.at)}
                {version.by ? ` · by ${version.by === userId ? "you" : "an administrator"}` : ""}
              </p>
              {version.diff.length > 0 && (
                <ul className="space-y-1.5 ps-1">
                  {version.diff.map((change) => <Change key={change.field} change={change} />)}
                </ul>
              )}
              {version.action === "before history" && (
                <p className="text-xs text-muted-foreground">How it was before history began.</p>
              )}
            </li>
          ))}
        </ul>
      )}
      {total > PAGE && (
        <nav aria-label="Pages of history" className="flex items-center justify-between gap-2 pt-1 text-xs text-muted-foreground">
          <Button size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</Button>
          <span>{offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
          <Button size="sm" variant="outline" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Older</Button>
        </nav>
      )}
    </section>
  );
}
