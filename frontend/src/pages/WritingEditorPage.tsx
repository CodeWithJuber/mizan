/**
 * Writing (docs/writing.md): one document in a TipTap editor, loaded with this
 * route only. Markdown in and out; autosaved 1.5 s after the last change with
 * the version it was read at, so a change made elsewhere is never overwritten
 * unasked. AI actions on a selection come back as a suggestion to accept or
 * reject; the server never changes the document by itself.
 */
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { EditorContent, useEditor, useEditorState, type Editor } from "@tiptap/react";
import { BubbleMenu } from "@tiptap/react/menus";
import { ArrowLeft, Download, History, MessageSquareText, Trash2 } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { addToast } from "../components/Toast";
import { QuotesDialog } from "../features/writing/QuotesDialog";
import { needsChoice, replaceWithSource, type AlteredQuote } from "../features/writing/quotes";
import { exportDocument, writingApi, WritingError, type ExportFormat, type WritingAction, type WritingDoc, type WritingVersion } from "../features/writing/api";
import { Autosave, statusWords, type SaveState } from "../features/writing/autosave";
import { AyahDialog } from "../features/writing/AyahDialog";
import { EditorToolbar } from "../features/writing/EditorToolbar";
import { writingExtensions } from "../features/writing/extensions";
import { SuggestionCard, type Pending } from "../features/writing/SuggestionCard";
import { ACTIONS, MAX_SELECTION, around, lengthProblem, proposal, selectionProblem } from "../features/writing/suggest";
import { VersionsSheet } from "../features/writing/VersionsSheet";

const EXTENSIONS = writingExtensions();

/** The selected passage as Markdown (its formatting kept), else as plain text. */
function passage(editor: Editor, from: number, to: number): string {
  const doc = editor.state.doc;
  try {
    const markdown = editor.markdown?.serialize(doc.cut(from, to).toJSON()) ?? "";
    if (markdown.trim()) return markdown.trim();
  } catch {
    // A slice the serializer cannot read: fall back to its words.
  }
  return doc.textBetween(from, to, "\n\n");
}

/** Where text goes "after the passage": in place of an empty paragraph, else after the block. */
function blockAfter(editor: Editor, pos: number): number | { from: number; to: number } {
  const $pos = editor.state.doc.resolve(pos);
  if ($pos.depth < 1) return pos;
  const block = $pos.node(1);
  if (block.isTextblock && block.content.size === 0) return { from: $pos.before(1), to: $pos.after(1) };
  return $pos.after(1);
}

function assistMessage(error: unknown): string {
  if (error instanceof WritingError) {
    if (error.code === "budget_exhausted") return `Your spending limit is reached: ${error.message}`;
    if (error.status === 429) return "Too many requests in a minute. Wait a moment, then ask again.";
    return error.message;
  }
  return "MIZAN could not be reached. Check the connection, then ask again.";
}

function SaveStatus({ state, onRetry }: { state: SaveState; onRetry: () => void }) {
  return (
    <div className="flex items-center gap-2 text-xs text-muted-foreground">
      <output aria-live="polite" className={state.status === "error" ? "text-destructive" : undefined}>{statusWords(state)}</output>
      {state.status === "error" && (
        <button type="button" className="underline underline-offset-2 hover:text-foreground" onClick={onRetry}>Try again</button>
      )}
    </div>
  );
}

