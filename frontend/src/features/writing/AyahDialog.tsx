/**
 * Insert an ayah: MIZAN reads the reference and quotes the Arabic from its own
 * Quran source with the translation and where both came from. No model is asked.
 */
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { writingApi, WritingError } from "./api";

export function AyahDialog({ onInsert, onClose }: {
  onInsert: (markdown: string, reference: string) => void;
  onClose: () => void;
}) {
  const [ref, setRef] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (!ref.trim()) {
      setError("Write a surah and ayah, such as 2:255 or Al-Ikhlas 1-4");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const found = await writingApi.ayah(ref.trim());
      onInsert(found.markdown, found.reference);
      onClose();
    } catch (problem) {
      if (problem instanceof WritingError && problem.code === "not_a_reference") {
        setError(`MIZAN could not read a surah and ayah in “${ref.trim()}”. Write it like 2:255 or Al-Ikhlas 1-4.`);
      } else {
        setError(problem instanceof Error ? problem.message : "MIZAN could not be reached. Try again.");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Insert an ayah</DialogTitle>
          <DialogDescription>
            Quoted exactly from MIZAN's Quran source, with its reference and translation. No model writes it.
          </DialogDescription>
        </DialogHeader>
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor="writing-ayah-ref" className="text-xs text-muted-foreground">Surah and ayah</Label>
            <Input
              id="writing-ayah-ref"
              value={ref}
              autoFocus
              maxLength={200}
              placeholder="2:255, Al-Ikhlas 1-4, or 36:1 urdu"
              aria-invalid={Boolean(error)}
              aria-describedby={error ? "writing-ayah-error" : undefined}
              onChange={(event) => {
                setRef(event.target.value);
                setError("");
              }}
            />
            {error && <p id="writing-ayah-error" role="alert" className="text-xs text-destructive">{error}</p>}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={busy}>{busy ? "Reading…" : "Insert"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
