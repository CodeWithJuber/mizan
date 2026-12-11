/**
 * Library → Files (/library/files): what the person's agents made in their chats
 * (artifacts, each with its versions) and the answers they saved as documents (Writing),
 * newest first. A file opens in a preview (text, Markdown, an image, a web page in a
 * sandboxed frame), downloads, and links back to the chat it came from while that chat
 * is still theirs. Every read goes through an owner-checked route.
 */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Download, FileText, FolderOpen, MessagesSquare, PenLine } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { ArtifactPreview } from "../components/ArtifactPreview";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { writingApi } from "../features/writing/api";
import { downloadName, type FileItem, type FilesPage as FilesPageBody, previewKind, typeWord } from "../features/files/logic";

const PAGE = 30;

interface ArtifactVersionRow {
  version: number;
  title: string;
  content: string;
  created_at: string;
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, { signal });
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return (await response.json()) as T;
}

function when(value?: string): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString();
}

function save(item: FileItem, content: string) {
  const image = previewKind(item) === "image" && /^data:image\/(png|jpeg|webp);base64,/.test(content);
  const href = image
    ? content
    : URL.createObjectURL(new Blob([content], {
      type: item.kind === "document" ? "text/markdown;charset=utf-8" : "text/plain;charset=utf-8",
    }));
  const anchor = document.createElement("a");
  anchor.href = href;
  anchor.download = downloadName(item, content);
  anchor.click();
  if (href.startsWith("blob:")) setTimeout(() => URL.revokeObjectURL(href), 1000);
}

function useFiles() {
  return useInfiniteQuery({
    queryKey: ["files"],
    initialPageParam: 0,
    queryFn: ({ pageParam, signal }) =>
      getJson<FilesPageBody>(`/files?limit=${PAGE}&offset=${pageParam}`, signal),
    getNextPageParam: (last) => last.next_offset ?? undefined,
  });
}

/** The selected file's text: an artifact's versions (oldest first) or a document's Markdown. */
function useFileContent(item: FileItem) {
  const artifact = useQuery({
    queryKey: ["files", "artifact", item.id],
    enabled: item.kind === "artifact",
    queryFn: ({ signal }) =>
      getJson<ArtifactVersionRow[]>(`/artifacts/${encodeURIComponent(item.id)}/versions`, signal),
  });
  const document = useQuery({
    queryKey: ["files", "document", item.id],
    enabled: item.kind === "document",
    queryFn: () => writingApi.get(item.id),
  });
  return item.kind === "artifact" ? artifact : document;
}