function DocumentEditor({ doc }: { doc: WritingDoc }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [title, setTitle] = useState(doc.title);
  const titleRef = useRef(doc.title);
  const [save, setSave] = useState<SaveState>({ status: "saved" });
  const [autosave] = useState(
    () =>
      new Autosave(doc, {
        save: (draft, expected) => writingApi.save(doc.id, expected, draft),
        failure: (error) =>
          error instanceof WritingError && error.code === "edited_elsewhere"
            ? { conflict: true, message: error.message, updated: error.updated }
            : { conflict: false, message: error instanceof Error ? error.message : "the server could not be reached" },
        onState: setSave,
      }),
  );
  const deleted = useRef(false);
  const [pending, setPending] = useState<Pending | null>(null);
  // The bubble menu's shouldShow and Accept read it outside React's render.
  const pendingRef = useRef<Pending | null>(null);
  useEffect(() => {
    pendingRef.current = pending;
  }, [pending]);
  const request = useRef(0);
  const [panel, setPanel] = useState<"versions" | "ayah" | null>(null);

  const editor = useEditor({
    extensions: EXTENSIONS,
    content: doc.markdown,
    contentType: "markdown",
    textDirection: "auto",
    immediatelyRender: true,
    shouldRerenderOnTransaction: false,
    editorProps: {
      attributes: {
        class: "prose writing-prose max-w-none px-4 py-3 sm:px-6",
        role: "textbox",
        "aria-multiline": "true",
        "aria-label": "Document text",
      },
    },
    // What the editor writes back for the stored text is the starting point:
    // opening a document saves nothing until the person changes it.
    onCreate: ({ editor: created }) => autosave.rebase({ title: doc.title, markdown: created.getMarkdown(), updated: doc.updated }),
    onUpdate: ({ editor: changed }) => autosave.edit({ title: titleRef.current, markdown: changed.getMarkdown() }),
  });

  const selected = useEditorState({
    editor,
    selector: ({ editor: current }) => {
      const { from, to, empty } = current.state.selection;
      if (empty) return 0;
      // Positions count a little more than characters; read the words only when it may fit.
      return to - from > MAX_SELECTION * 2 ? to - from : current.state.doc.textBetween(from, to, "\n\n").trim().length;
    },
  });
  const problem = lengthProblem(selected);

  // Leaving the page sends what is not saved yet; closing the tab asks first.
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (["pending", "saving", "error", "conflict"].includes(autosave.current.status)) event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
      if (!deleted.current) void autosave.flush();
      autosave.dispose();
    };
  }, [autosave]);

  const replaceAll = (fresh: WritingDoc) => {
    editor.commands.setContent(fresh.markdown, { contentType: "markdown", emitUpdate: false });
    setTitle(fresh.title);
    titleRef.current = fresh.title;
    autosave.rebase({ title: fresh.title, markdown: editor.getMarkdown(), updated: fresh.updated });
  };

  const reload = async () => {
    try {
      replaceAll(await writingApi.get(doc.id));
      addToast({ type: "info", title: "Reloaded", description: "You see the newer text now." });
    } catch (error) {
      addToast({ type: "error", title: "The newer text could not be loaded", description: error instanceof Error ? error.message : "Network error" });
    }
  };

  const run = async (action: WritingAction) => {
    const { from, to, empty } = editor.state.selection;
    const selection = empty ? "" : passage(editor, from, to);
    const refused = selectionProblem(selection);
    if (refused) {
      addToast({ type: "info", title: refused });
      return;
    }
    const doc_ = editor.state.doc;
    const context = around(doc_.textBetween(0, from, "\n\n"), doc_.textBetween(to, doc_.content.size, "\n\n"));
    const mine = ++request.current;
    setPending({ action, from, to, selection });
    try {
      const result = await writingApi.assist(doc.id, { action, selection, ...context });
      if (request.current !== mine) return;
      setPending((current) => current && { ...current, result, proposal: proposal(action, selection, result.suggestion) });
    } catch (error) {
      if (request.current !== mine) return;
      setPending((current) => current && { ...current, error: assistMessage(error) });
    }
  };

  const accept = () => {
    const current = pendingRef.current;
    if (!current?.proposal || current.proposal.mode === "none") return;
    const { from, to, selection } = current;
    if (to > editor.state.doc.content.size || passage(editor, from, to) !== selection) {
      setPending({ ...current, result: undefined, proposal: undefined, error: "The passage changed since you asked. Select it again and ask again." });
      return;
    }
    const { mode, text } = current.proposal;
    const at = mode === "replace" ? { from, to } : blockAfter(editor, to);
    editor.chain().focus().insertContentAt(at, text, { contentType: "markdown" }).run();
    setPending(null);
  };

  const reject = () => {
    request.current += 1;
    setPending(null);
    editor.commands.focus();
  };

  const insertAyah = (markdown: string, reference: string) => {
    editor.chain().focus().insertContentAt(blockAfter(editor, editor.state.selection.to), markdown, { contentType: "markdown" }).run();
    addToast({ type: "success", title: `Inserted ${reference}`, description: "Quoted from MIZAN's Quran source." });
  };

  const restore = async (version: WritingVersion) => {
    await autosave.flush();
    try {
      replaceAll(await writingApi.restore(doc.id, version.id));
      void queryClient.invalidateQueries({ queryKey: ["writing", doc.id, "versions"] });
      // Show the restored text: the sheet covers the editor (all of it on a phone).
      setPanel(null);
      addToast({ type: "success", title: "Restored", description: "The text it replaced is kept as a version: Versions brings it back." });
    } catch (error) {
      addToast({ type: "error", title: "That version was not restored", description: error instanceof Error ? error.message : "Network error" });
    }
  };

  const [quotes, setQuotes] = useState<{ format: ExportFormat; altered: AlteredQuote[] } | null>(null);

  const download = async (format: ExportFormat, checked = false) => {
    await autosave.flush();
    try {
      if (!checked && (format === "docx" || format === "pdf")) {
        // Passages that differ from the source are shown first; the export keeps the person's words.
        const { altered, unchecked = [] } = await writingApi
          .quotes(doc.id)
          .catch(() => ({ altered: [] as AlteredQuote[], unchecked: [] as string[] }));
        if (unchecked.length) {
          // A quotation that could not be compared with the source is said, not skipped.
          addToast({ type: "info", title: "Some quotations were not checked", description: unchecked.join(" ") });
        }
        if (needsChoice(format, altered)) {
          setQuotes({ format, altered });
          return;
        }
      }
      await exportDocument(doc.id, format, titleRef.current);
    } catch (error) {
      addToast({ type: "error", title: "The export did not work", description: error instanceof Error ? error.message : "Network error" });
    }
  };

  const replaceQuote = (quote: AlteredQuote) => {
    editor.commands.setContent(replaceWithSource(editor.getMarkdown(), quote), { contentType: "markdown" });
    setQuotes((now) => (now ? { ...now, altered: now.altered.filter((other) => other !== quote) } : now));
  };

  const remove = async () => {
    const confirmed = await confirmDialog({
      title: `Delete “${titleRef.current || "Untitled"}”?`,
      description: "The document and its earlier versions are deleted. This cannot be undone.",
      destructive: true,
      confirmLabel: "Delete",
    });
    if (!confirmed) return;
    deleted.current = true;
    autosave.dispose();
    try {
      await writingApi.remove(doc.id);
      void queryClient.invalidateQueries({ queryKey: ["writing", "list"] });
      navigate("/library/writing");
    } catch (error) {
      deleted.current = false;
      addToast({ type: "error", title: "The document was not deleted", description: error instanceof Error ? error.message : "Network error" });
    }
  };

  const busy = Boolean(pending && !pending.result && !pending.error);
  return (
    <div className="page-body space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Link to="/library/writing" className={buttonVariants({ variant: "ghost", size: "sm" })}>
          <ArrowLeft aria-hidden /> All documents
        </Link>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <SaveStatus state={save} onRetry={() => void autosave.flush()} />
          <Button variant="outline" size="sm" onClick={() => setPanel("versions")}>
            <History aria-hidden /> Versions
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger render={<Button variant="outline" size="sm" />}>
              <Download aria-hidden /> Export
            </DropdownMenuTrigger>
            <DropdownMenuContent className="w-56">
              <DropdownMenuItem onClick={() => void download("md")}>Markdown (.md)</DropdownMenuItem>
              <DropdownMenuItem onClick={() => void download("html")}>Web page, cleaned (.html)</DropdownMenuItem>
              <DropdownMenuItem onClick={() => void download("docx")}>Word (.docx)</DropdownMenuItem>
              <DropdownMenuItem onClick={() => void download("pdf")}>PDF (.pdf)</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <Button variant="destructive" size="sm" onClick={() => void remove()}>
            <Trash2 aria-hidden /> Delete
          </Button>
        </div>
      </div>

      {save.status === "conflict" && (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-warning/40 bg-warning/8 p-3">
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium">Edited elsewhere: reload or keep yours</p>
            <p className="text-xs text-muted-foreground">
              This document was saved from another tab or device after you opened it. Your words are still here and not saved.
            </p>
          </div>
          <Button size="sm" variant="outline" onClick={() => void reload()}>Reload theirs</Button>
          <Button size="sm" onClick={() => void autosave.keepMine()}>Keep mine</Button>
        </div>
      )}

      <Input
        value={title}
        aria-label="Title"
        dir="auto"
        maxLength={200}
        placeholder="Untitled"
        className="h-auto border-0 px-1 text-xl font-semibold shadow-none focus-visible:ring-2 sm:text-2xl"
        onChange={(event) => {
          setTitle(event.target.value);
          titleRef.current = event.target.value;
          autosave.edit({ title: event.target.value, markdown: editor.getMarkdown() });
        }}
      />
      {doc.source && (
        <p className="flex items-center gap-1 text-xs text-muted-foreground">
          <MessageSquareText className="size-3.5" aria-hidden />
          Saved from <Link to={`/chat/${encodeURIComponent(doc.source.chat_id)}`} className="underline underline-offset-2 hover:text-foreground">a chat answer</Link>
        </p>
      )}

      <div className="rounded-xl border border-border bg-card">
        <EditorToolbar editor={editor} problem={problem} busy={busy} onAction={(action) => void run(action)} onAyah={() => setPanel("ayah")} />
        <div className="rounded-b-xl focus-within:ring-2 focus-within:ring-ring">
          <EditorContent editor={editor} />
        </div>
        <BubbleMenu editor={editor} shouldShow={({ from, to }) => from !== to && !pendingRef.current}>
          <fieldset aria-label="Ask MIZAN about the selection" className="m-0 flex min-w-0 flex-wrap gap-0.5 rounded-lg border border-border bg-popover p-1 shadow-md">
            {ACTIONS.map((item) => (
              <Button key={item.action} type="button" size="xs" variant="ghost" disabled={Boolean(problem) || busy} title={problem ?? item.hint} onClick={() => void run(item.action)}>
                {item.label}
              </Button>
            ))}
          </fieldset>
        </BubbleMenu>
      </div>

      {pending && <SuggestionCard pending={pending} onAccept={accept} onReject={reject} />}

      {panel === "versions" && (
        <VersionsSheet docId={doc.id} unsaved={save.status !== "saved"} onRestore={restore} onClose={() => setPanel(null)} />
      )}
      {quotes && (
        <QuotesDialog
          altered={quotes.altered}
          onReplace={replaceQuote}
          onClose={() => setQuotes(null)}
          onExport={() => {
            const format = quotes.format;
            setQuotes(null);
            void download(format, true);
          }}
        />
      )}
      {panel === "ayah" && <AyahDialog onInsert={insertAyah} onClose={() => setPanel(null)} />}
    </div>
  );
}

export default function WritingEditorPage() {
  const { docId = "" } = useParams();
  const query = useQuery({
    queryKey: ["writing", docId],
    queryFn: () => writingApi.get(docId),
    // The editor holds the text from here on: a refetch must not replace what is typed.
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
    retry: (count, error) => !(error instanceof WritingError && error.status < 500) && count < 2,
  });
  if (query.isLoading) return <p className="page-body text-sm text-muted-foreground" aria-live="polite">Loading…</p>;
  if (query.isError || !query.data) {
    const missing = query.error instanceof WritingError && query.error.status === 404;
    return (
      <div className="page-body space-y-3">
        <p role="alert" className="text-sm text-muted-foreground">
          {missing
            ? "There is no such document of yours. It may have been deleted."
            : `This document could not be loaded: ${query.error instanceof Error ? query.error.message : "network error"}.`}
        </p>
        <div className="flex gap-2">
          {!missing && <Button size="sm" variant="outline" onClick={() => void query.refetch()}>Try again</Button>}
          <Link to="/library/writing" className={buttonVariants({ variant: "outline", size: "sm" })}>All documents</Link>
        </div>
      </div>
    );
  }
  return <DocumentEditor key={docId} doc={query.data} />;
}
