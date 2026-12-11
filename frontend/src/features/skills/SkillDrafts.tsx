/**
 * Skill drafts (Tadwin, docs/skill-recorder.md): what "Save as skill" on a run, or a
 * browser recording, made. Each draft is reviewed here with every step and input and
 * becomes one of your skills only when you press Save skill. A step that changes
 * something always asks first; text the model wrote for that run is never shown.
 */
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldAlert, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { confirmDialog } from "@/components/ui/confirm";
import { addToast } from "../../components/Toast";
import {
  canSave,
  changeDraft,
  changesFrom,
  deleteDraft,
  effectWords,
  getDraft,
  listDrafts,
  saveDraft,
  stepArguments,
  type SkillDraft,
} from "./recorder";

const PAGE = 20;

const editable = (draft: SkillDraft): SkillDraft => ({
  ...draft,
  parameters: draft.parameters.map((item) => ({ ...item, was: item.name })),
});

const when = (value: number) => new Date(value * 1000).toLocaleString();

export default function SkillDrafts({ onSaved }: { onSaved?: () => void }) {
  const [search, setSearch] = useSearchParams();
  const selected = search.get("draft");
  const [shown, setShown] = useState(PAGE);
  const client = useQueryClient();
  const drafts = useQuery({ queryKey: ["skill-drafts", shown], queryFn: () => listDrafts(shown, 0) });
  const open = useQuery({
    queryKey: ["skill-draft", selected],
    queryFn: () => getDraft(selected ?? ""),
    enabled: Boolean(selected),
    retry: false,
  });
  const choose = (id: string | null) => {
    const next = new URLSearchParams(search);
    if (id) next.set("draft", id);
    else next.delete("draft");
    setSearch(next, { replace: true });
  };
  const refresh = () => client.invalidateQueries({ queryKey: ["skill-drafts"] });

  const items = drafts.data?.items ?? [];
  return (
    <div className="flex-1 space-y-4 overflow-y-auto p-4 sm:p-5">
      <p className="text-sm text-muted-foreground">
        Drafts made from your runs and recordings (Tadwin, تدوين). Review every step and input, then save it as
        a skill. A draft is never used until you save it.
      </p>
      {drafts.isLoading && (
        <p className="text-sm text-muted-foreground" aria-live="polite">
          Loading your drafts…
        </p>
      )}
      {drafts.isError && (
        <div className="rounded-lg border border-border p-3 text-sm" role="alert">
          <p>Your drafts could not be loaded: {drafts.error instanceof Error ? drafts.error.message : "no answer"}.</p>
          <Button size="sm" variant="outline" className="mt-2" onClick={() => void drafts.refetch()}>
            Try again
          </Button>
        </div>
      )}
      {drafts.isSuccess && !items.length && !selected && (
        <div className="rounded-lg border border-border p-4 text-sm">
          <p className="font-medium">No drafts yet.</p>
          <p className="mt-1 text-muted-foreground">
            Open a run that finished well under Oversight → Run records and press Save as skill.
          </p>
          <Link to="/settings/oversight" className={`mt-3 ${buttonVariants({ variant: "outline", size: "sm" })}`}>
            Open run records
          </Link>
        </div>
      )}
      {(items.length > 0 || selected) && (
        <div className="grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)]">
          <nav aria-label="Skill drafts" className="space-y-1">
            {items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => choose(item.id)}
                aria-current={item.id === selected ? "true" : undefined}
                className={`w-full rounded-lg border px-3 py-2 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                  item.id === selected ? "border-primary bg-accent" : "border-border hover:bg-muted"
                }`}
              >
                <span className="block truncate font-medium">{item.name}</span>
                <span className="block text-xs text-muted-foreground">
                  {item.steps.length} steps · {when(item.created)}
                </span>
              </button>
            ))}
            {drafts.data && drafts.data.total > items.length && (
              <Button size="sm" variant="ghost" onClick={() => setShown(shown + PAGE)}>
                Show more drafts
              </Button>
            )}
          </nav>
          <section aria-label="Review the draft" className="min-w-0">
            {!selected && <p className="text-sm text-muted-foreground">Choose a draft to review it.</p>}
            {selected && open.isLoading && <p className="text-sm text-muted-foreground">Loading the draft…</p>}
            {selected && open.isError && (
              <p className="text-sm" role="alert">
                This draft is no longer here (saved, deleted or erased with its chat).
              </p>
            )}
            {open.data && (
              <Review
                key={`${open.data.id}-${open.data.updated}`}
                draft={open.data}
                onChanged={(next) => {
                  client.setQueryData(["skill-draft", next.id], next);
                  void refresh();
                }}
                onGone={() => {
                  choose(null);
                  client.removeQueries({ queryKey: ["skill-draft", selected] });
                  void refresh();
                }}
                onSaved={onSaved}
              />
            )}
          </section>
        </div>
      )}
    </div>
  );
}

