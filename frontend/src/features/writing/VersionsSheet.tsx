/**
 * Earlier texts of a document, newest first. Restoring one keeps the current
 * text as a version first, so a restore can itself be undone from here.
 */
import { useQuery } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { writingApi, type WritingVersion } from "./api";

function when(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function VersionsSheet({ docId, unsaved, onRestore, onClose }: {
  docId: string;
  /** The editor holds words the server does not have yet. */
  unsaved: boolean;
  onRestore: (version: WritingVersion) => Promise<void>;
  onClose: () => void;
}) {
  const query = useQuery({
    queryKey: ["writing", docId, "versions"],
    queryFn: () => writingApi.versions(docId),
    staleTime: 0,
  });
  const versions = query.data?.versions ?? [];

  const restore = async (version: WritingVersion) => {
    const confirmed = await confirmDialog({
      title: "Restore this version?",
      description: unsaved
        ? "Your words that are not saved yet are replaced. The text saved now is kept as a version first."
        : "The text you have now is kept as a version first, so you can come back to it.",
      confirmLabel: "Restore",
    });
    if (confirmed) await onRestore(version);
  };

  return (
    <Sheet open onOpenChange={(open) => !open && onClose()}>
      <SheetContent side="right" className="gap-0 overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-md">
        <SheetHeader className="border-b pr-12">
          <SheetTitle>Versions</SheetTitle>
          <SheetDescription>
            One earlier text is kept for every five minutes of writing, and before every restore; the last 50.
          </SheetDescription>
        </SheetHeader>
        <div className="space-y-2 p-4">
          {query.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Loading…</p>}
          {query.isError && (
            <p role="alert" className="text-sm text-muted-foreground">
              The versions could not be loaded: {query.error instanceof Error ? query.error.message : "network error"}.{" "}
              <button type="button" className="underline" onClick={() => void query.refetch()}>Try again</button>
            </p>
          )}
          {query.data && versions.length === 0 && (
            <p className="text-sm text-muted-foreground">No earlier versions yet. Keep writing: one is kept every five minutes.</p>
          )}
          <ul className="space-y-2">
            {versions.map((version) => (
              <li key={version.id} className="space-y-1 rounded-lg border border-border p-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium">{when(version.created)}</span>
                  <Button size="sm" variant="outline" onClick={() => void restore(version)} aria-label={`Restore the version of ${when(version.created)}`}>
                    <RotateCcw aria-hidden /> Restore
                  </Button>
                </div>
                <p dir="auto" className="line-clamp-2 break-words text-xs text-muted-foreground">
                  {version.preview || "(empty)"}
                </p>
                <p className="text-xs text-muted-foreground">{version.chars.toLocaleString()} characters</p>
              </li>
            ))}
          </ul>
        </div>
      </SheetContent>
    </Sheet>
  );
}
