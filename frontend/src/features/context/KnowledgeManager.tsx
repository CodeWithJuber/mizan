/**
 * Files you gave MIZAN once (docs/my-knowledge.md): used in every chat (`me`), with one
 * agent (`agent:<id>`) or on one project (`project:<id>`). With a `scope` it manages that
 * scope's files and uploads into it (the agent dialog's picker and a project's tab);
 * with none it lists all of yours. A file's text is read and never run; what the model
 * is shown from it is fenced as data and cited under the answer.
 */
import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, RefreshCw, Trash2, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { addToast } from "../../components/Toast";
import { ContextError, knowledgeApi, type KnowledgeFile } from "./api";
import { scopeWords, sizeWords, usageWords, whenWords } from "./words";

const PAGE = 20;
export const KNOWLEDGE_KEY = ["my-knowledge"] as const;
const ACCEPT = ".pdf,.docx,.md,.markdown,.txt,.csv,.tsv,text/plain,text/markdown,text/csv,application/pdf";

interface Props {
  /** A scope to manage; null lists everything and uploads for every chat. */
  scope: string | null;
  /** Names for `agent:<id>` / `project:<id>` scopes, to say them in words. */
  names?: Record<string, string>;
  /** What the files are for, in a sentence above the list. */
  intro?: string;
  /** Inside a card or section of its own: no card, and the heading is for screen readers. */
  bare?: boolean;
}

function message(exc: unknown): string {
  return exc instanceof ContextError || exc instanceof Error ? exc.message : "Network error";
}

function Row({ item, names, busy, onRead, onRemove }: {
  item: KnowledgeFile;
  names?: Record<string, string>;
  busy: boolean;
  onRead: () => void;
  onRemove: () => void;
}) {
  return (
    <li className="space-y-1 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        <p dir="auto" className="min-w-0 flex-1 truncate text-sm font-medium">{item.name}</p>
        <div className="flex shrink-0 items-center gap-1">
          <Button size="icon-sm" variant="ghost" disabled={busy} aria-label={`Read ${item.name} again`} title="Read it again" onClick={onRead}>
            <RefreshCw aria-hidden />
          </Button>
          <Button size="icon-sm" variant="ghost" disabled={busy} aria-label={`Remove ${item.name}`} title="Remove" onClick={onRemove}>
            <Trash2 aria-hidden />
          </Button>
        </div>
      </div>
      <p className="ps-7 text-xs text-muted-foreground">
        {scopeWords(item.scope, names)} · {item.kind} · {sizeWords(item.size)} · {item.chunks} passages
        {whenWords(item.created) ? ` · added ${whenWords(item.created)}` : ""}
      </p>
      {item.truncated && (
        <p className="ps-7 text-xs text-muted-foreground">This file is long: only its first part is kept.</p>
      )}
      {item.status === "failed" && item.error && (
        <p className="ps-7 text-xs text-destructive">{item.error}</p>
      )}
    </li>
  );
}

export function KnowledgeManager({ scope, names, intro, bare = false }: Props) {
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const list = useQuery({
    queryKey: [...KNOWLEDGE_KEY, scope ?? "all", offset],
    queryFn: () => knowledgeApi.list(scope, PAGE, offset),
  });
  const files = list.data?.files ?? [];
  const total = list.data?.total ?? 0;
  const refresh = () => void queryClient.invalidateQueries({ queryKey: KNOWLEDGE_KEY });

  const add = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setRefusal("");
    try {
      const made = await knowledgeApi.upload(file, scope ?? "me");
      addToast({
        type: "success",
        title: made.duplicate ? `${file.name} was already here` : `${file.name} added`,
      });
      setOffset(0);
      refresh();
    } catch (exc) {
      setRefusal(message(exc));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  const read = async (item: KnowledgeFile) => {
    setBusy(true);
    try {
      await knowledgeApi.reindex(item.id);
      addToast({ type: "success", title: `${item.name} read again` });
    } catch (exc) {
      addToast({ type: "error", title: `${item.name} could not be read`, description: message(exc) });
    } finally {
      setBusy(false);
      refresh();
    }
  };

  const remove = async (item: KnowledgeFile) => {
    const ok = await confirmDialog({
      title: `Remove ${item.name}?`,
      description: "Its text and passages are erased and MIZAN stops using it. Answers already given keep what they cited.",
      confirmLabel: "Remove",
      destructive: true,
    });
    if (!ok) return;
    setBusy(true);
    try {
      await knowledgeApi.remove(item.id);
      addToast({ type: "success", title: `${item.name} removed` });
    } catch (exc) {
      addToast({ type: "error", title: `${item.name} was not removed`, description: message(exc) });
    } finally {
      setBusy(false);
      refresh();
    }
  };

  return (
    <section aria-labelledby="my-knowledge-title" className={bare ? "space-y-3" : "card space-y-3 p-3"}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h2 id="my-knowledge-title" className={bare ? "sr-only" : "font-medium"}>Your files{list.data ? ` (${total})` : ""}</h2>
          <p className="text-xs text-muted-foreground">
            {intro ??
              "PDF, Word, Markdown, CSV and text files. MIZAN reads them once, keeps the passages private to you and cites the ones it uses."}
          </p>
        </div>
        <div>
          <input
            ref={input}
            id="my-knowledge-file"
            type="file"
            accept={ACCEPT}
            className="sr-only"
            tabIndex={-1}
            aria-label="Add a file"
            disabled={busy}
            onChange={(event) => void add(event.target.files?.[0])}
          />
          <Button disabled={busy} onClick={() => input.current?.click()}>
            <Upload aria-hidden /> {busy ? "Working…" : "Add a file"}
          </Button>
        </div>
      </div>

      {refusal && (
        <p role="alert" className="text-sm text-destructive">{refusal}</p>
      )}
      {list.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Loading your files…</p>}
      {list.isError && (
        <p role="alert" className="text-sm text-muted-foreground">
          Your files could not be loaded: {message(list.error)}.{" "}
          <button type="button" className="underline" onClick={() => void list.refetch()}>Try again</button>
        </p>
      )}
      {list.data && total === 0 && (
        <p className="py-3 text-sm text-muted-foreground">
          No files yet. Add one, and MIZAN will use it when your question is about what is in it.
        </p>
      )}
      {files.length > 0 && (
        <ul className="divide-y divide-border">
          {files.map((item) => (
            <Row
              key={item.id}
              item={item}
              names={names}
              busy={busy}
              onRead={() => void read(item)}
              onRemove={() => void remove(item)}
            />
          ))}
        </ul>
      )}
      {total > PAGE && (
        <nav aria-label="Pages of files" className="flex items-center justify-between gap-2 pt-1 text-xs text-muted-foreground">
          <Button size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</Button>
          <span>{offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
          <Button size="sm" variant="outline" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Older</Button>
        </nav>
      )}
      {list.data && <p className="text-xs text-muted-foreground">{usageWords(list.data.usage)}</p>}
    </section>
  );
}
