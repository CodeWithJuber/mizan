/**
 * Settings → Saved prompts (docs/my-knowledge.md): a prompt you use often, kept under a
 * name and used by typing /name in the composer. A prompt may ask for values written
 * {{like this}}; each is filled in once, as typed. "Use in a new chat" puts the words in
 * a new chat's composer and sends nothing.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquarePlus, Pencil, Plus, Trash2 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { addToast } from "../components/Toast";
import { promptsApi, type SavedPrompt } from "../features/context/api";
import { PROMPTS_KEY } from "../features/context/useSavedPrompts";
import { useChatActions } from "../features/chat/ChatProvider";

const PAGE = 50;
const message = (exc: unknown) => (exc instanceof Error ? exc.message : "Network error");

function EditDialog({ open, existing, onOpenChange, onSaved }: {
  open: boolean;
  existing: SavedPrompt | null;
  onOpenChange: (open: boolean) => void;
  onSaved: (name: string) => void;
}) {
  const [name, setName] = useState(existing?.name ?? "");
  const [text, setText] = useState(existing?.text ?? "");
  const [problem, setProblem] = useState("");
  const [saving, setSaving] = useState(false);
  const save = async () => {
    setSaving(true);
    setProblem("");
    try {
      const saved = existing
        ? await promptsApi.update(existing.id, { name, text })
        : await promptsApi.create(name, text);
      onSaved(saved.name);
    } catch (exc) {
      setProblem(message(exc));
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{existing ? "Change prompt" : "New prompt"}</DialogTitle>
          <DialogDescription>
            Type /name in a chat to use it. Write {"{{value}}"} where something changes each time.
          </DialogDescription>
        </DialogHeader>
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          <div className="space-y-1">
            <label htmlFor="prompt-name" className="text-sm font-medium">Name</label>
            <div className="flex items-center gap-1">
              <span aria-hidden className="text-muted-foreground">/</span>
              <Input
                id="prompt-name"
                value={name}
                maxLength={48}
                autoComplete="off"
                placeholder="weekly-report"
                aria-describedby="prompt-name-hint"
                onChange={(event) => setName(event.target.value.toLowerCase())}
              />
            </div>
            <p id="prompt-name-hint" className="text-xs text-muted-foreground">
              Small letters, digits and hyphens.
            </p>
          </div>
          <div className="space-y-1">
            <label htmlFor="prompt-text" className="text-sm font-medium">Prompt</label>
            <Textarea
              id="prompt-text"
              dir="auto"
              rows={6}
              value={text}
              maxLength={8000}
              placeholder="Summarise {{week}} for {{team}} in five bullet points."
              onChange={(event) => setText(event.target.value)}
            />
          </div>
          {problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={saving || !name.trim() || !text.trim()}>
              {saving ? "Saving…" : "Save prompt"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function FillDialog({ prompt, onClose, onFilled }: {
  prompt: SavedPrompt | null;
  onClose: () => void;
  onFilled: (text: string) => void;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  if (!prompt) return null;
  const go = async () => {
    setBusy(true);
    setProblem("");
    try {
      onFilled((await promptsApi.fill(prompt.id, values)).text);
    } catch (exc) {
      setProblem(message(exc));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>/{prompt.name}</DialogTitle>
          <DialogDescription>Fill in each value; the words go into a new chat for you to read first.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void go();
          }}
        >
          {prompt.variables.map((variable) => (
            <div key={variable} className="space-y-1">
              <label htmlFor={`fill-${variable}`} className="text-sm font-medium">{variable}</label>
              <Input
                id={`fill-${variable}`}
                dir="auto"
                value={values[variable] ?? ""}
                onChange={(event) => setValues((current) => ({ ...current, [variable]: event.target.value }))}
              />
            </div>
          ))}
          {problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy}>{busy ? "Filling…" : "Use in a new chat"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function SavedPromptsPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { startNewSession, setInput } = useChatActions();
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<SavedPrompt | "new" | null>(null);
  const [filling, setFilling] = useState<SavedPrompt | null>(null);
  const list = useQuery({
    queryKey: [...PROMPTS_KEY, "list", offset],
    queryFn: () => promptsApi.list(PAGE, offset),
  });
  const prompts = list.data?.prompts ?? [];
  const total = list.data?.total ?? 0;
  const refresh = () => void queryClient.invalidateQueries({ queryKey: PROMPTS_KEY });

  const openInNewChat = (text: string) => {
    startNewSession();
    setInput(text);
    navigate("/chat");
  };

  const remove = async (item: SavedPrompt) => {
    const ok = await confirmDialog({
      title: `Delete /${item.name}?`,
      description: "The prompt is removed from your list. Chats where you used it keep their words.",
      confirmLabel: "Delete",
      destructive: true,
    });
    if (!ok) return;
    try {
      await promptsApi.remove(item.id);
      addToast({ type: "success", title: `/${item.name} deleted` });
    } catch (exc) {
      addToast({ type: "error", title: `/${item.name} was not deleted`, description: message(exc) });
    } finally {
      refresh();
    }
  };

  const newButton = (
    <Button onClick={() => setEditing("new")}>
      <Plus aria-hidden /> New prompt
    </Button>
  );

  return (
    <div className="page-body max-w-3xl space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="page-description max-w-xl">
          Keep a prompt you use often under a name, then type <code className="font-mono">/name</code> in a chat to use
          it. Never put a password or key in one: MIZAN refuses it.
        </p>
        {prompts.length > 0 && newButton}
      </div>

      <section aria-labelledby="prompts-title" className="card space-y-2 p-3">
        <h2 id="prompts-title" className="font-medium">Your prompts{list.data ? ` (${total})` : ""}</h2>
        {list.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Loading…</p>}
        {list.isError && (
          <p role="alert" className="text-sm text-muted-foreground">
            Your prompts could not be loaded: {message(list.error)}.{" "}
            <button type="button" className="underline" onClick={() => void list.refetch()}>Try again</button>
          </p>
        )}
        {list.data && total === 0 && (
          <div className="flex flex-col items-start gap-3 py-4">
            <p className="text-sm text-muted-foreground">
              No saved prompts yet. Save the one you keep retyping, for example a weekly report.
            </p>
            {newButton}
          </div>
        )}
        {prompts.length > 0 && (
          <ul className="divide-y divide-border">
            {prompts.map((item) => (
              <li key={item.id} className="space-y-2 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="min-w-0 flex-1 truncate font-mono text-sm font-medium">/{item.name}</p>
                  <div className="flex shrink-0 items-center gap-1">
                    <Button
                      size="sm"
                      variant="outline"
                      aria-label={`Use in a new chat: /${item.name}`}
                      onClick={() => (item.variables.length ? setFilling(item) : openInNewChat(item.text))}
                    >
                      <MessageSquarePlus aria-hidden /> Use in a new chat
                    </Button>
                    <Button size="icon-sm" variant="ghost" aria-label={`Change /${item.name}`} title="Change" onClick={() => setEditing(item)}>
                      <Pencil aria-hidden />
                    </Button>
                    <Button size="icon-sm" variant="ghost" aria-label={`Delete /${item.name}`} title="Delete" onClick={() => void remove(item)}>
                      <Trash2 aria-hidden />
                    </Button>
                  </div>
                </div>
                <p dir="auto" className="line-clamp-2 text-sm text-muted-foreground">{item.text}</p>
                {item.variables.length > 0 && (
                  <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    Asks for
                    {item.variables.map((variable) => (
                      <span key={variable} className="rounded-md border border-border px-1.5 py-0.5 font-mono">{variable}</span>
                    ))}
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
        {total > PAGE && (
          <nav aria-label="Pages of prompts" className="flex items-center justify-between gap-2 pt-2 text-xs text-muted-foreground">
            <Button size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Earlier</Button>
            <span>{offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
            <Button size="sm" variant="outline" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Later</Button>
          </nav>
        )}
      </section>

      {editing && (
        <EditDialog
          key={editing === "new" ? "new" : editing.id}
          open
          existing={editing === "new" ? null : editing}
          onOpenChange={(open) => !open && setEditing(null)}
          onSaved={(name) => {
            setEditing(null);
            addToast({ type: "success", title: `/${name} saved` });
            refresh();
          }}
        />
      )}
      <FillDialog
        key={filling?.id ?? "none"}
        prompt={filling}
        onClose={() => setFilling(null)}
        onFilled={(text) => {
          setFilling(null);
          openInNewChat(text);
        }}
      />
    </div>
  );
}
