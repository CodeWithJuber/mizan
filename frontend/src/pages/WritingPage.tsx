/**
 * Writing (docs/writing.md): your documents, last changed first. Each opens in
 * the editor at /library/writing/<id>; a new one starts empty.
 */
import { PageTitle } from "../app/PageTitle";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FilePlus2, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { addToast } from "../components/Toast";
import { writingApi } from "../features/writing/api";

const PAGE = 50;

function when(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export default function WritingPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [creating, setCreating] = useState(false);
  const list = useQuery({
    queryKey: ["writing", "list", offset],
    queryFn: () => writingApi.list(PAGE, offset),
  });
  const documents = list.data?.documents ?? [];
  const total = list.data?.total ?? 0;

  const create = async () => {
    setCreating(true);
    try {
      const doc = await writingApi.create();
      void queryClient.invalidateQueries({ queryKey: ["writing", "list"] });
      navigate(`/library/writing/${doc.id}`);
    } catch (error) {
      addToast({ type: "error", title: "The document was not made", description: error instanceof Error ? error.message : "Network error" });
    } finally {
      setCreating(false);
    }
  };

  const newButton = (
    <Button onClick={() => void create()} disabled={creating}>
      <FilePlus2 aria-hidden /> {creating ? "Making it…" : "New document"}
    </Button>
  );

  return (
    <div className="page-body space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <PageTitle>Writing</PageTitle>
          <p className="page-description max-w-2xl">
            Your own documents in Markdown. Select a passage to ask MIZAN to rewrite, shorten, continue or explain it, or to find its sources; nothing changes until you accept it.
          </p>
        </div>
        {documents.length > 0 && newButton}
      </div>

      <section aria-labelledby="writing-title" className="card space-y-2 p-3">
        <h2 id="writing-title" className="font-medium">Your documents{list.data ? ` (${total})` : ""}</h2>
        {list.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Loading…</p>}
        {list.isError && (
          <p role="alert" className="text-sm text-muted-foreground">
            Your documents could not be loaded: {list.error instanceof Error ? list.error.message : "network error"}.{" "}
            <button type="button" className="underline" onClick={() => void list.refetch()}>Try again</button>
          </p>
        )}
        {list.data && total === 0 && (
          <div className="flex flex-col items-start gap-3 py-4">
            <p className="text-sm text-muted-foreground">
              No documents yet. Start one here, or keep a Deep research answer with “Save as document” under it in a chat.
            </p>
            {newButton}
          </div>
        )}
        {documents.length > 0 && (
          <ul className="divide-y divide-border">
            {documents.map((doc) => (
              <li key={doc.id}>
                <Link
                  to={`/library/writing/${doc.id}`}
                  className="flex items-center gap-3 rounded-lg px-2 py-2 text-sm hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                >
                  <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span dir="auto" className="min-w-0 flex-1 truncate font-medium">{doc.title}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">{when(doc.updated)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        {total > PAGE && (
          <nav aria-label="Pages of documents" className="flex items-center justify-between gap-2 pt-2 text-xs text-muted-foreground">
            <Button size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</Button>
            <span>{offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
            <Button size="sm" variant="outline" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Older</Button>
          </nav>
        )}
      </section>
    </div>
  );
}
