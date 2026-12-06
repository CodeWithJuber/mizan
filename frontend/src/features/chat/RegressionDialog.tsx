/** Admins: turn a failed answer into a regression task of the AGI test (Ibrah).
 * Mounted only while open, so every answer starts from an empty form. */
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";
import { apiErrorMessage } from "../../hooks/useApi";
import { addToast } from "../../components/Toast";
import { FAILURE_KINDS, regressionBody, ruleWords, type FailureKind } from "./regression";

export function RegressionDialog({
  sessionId,
  messageId,
  request,
  open,
  onOpenChange,
}: {
  sessionId: string;
  /** The failed answer's message id. */
  messageId: string;
  /** The request it answered: what the task will send again. */
  request: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [kind, setKind] = useState<FailureKind>("complaint");
  const [expected, setExpected] = useState("");
  const [sayAny, setSayAny] = useState("");
  const [sayNone, setSayNone] = useState("");
  const [reference, setReference] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const hasRule = Boolean(reference.trim() || ruleWords(sayAny).length || ruleWords(sayNone).length);
  const ready = expected.trim().length > 0 && hasRule && !saving;

  const submit = async () => {
    if (!ready) return;
    setSaving(true);
    setError("");
    try {
      const response = await authFetch(`${config.API_URL}/imtihan/ibrah`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(regressionBody({ sessionId, messageId, kind, expected, sayAny, sayNone, reference })),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(apiErrorMessage(body) || `The task was not added (HTTP ${response.status})`);
        return;
      }
      addToast({ type: "success", title: "Added to the regression suite", description: body?.task?.id });
      onOpenChange(false);
    } catch {
      setError("MIZAN could not be reached; the task was not added. Try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Add to regression suite</DialogTitle>
          <DialogDescription>
            The AGI test sends this request again in its Ibrah block and checks the answer by your rule.
          </DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <div className="max-h-24 overflow-y-auto rounded-lg border border-border bg-muted/50 px-3 py-2 text-sm whitespace-pre-wrap break-words" dir="auto">
            {request}
          </div>
          <fieldset className="space-y-1.5">
            <legend className="mb-1 text-xs font-medium text-muted-foreground">What went wrong</legend>
            <RadioGroup value={kind} onValueChange={(value) => setKind(value as FailureKind)} className="gap-1">
              {FAILURE_KINDS.map((entry) => (
                <div key={entry.kind} className="flex items-start gap-2 rounded-md p-1 hover:bg-muted/60">
                  <RadioGroupItem id={`regression-kind-${entry.kind}`} value={entry.kind} className="mt-0.5" />
                  <label htmlFor={`regression-kind-${entry.kind}`} className="min-w-0 cursor-pointer">
                    <span className="block text-sm">{entry.title}</span>
                    <span className="block text-xs text-muted-foreground">{entry.hint}</span>
                  </label>
                </div>
              ))}
            </RadioGroup>
          </fieldset>
          <div className="space-y-1.5">
            <Label htmlFor="regression-expected" className="text-xs text-muted-foreground">
              What it should have done
            </Label>
            <Textarea
              id="regression-expected"
              value={expected}
              maxLength={1000}
              onChange={(event) => setExpected(event.target.value)}
              placeholder="List its tools, the code sandbox first."
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="regression-any" className="text-xs text-muted-foreground">Should say one of</Label>
              <Input id="regression-any" value={sayAny} onChange={(event) => setSayAny(event.target.value)} placeholder="sandbox, code" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="regression-none" className="text-xs text-muted-foreground">Should not say</Label>
              <Input id="regression-none" value={sayNone} onChange={(event) => setSayNone(event.target.value)} placeholder="cannot run code" />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="regression-reference" className="text-xs text-muted-foreground">
              Or a Quran or hadith reference (then leave the words empty)
            </Label>
            <Input
              id="regression-reference"
              value={reference}
              maxLength={60}
              onChange={(event) => setReference(event.target.value)}
              placeholder="2:255 or bukhari 1"
            />
            <p className="text-xs text-muted-foreground">
              Quran and hadith text is never typed as an answer: the quote is checked against MIZAN's own source.
            </p>
          </div>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={!ready}>{saving ? "Adding…" : "Add task"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
