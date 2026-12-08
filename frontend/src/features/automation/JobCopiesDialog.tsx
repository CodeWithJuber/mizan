/** "Delete old copies" for a job that runs on a fresh copy of a project each time: lists
 * what goes and the newest copy that stays, then deletes on one destructive click. */
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { addToast } from "../../components/Toast";
import type { ApiClient } from "../../types";
import { copiesDeletedToast, oldCopies, type CopiesDeleted, type JobCopies, type JobCopy } from "./jobCopies";

function when(copy: JobCopy): string {
  if (!copy.created_at) return "";
  const date = new Date(copy.created_at);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString();
}

function CopyRow({ copy }: { copy: JobCopy }) {
  const made = when(copy);
  return (
    <li className="flex min-w-0 flex-col gap-0.5 py-1.5">
      <span className="truncate text-sm text-foreground">{copy.name || copy.id}</span>
      {made && <span className="text-2xs text-muted-foreground">Made {made}</span>}
    </li>
  );
}

export function JobCopiesDialog({
  api,
  job,
  onClose,
}: {
  api: ApiClient;
  job: { id: string; name: string };
  onClose: () => void;
}) {
  const [list, setList] = useState<JobCopies | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    setList(null);
    try {
      const data = await api.get(`/automation/jobs/${encodeURIComponent(job.id)}/copies`);
      setList({
        copies: Array.isArray(data.copies) ? (data.copies as JobCopy[]) : [],
        kept: typeof data.kept === "string" ? data.kept : null,
      });
    } catch (e) {
      setError((e as Error).message || "The server did not answer");
    }
  }, [api, job.id]);

  useEffect(() => {
    void load();
  }, [load]);

  const going = list ? oldCopies(list) : [];
  const kept = list?.copies.find((item) => item.id === list.kept) ?? null;

  const remove = async () => {
    setDeleting(true);
    try {
      const result = (await api.del(
        `/automation/jobs/${encodeURIComponent(job.id)}/copies`,
      )) as unknown as CopiesDeleted;
      addToast(copiesDeletedToast({
        deleted: result.deleted ?? [],
        kept: result.kept ?? null,
        busy: result.busy ?? [],
        failed: result.failed ?? [],
      }));
      onClose();
    } catch (e) {
      addToast({
        type: "error",
        title: "Old copies not deleted",
        description: `${(e as Error).message || "The server did not answer"}. Nothing was changed; try again.`,
      });
    } finally {
      setDeleting(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && !deleting && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Delete old copies · {job.name}</DialogTitle>
          <DialogDescription>
            Each run of this job worked on a new copy of its project. The newest copy is kept;
            the older ones and their checkpoints are deleted. A copy a run is working in is left.
          </DialogDescription>
        </DialogHeader>
        <div aria-live="polite" className="min-h-12">
          {error ? (
            <div className="space-y-2">
              <p className="text-sm text-destructive">Could not list the copies: {error}</p>
              <Button variant="outline" size="sm" onClick={() => void load()}>Try again</Button>
            </div>
          ) : !list ? (
            <p className="text-sm text-muted-foreground">Loading the copies…</p>
          ) : list.copies.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              This job has made no copies yet. They appear here after its runs.
            </p>
          ) : going.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              Only the newest copy is left: nothing to delete.
            </p>
          ) : (
            <div className="space-y-3">
              <section aria-labelledby="copies-going">
                <h3 id="copies-going" className="text-xs font-medium text-muted-foreground">
                  To delete ({going.length})
                </h3>
                <ul className="max-h-56 divide-y divide-border overflow-y-auto">
                  {going.map((item) => <CopyRow key={item.id} copy={item} />)}
                </ul>
              </section>
              {kept && (
                <section aria-labelledby="copies-kept">
                  <h3 id="copies-kept" className="text-xs font-medium text-muted-foreground">Kept</h3>
                  <ul><CopyRow copy={kept} /></ul>
                </section>
              )}
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" disabled={deleting} onClick={onClose}>Cancel</Button>
          <Button
            variant="destructive"
            disabled={deleting || going.length === 0}
            onClick={() => void remove()}
          >
            {deleting
              ? "Deleting…"
              : going.length
                ? `Delete ${going.length} old ${going.length === 1 ? "copy" : "copies"}`
                : "Delete old copies"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