function Preview({ item }: { item: FileItem }) {
  const content = useFileContent(item);
  const [picked, setPicked] = useState<number | null>(null);
  const [view, setView] = useState<"preview" | "code">("preview");
  const kind = previewKind(item);
  const versions = item.kind === "artifact" && Array.isArray(content.data) ? (content.data as ArtifactVersionRow[]) : [];
  const shownVersion = versions.find((row) => row.version === picked) ?? versions[versions.length - 1];
  const text = item.kind === "artifact"
    ? shownVersion?.content
    : (content.data as { markdown?: string } | undefined)?.markdown;
  const hasSource = kind === "html" || kind === "markdown" || (kind === "code" && item.language === "svg");
  // On a phone the preview sits below the list: bring it into view when a file is chosen.
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    ref.current?.scrollIntoView?.({ block: "nearest" });
  }, []);

  return (
    <section ref={ref} aria-labelledby="file-preview-heading" className="min-w-0 space-y-3 rounded-xl border bg-card p-3 sm:p-4">
      <div className="space-y-0.5">
        <h3 id="file-preview-heading" className="truncate text-base font-semibold" dir="auto">{item.title}</h3>
        <p className="text-xs text-muted-foreground">
          {typeWord(item)}{item.version ? ` · version ${shownVersion?.version ?? item.version}` : ""} · {when(item.updated)}
        </p>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        {versions.length > 1 && (
          <div className="space-y-1">
            <Label htmlFor="file-version" className="text-xs text-muted-foreground">Version</Label>
            <select
              id="file-version"
              className="h-8 rounded-lg border bg-background px-2 text-sm focus-ring"
              value={shownVersion?.version ?? ""}
              onChange={(event) => setPicked(Number(event.target.value))}
            >
              {[...versions].reverse().map((row) => (
                <option key={row.version} value={row.version}>
                  Version {row.version} · {when(row.created_at)}
                </option>
              ))}
            </select>
          </div>
        )}
        {hasSource && (
          <fieldset className="flex gap-1">
            <legend className="sr-only">Show</legend>
            <Button size="sm" variant={view === "preview" ? "secondary" : "ghost"} aria-pressed={view === "preview"} onClick={() => setView("preview")}>
              Preview
            </Button>
            <Button size="sm" variant={view === "code" ? "secondary" : "ghost"} aria-pressed={view === "code"} onClick={() => setView("code")}>
              Source
            </Button>
          </fieldset>
        )}
        <div className="ml-auto flex flex-wrap gap-2">
          {item.chat_open && item.chat_id && (
            <Link to={`/chat/${encodeURIComponent(item.chat_id)}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
              <MessagesSquare aria-hidden /> Open the chat it came from
            </Link>
          )}
          {item.kind === "document" && (
            <Link to={`/library/writing/${encodeURIComponent(item.id)}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
              <PenLine aria-hidden /> Open in Writing
            </Link>
          )}
          <Button size="sm" disabled={text === undefined} onClick={() => text !== undefined && save(item, text)}>
            <Download aria-hidden /> Download
          </Button>
        </div>
      </div>
      {content.isLoading ? (
        <p className="text-sm text-muted-foreground">Loading the file…</p>
      ) : content.error || text === undefined ? (
        <p role="alert" className="text-sm text-destructive">
          This file could not be read. It may have been deleted with its chat; reload the list to check.
        </p>
      ) : (
        <div className="overflow-hidden rounded-xl border">
          <ArtifactPreview kind={kind} language={item.language ?? undefined} content={text} view={view} title={item.title} />
        </div>
      )}
    </section>
  );
}

export default function FilesPage() {
  const files = useFiles();
  const [selected, setSelected] = useState<string>("");
  const items = files.data?.pages.flatMap((page) => page.files) ?? [];
  const unavailable = files.data?.pages.some((page) => page.documents_unavailable);
  const key = (item: FileItem) => `${item.kind}:${item.id}`;
  const current = items.find((item) => key(item) === selected);

  return (
    <div className="page-body space-y-4">
      <p className="page-description max-w-2xl">
        What your agents made in chats, and the answers you saved as documents, newest first.
      </p>
      <div className="space-y-4">
        {unavailable && (
          <p className="text-sm text-muted-foreground">
            Your saved documents could not be read just now, so only what your agents made is listed. Reload to try again.
          </p>
        )}
        {files.isLoading ? (
          <p className="text-sm text-muted-foreground">Loading your files…</p>
        ) : files.error ? (
          <p role="alert" className="text-sm text-destructive">Could not load your files. Reload the page to try again.</p>
        ) : !items.length ? (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
            <FolderOpen className="size-5 shrink-0 text-brand" aria-hidden />
            <span className="min-w-0 flex-1">
              No files yet. Ask for a page, some code or an image in a chat, or keep an answer with “Save as document”.
            </span>
            <Link to="/chat" className={buttonVariants({ variant: "outline", size: "sm" })}>Open a chat</Link>
          </div>
        ) : (
          <div className="grid gap-4 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
            <div className="space-y-2">
              <ul aria-label="Your files" className="divide-y rounded-xl border bg-card">
                {items.map((item) => (
                  <li key={key(item)}>
                    <button
                      type="button"
                      aria-current={key(item) === selected ? "true" : undefined}
                      onClick={() => setSelected(key(item))}
                      className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-muted/60 focus-ring aria-[current=true]:bg-muted"
                    >
                      <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium" dir="auto">{item.title}</span>
                        <span className="block truncate text-xs text-muted-foreground">
                          {typeWord(item)}{item.version && item.version > 1 ? ` · ${item.version} versions` : ""} · {when(item.updated)}
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {files.hasNextPage && (
                <Button variant="outline" size="sm" disabled={files.isFetchingNextPage} onClick={() => void files.fetchNextPage()}>
                  {files.isFetchingNextPage ? "Loading…" : "Show more"}
                </Button>
              )}
            </div>
            {current ? (
              <Preview key={key(current)} item={current} />
            ) : (
              <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
                Choose a file to preview it, download it or open the chat it came from.
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
