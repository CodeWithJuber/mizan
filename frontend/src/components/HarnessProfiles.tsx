/**
 * Settings → Developer → Harness profiles: the harness each model runs with
 * (backend/agents/harness_profiles.py, docs/harness.md#profiles-per-model). The list
 * is the order runs try the profiles in; each is added, edited or removed in a dialog
 * and the whole list is saved with PUT /api/harness/profiles, which checks every field.
 * A file the server cannot read is never overwritten by an edit: it is replaced only by
 * its own action, after asking, and the server keeps it as a dated backup.
 */

import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../hooks/useApi";
import type { ApiClient } from "../types";
import {
  draftFrom,
  fieldErrors,
  profileFrom,
  profilesBody,
  shortDigest,
  unreadableConflict,
  withProfile,
  withoutProfile,
  type Choice,
  type FieldErrors,
  type ProfileDraft,
  type ProfilesView,
  type Toggle,
} from "../utils/harness";
import { ChoiceSelect } from "./ChoiceSelect";
import { addToast } from "./Toast";
import { Button } from "./ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui/card";
import { confirmDialog } from "./ui/confirm";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Textarea } from "./ui/textarea";

const NOTE_BYTES = 2048;
const TOGGLES: Choice[] = [
  { value: "server", label: "Server's setting" },
  { value: "on", label: "On" },
  { value: "off", label: "Off" },
];

function levelChoices(levels: string[], unset: string): Choice[] {
  return [{ value: "", label: unset }, ...levels.map((level) => ({ value: level, label: level }))];
}

/** The setting's own words: MIZAN_EFFORT_SANDWICH → effort sandwich. */
function settingLabel(key: string): string {
  return key.replace(/^MIZAN_/, "").toLowerCase().replace(/_/g, " ");
}

function FieldError({ id, text }: { id: string; text?: string }) {
  if (!text) return null;
  return (
    <p id={id} className="text-xs text-destructive">
      {text}
    </p>
  );
}