function Review({
  draft,
  onChanged,
  onGone,
  onSaved,
}: {
  draft: SkillDraft;
  onChanged: (next: SkillDraft) => void;
  onGone: () => void;
  onSaved?: () => void;
}) {
  // Keyed by the draft's id and updated time, so a kept draft starts a fresh edit.
  const [edit, setEdit] = useState<SkillDraft>(() => editable(draft));
  const problem = canSave(edit);
  const change = changesFrom(editable(draft), edit);
  const dirty = Object.keys(change).length > 0;
  const keep = async () => (dirty ? changeDraft(draft.id, change) : draft);

  const save = useMutation({
    mutationFn: async () => {
      const kept = await keep();
      return saveDraft(kept.id);
    },
    onSuccess: (saved) => {
      addToast({
        type: "success",
        title: `Saved as the skill ${saved.name}`,
        description: saved.held
          ? "MIZAN found words aimed at the AI in it: it waits for your Trust under Agent skills."
          : "Ask for it in chat, or type /" + saved.name,
      });
      // Gone first: the page then moves to the Agent skills tab, where the skill is listed.
      onGone();
      onSaved?.();
    },
    onError: (error: unknown) =>
      addToast({ type: "error", title: "Not saved", description: error instanceof Error ? error.message : undefined }),
  });
  const update = useMutation({
    mutationFn: keep,
    onSuccess: (next) => {
      addToast({ type: "success", title: "Draft kept" });
      onChanged(next);
    },
    onError: (error: unknown) =>
      addToast({ type: "error", title: "Not kept", description: error instanceof Error ? error.message : undefined }),
  });
  const remove = async () => {
    const sure = await confirmDialog({
      title: "Delete this draft?",
      description: "The run it came from is kept; only the draft goes.",
      confirmLabel: "Delete draft",
      destructive: true,
    });
    if (!sure) return;
    try {
      await deleteDraft(draft.id);
      addToast({ type: "success", title: "Draft deleted" });
      onGone();
    } catch (error) {
      addToast({ type: "error", title: "Not deleted", description: error instanceof Error ? error.message : undefined });
    }
  };
  const set = (patch: Partial<SkillDraft>) => setEdit((current) => ({ ...current, ...patch }));
  const id = (field: string) => `draft-${draft.id}-${field}`;

  return (
    <div className="space-y-5">
      <div className="space-y-3">
        <div className="space-y-1">
          <Label htmlFor={id("name")}>Name</Label>
          <Input id={id("name")} value={edit.name} maxLength={64} onChange={(e) => set({ name: e.target.value })} />
        </div>
        <div className="space-y-1">
          <Label htmlFor={id("description")}>Description</Label>
          <Input
            id={id("description")}
            value={edit.description}
            maxLength={1024}
            onChange={(e) => set({ description: e.target.value })}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor={id("when")}>When to use it</Label>
          <Textarea
            id={id("when")}
            value={edit.when_to_use}
            maxLength={500}
            rows={2}
            onChange={(e) => set({ when_to_use: e.target.value })}
          />
        </div>
        <p className="text-xs text-muted-foreground">
          Recorded from {draft.source.kind === "recording" ? "your browser" : "your request"}: “{draft.request}”
        </p>
      </div>

      {draft.findings.length > 0 && (
        <div className="flex gap-2 rounded-lg border border-border p-3 text-sm" role="note">
          <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          <p>
            MIZAN found words aimed at the AI in this skill (Amanah). Saved, it waits for your Trust under Agent
            skills before it is used.
          </p>
        </div>
      )}

      {(draft.notes ?? []).map((note) => (
        <p key={note} className="rounded-lg border border-border p-3 text-sm text-muted-foreground" role="note">
          {note}
        </p>
      ))}

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">Inputs</h3>
        {!edit.parameters.length && (
          <p className="text-sm text-muted-foreground">None: the skill runs the same each time.</p>
        )}
        <ul className="space-y-2">
          {edit.parameters.map((item, index) => (
            <li key={item.was ?? item.name} className="rounded-lg border border-border p-3">
              <div className="grid gap-2 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor={id(`input-${index}`)}>Input name</Label>
                  <Input
                    id={id(`input-${index}`)}
                    value={item.name}
                    maxLength={40}
                    onChange={(e) =>
                      set({
                        parameters: edit.parameters.map((p, i) => (i === index ? { ...p, name: e.target.value } : p)),
                      })
                    }
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor={id(`label-${index}`)}>Shown as</Label>
                  <Input
                    id={id(`label-${index}`)}
                    value={item.label}
                    maxLength={80}
                    onChange={(e) =>
                      set({
                        parameters: edit.parameters.map((p, i) => (i === index ? { ...p, label: e.target.value } : p)),
                      })
                    }
                  />
                </div>
              </div>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <span>{item.example ? `In that run: “${item.example}”` : "Asked each time (never recorded)"}</span>
                {item.example && (
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => set({ parameters: edit.parameters.filter((_p, i) => i !== index) })}
                  >
                    Keep “{item.example}” instead
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">Steps</h3>
        <ol className="space-y-2">
          {edit.steps.map((step, index) => (
            <li key={step.n} className="rounded-lg border border-border p-3">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium">Step {index + 1}</span>
                <code className="rounded bg-muted px-1.5 py-0.5 text-xs">{step.tool}</code>
                <Badge variant="outline">{effectWords(step.effect)}</Badge>
                {step.asks_first && <Badge variant="secondary">Asks first</Badge>}
                {!step.replayable && <Badge variant="outline">Written afresh each time</Badge>}
              </div>
              <p className="mt-2 break-words font-mono text-xs text-muted-foreground">{stepArguments(step)}</p>
              <div className="mt-2 flex flex-wrap items-center gap-3">
                {step.effect === "read" && (
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      className="size-4 accent-primary"
                      checked={step.asks_first}
                      onChange={(e) =>
                        set({
                          steps: edit.steps.map((s) => (s.n === step.n ? { ...s, asks_first: e.target.checked } : s)),
                        })
                      }
                    />
                    Ask me first
                  </label>
                )}
                <Button
                  size="xs"
                  variant="ghost"
                  aria-label={`Remove step ${index + 1}`}
                  onClick={() => set({ steps: edit.steps.filter((s) => s.n !== step.n) })}
                >
                  <Trash2 aria-hidden /> Remove
                </Button>
              </div>
            </li>
          ))}
        </ol>
      </div>

      <details className="rounded-lg border border-border p-3 text-sm">
        <summary className="cursor-pointer font-medium">SKILL.md as it will be saved</summary>
        <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap text-xs text-muted-foreground">
          {draft.preview.body}
        </pre>
        {dirty && <p className="mt-2 text-xs text-muted-foreground">Keep the draft to see your edits here.</p>}
      </details>

      {problem && (
        <p className="text-sm" role="alert">
          {problem}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button disabled={Boolean(problem) || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? "Saving…" : "Save skill"}
        </Button>
        <Button variant="outline" disabled={!dirty || Boolean(problem) || update.isPending} onClick={() => update.mutate()}>
          Keep draft
        </Button>
        <Button variant="destructive" onClick={() => void remove()}>
          Delete draft
        </Button>
      </div>
    </div>
  );
}
