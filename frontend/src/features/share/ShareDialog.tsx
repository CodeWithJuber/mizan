/**
 * Share by link (docs/sharing.md): shows the snapshot exactly as a reader will see
 * it, lets the person choose when the link stops opening, and makes it. The link is
 * shown once, here; the server keeps only a digest of its code.
 *
 * Opened from a chat's menu (the whole chat), under an answer (that answer and its
 * question) or from Library → Shared links (a chat chosen there).
 */
import { useId, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Link2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { addToast } from "../../components/Toast";
import { shareApi, type Made, type ShareTarget } from "./api";
import { EXPIRY_CHOICES, expiryDays, hiddenWords, kindWords, shareUrl, sizeWords } from "./logic";
import { SnapshotMessages } from "./SnapshotView";

export const SHARES_KEY = ["shares"] as const;

export function ShareDialog({
  open,
  onOpenChange,
  target,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  target: ShareTarget;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        {/* Inside the popup, so each opening starts fresh: no link from last time. */}
        <ShareBody target={target} onClose={() => onOpenChange(false)} />
      </DialogContent>
    </Dialog>
  );
}

function ShareBody({ target, onClose }: { target: ShareTarget; onClose: () => void }) {
  const queryClient = useQueryClient();
  const expiryLabel = useId();
  const linkLabel = useId();
  const [expiry, setExpiry] = useState("7");
  const [made, setMade] = useState<Made | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const kind = target.fileId ? "file" : target.messageId ? "message" : "chat";

  const preview = useQuery({
    queryKey: [...SHARES_KEY, "preview", target.chatId, target.messageId ?? "", target.fileId ?? ""],
    queryFn: () => shareApi.preview(target),
    enabled: Boolean(target.chatId) && !made,
    staleTime: 0,
    retry: false,
  });

  const create = async () => {
    setCreating(true);
    setError("");
    try {
      const result = await shareApi.create(target, expiryDays(expiry));
      setMade(result);
      void queryClient.invalidateQueries({ queryKey: [...SHARES_KEY, "list"] });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "The link was not made; try again.");
    } finally {
      setCreating(false);
    }
  };

  const link = made ? shareUrl(window.location.origin, made.code) : "";
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      addToast({ type: "success", title: "Link copied" });
    } catch {
      addToast({ type: "error", title: "The link was not copied", description: "Select it and copy it yourself." });
    }
  };

  const view = preview.data;
  return (
    <>
      <DialogHeader>
        <DialogTitle>Share {kind === "chat" ? "this chat" : kind === "message" ? "this answer" : "this file"} by link</DialogTitle>
        <DialogDescription>
          Anyone who has the link can read this snapshot without signing in. Messages you send later are not
          added; you can update the snapshot or turn the link off at any time in Library → Shared links.
        </DialogDescription>
      </DialogHeader>

      {!made ? (
        <>
          <section aria-label="What the link shows" className="max-h-72 overflow-y-auto rounded-lg border border-border p-3">
            {preview.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Preparing the snapshot…</p>}
            {preview.isError && (
              <p role="alert" className="text-sm text-muted-foreground">
                {preview.error instanceof Error ? preview.error.message : "The snapshot could not be prepared"}.{" "}
                <button type="button" className="underline" onClick={() => void preview.refetch()}>Try again</button>
              </p>
            )}
            {view && (
              <div className="space-y-2">
                <p className="text-xs text-muted-foreground">
                  {kindWords(view.kind)}: <span dir="auto" className="font-medium text-foreground">{view.title}</span>
                </p>
                {view.file ? (
                  <p className="text-sm">
                    <span dir="auto" className="font-medium">{view.file.name}</span>{" "}
                    <span className="text-muted-foreground">({sizeWords(view.file.size)}, downloaded as a file)</span>
                  </p>
                ) : (
                  <SnapshotMessages view={view} />
                )}
              </div>
            )}
          </section>
          {view && hiddenWords(view.hidden) && (
            <p className="text-sm text-muted-foreground">{hiddenWords(view.hidden)}</p>
          )}

          <div className="space-y-2">
            <p id={expiryLabel} className="text-sm font-medium">The link stops opening after</p>
            <RadioGroup
              aria-labelledby={expiryLabel}
              value={expiry}
              onValueChange={(value) => setExpiry(String(value))}
              className="flex flex-wrap gap-x-4 gap-y-2"
            >
              {EXPIRY_CHOICES.map((choice) => (
                <label key={choice.value} className="flex min-h-6 cursor-pointer items-center gap-2 text-sm">
                  <RadioGroupItem value={choice.value} />
                  {choice.label}
                </label>
              ))}
            </RadioGroup>
          </div>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button variant="outline" onClick={onClose}>Cancel</Button>
            <Button onClick={() => void create()} disabled={creating || !view}>
              <Link2 aria-hidden /> {creating ? "Making the link…" : "Create link"}
            </Button>
          </DialogFooter>
        </>
      ) : (
        <>
          <div className="space-y-2">
            <label htmlFor={linkLabel} className="text-sm font-medium">Your link</label>
            <div className="flex gap-2">
              <Input id={linkLabel} readOnly value={link} onFocus={(event) => event.currentTarget.select()} />
              <Button onClick={() => void copy()}>
                <Copy aria-hidden /> Copy
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">
              This link is shown only now: MIZAN keeps a fingerprint of it, not the link. If you lose it, turn it
              off and make a new one.
            </p>
          </div>
          <DialogFooter showCloseButton />
        </>
      )}
    </>
  );
}