function ProfileDialog({
  view,
  index,
  onClose,
  onSaved,
  onUnreadable,
  api,
}: {
  view: ProfilesView;
  /** The profile edited, or null for a new one. */
  index: number | null;
  onClose: () => void;
  onSaved: (view: ProfilesView) => void;
  /** The server could no longer read its file, so nothing was saved. */
  onUnreadable: (message: string) => void;
  api: ApiClient;
}) {
  const editing = index === null ? undefined : view.profiles[index];
  const [draft, setDraft] = useState<ProfileDraft>(() => draftFrom(editing, view.settings));
  const [errors, setErrors] = useState<FieldErrors>({ fields: {}, general: [] });
  const [saving, setSaving] = useState(false);
  const noteBytes = new TextEncoder().encode(draft.addendum).length;
  const set = (patch: Partial<ProfileDraft>) => setDraft((current) => ({ ...current, ...patch }));
  const invalid = (field: string) => Boolean(errors.fields[field]);

  const save = async () => {
    setSaving(true);
    setErrors({ fields: {}, general: [] });
    try {
      const profiles = withProfile(view.profiles, index, profileFrom(draft));
      const saved = (await api.put("/harness/profiles", profilesBody(profiles))) as unknown as ProfilesView;
      addToast({ type: "success", title: editing ? `Saved ${draft.name.trim()}` : `Added ${draft.name.trim()}` });
      onSaved(saved);
    } catch (exc) {
      const unreadable = unreadableConflict(exc);
      if (unreadable) {
        onUnreadable(unreadable);
        return;
      }
      const found = exc instanceof ApiError ? fieldErrors(exc.detail, index ?? view.profiles.length) : null;
      if (found && (Object.keys(found.fields).length || found.general.length)) setErrors(found);
      else {
        const message = exc instanceof Error ? exc.message : "";
        setErrors({ fields: {}, general: [message || "MIZAN could not be reached; nothing was saved. Try again."] });
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{editing ? `Edit ${editing.name}` : "Add a profile"}</DialogTitle>
          <DialogDescription>
            Only what you set here changes; the rest stays the server's. An agent's own settings still win.
          </DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          {errors.general.length > 0 && (
            <div role="alert" className="rounded-lg border border-destructive px-3 py-2 text-sm">
              {errors.general.map((line) => (
                <p key={line}>{line}</p>
              ))}
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="hp-name">Name</Label>
              <Input
                id="hp-name"
                value={draft.name}
                onChange={(event) => set({ name: event.target.value })}
                placeholder="lean"
                aria-invalid={invalid("name") || undefined}
                aria-describedby={invalid("name") ? "hp-name-error" : "hp-name-hint"}
                required
              />
              <p id="hp-name-hint" className="text-xs text-muted-foreground">
                Lowercase letters, digits, dots, dashes and underscores.
              </p>
              <FieldError id="hp-name-error" text={errors.fields.name} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="hp-match">Model pattern</Label>
              <Input
                id="hp-match"
                value={draft.match}
                onChange={(event) => set({ match: event.target.value })}
                placeholder="vendor-model-*"
                className="font-mono"
                aria-invalid={invalid("match") || undefined}
                aria-describedby={invalid("match") ? "hp-match-error" : "hp-match-hint"}
                required
              />
              <p id="hp-match-hint" className="text-xs text-muted-foreground">
                A model id with * for any run of characters and ? for one.
              </p>
              <FieldError id="hp-match-error" text={errors.fields.match} />
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            {(
              [
                ["effort", "Effort", "Server's effort"],
                ["plan", "Sandwich: plan", "One step above the run's"],
                ["verify", "Sandwich: verify", "One step above the run's"],
              ] as const
            ).map(([field, label, unset]) => (
              <div key={field} className="space-y-1.5">
                <Label htmlFor={`hp-${field}`}>{label}</Label>
                <ChoiceSelect
                  id={`hp-${field}`}
                  value={draft[field]}
                  choices={levelChoices(view.levels, unset)}
                  onChange={(value) => set({ [field]: value })}
                  invalid={invalid(field)}
                  describedBy={invalid(field) ? `hp-${field}-error` : undefined}
                />
                <FieldError id={`hp-${field}-error`} text={errors.fields[field]} />
              </div>
            ))}
          </div>

          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Harness settings</legend>
            <div className="grid gap-x-3 gap-y-2 sm:grid-cols-2">
              {view.settings.map((key) => (
                <div key={key} className="flex items-center justify-between gap-2">
                  <Label htmlFor={`hp-setting-${key}`} className="font-normal" title={key}>
                    {settingLabel(key)}
                  </Label>
                  <div className="w-40 shrink-0">
                    <ChoiceSelect
                      id={`hp-setting-${key}`}
                      value={draft.harness[key] ?? "server"}
                      choices={TOGGLES}
                      onChange={(value) => set({ harness: { ...draft.harness, [key]: value as Toggle } })}
                    />
                  </div>
                </div>
              ))}
            </div>
            <FieldError id="hp-harness-error" text={errors.fields.harness} />
          </fieldset>

          <div className="space-y-1.5">
            <Label htmlFor="hp-addendum">Note for this model</Label>
            <Textarea
              id="hp-addendum"
              value={draft.addendum}
              onChange={(event) => set({ addendum: event.target.value })}
              placeholder="Prefer one tool call at a time."
              aria-invalid={invalid("addendum") || undefined}
              aria-describedby={invalid("addendum") ? "hp-addendum-error" : "hp-addendum-hint"}
            />
            <p id="hp-addendum-hint" className={`text-xs ${noteBytes > NOTE_BYTES ? "text-destructive" : "text-muted-foreground"}`}>
              Added below MIZAN's own rules. {noteBytes} / {NOTE_BYTES} bytes.
            </p>
            <FieldError id="hp-addendum-error" text={errors.fields.addendum} />
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {(
              [
                ["toolsAllow", "tools_allow", "Tools allowed", "Only these, unless the agent has its own list."],
                ["toolsDeny", "tools_deny", "Tools denied", "Added to the agent's own denials."],
              ] as const
            ).map(([field, server, label, hint]) => (
              <div key={field} className="space-y-1.5">
                <Label htmlFor={`hp-${server}`}>{label}</Label>
                <Input
                  id={`hp-${server}`}
                  value={draft[field]}
                  onChange={(event) => set({ [field]: event.target.value })}
                  placeholder="web_read, http_get"
                  className="font-mono"
                  aria-invalid={invalid(server) || undefined}
                  aria-describedby={invalid(server) ? `hp-${server}-error` : `hp-${server}-hint`}
                />
                <p id={`hp-${server}-hint`} className="text-xs text-muted-foreground">
                  {hint} Separate names with commas.
                </p>
                <FieldError id={`hp-${server}-error`} text={errors.fields[server]} />
              </div>
            ))}
          </div>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={saving || !draft.name.trim() || !draft.match.trim()}>
              {saving ? "Saving…" : "Save profile"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function HarnessProfiles({ api }: { api: ApiClient }) {
  const [view, setView] = useState<ProfilesView | null>(null);
  const [loadError, setLoadError] = useState("");
  const [editing, setEditing] = useState<number | null | undefined>(undefined);
  const [removing, setRemoving] = useState(false);
  const [replacing, setReplacing] = useState(false);
  // The name the server kept an unreadable file under, after replacing it.
  const [kept, setKept] = useState("");

  const load = useCallback(
    () =>
      api
        .get("/harness/profiles")
        .then((data) => {
          setView(data as unknown as ProfilesView);
          setLoadError("");
        })
        .catch((exc) => setLoadError(exc instanceof Error && exc.message ? exc.message : "MIZAN could not be reached")),
    [api],
  );

  useEffect(() => {
    void load();
  }, [load]);

  // A save refused because the file became unreadable meanwhile: nothing was saved.
  const unreadable = (message: string) => {
    addToast({ type: "error", title: "Nothing was saved", description: message });
    setEditing(undefined);
    void load();
  };

  const replaceUnreadable = async () => {
    const ok = await confirmDialog({
      title: "Replace the unreadable profiles file?",
      description:
        "The server keeps the file as it is under a dated name in the data folder, then saves an empty list. " +
        "Runs keep using no profiles until you add them again.",
      confirmLabel: "Replace it",
      destructive: true,
    });
    if (!ok) return;
    setReplacing(true);
    try {
      const next = (await api.put("/harness/profiles", profilesBody([], { replaceUnreadable: true }))) as unknown as ProfilesView;
      setView(next);
      setKept(next.backup ?? "");
    } catch (exc) {
      addToast({
        type: "error",
        title: "The file was not replaced",
        description: exc instanceof Error && exc.message ? exc.message : "MIZAN could not be reached. Try again.",
      });
    } finally {
      setReplacing(false);
    }
  };

  const remove = async (index: number) => {
    if (!view) return;
    const name = view.profiles[index]?.name ?? "";
    const ok = await confirmDialog({
      title: `Remove ${name}?`,
      description: "The models it matches run with the next matching profile, or the server's settings.",
      confirmLabel: "Remove",
      destructive: true,
    });
    if (!ok) return;
    setRemoving(true);
    try {
      const profiles = withoutProfile(view.profiles, index);
      setView((await api.put("/harness/profiles", profilesBody(profiles))) as unknown as ProfilesView);
      addToast({ type: "success", title: `Removed ${name}` });
    } catch (exc) {
      const message = unreadableConflict(exc);
      if (message) {
        unreadable(message);
        return;
      }
      addToast({
        type: "error",
        title: `${name} was not removed`,
        description: exc instanceof Error ? exc.message : "MIZAN could not be reached. Try again.",
      });
    } finally {
      setRemoving(false);
    }
  };

  const locked = Boolean(view && !view.readable);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Harness profiles</CardTitle>
        <CardDescription>
          The harness each model runs with. A run takes the first profile whose pattern matches its model id, in
          this order; with none, the server's settings hold.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {loadError ? (
          <div role="alert" className="space-y-2 text-sm">
            <p>The profiles could not be loaded: {loadError}.</p>
            <Button variant="outline" size="sm" onClick={() => void load()}>
              Try again
            </Button>
          </div>
        ) : !view ? (
          <p className="text-sm text-muted-foreground" aria-live="polite">
            Loading profiles…
          </p>
        ) : (
          <>
            {locked && (
              <div role="alert" className="space-y-2 rounded-lg border border-destructive px-3 py-2 text-sm">
                <p>
                  The profiles file on the server could not be read ({view.error}), so runs use none. Fix
                  harness_profiles.json in the data folder and reload, or replace it here: the server keeps the
                  unreadable file as a dated backup.
                </p>
                <Button variant="outline" size="sm" disabled={replacing} onClick={() => void replaceUnreadable()}>
                  Replace the unreadable file (a backup is kept)
                </Button>
              </div>
            )}
            {kept && (
              <output className="block text-sm text-muted-foreground">
                The unreadable file was kept as <code className="text-xs">{kept}</code> in the data folder.
              </output>
            )}
            {view.profiles.length === 0 && !locked ? (
              <p className="text-sm text-muted-foreground">
                No profiles yet: every model runs with the server's harness settings. Add one to change them for the
                models its pattern matches.
              </p>
            ) : (
              <ol className="divide-y divide-border">
                {view.profiles.map((profile, index) => (
                  <li key={profile.name} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
                    <span className="font-medium">{profile.name}</span>
                    <code className="text-xs text-muted-foreground">{profile.match}</code>
                    <code className="text-xs text-muted-foreground" title={profile.digest}>
                      {shortDigest(profile.digest)}
                    </code>
                    <span className="ml-auto flex gap-2">
                      <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`Edit ${profile.name}`}
                        disabled={locked}
                        onClick={() => setEditing(index)}
                      >
                        Edit
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`Remove ${profile.name}`}
                        disabled={locked || removing}
                        onClick={() => void remove(index)}
                      >
                        Remove
                      </Button>
                    </span>
                  </li>
                ))}
              </ol>
            )}
            <Button size="sm" disabled={locked} onClick={() => setEditing(null)}>
              Add a profile
            </Button>
          </>
        )}
        {view && editing !== undefined && (
          <ProfileDialog
            api={api}
            view={view}
            index={editing}
            onClose={() => setEditing(undefined)}
            onSaved={(saved) => {
              setView(saved);
              setEditing(undefined);
            }}
            onUnreadable={unreadable}
          />
        )}
      </CardContent>
    </Card>
  );
}
