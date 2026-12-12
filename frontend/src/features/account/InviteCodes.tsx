/**
 * Invite codes for invite-only sign-up (administrators). Each code is shown once: the
 * server keeps only its SHA-256, and it works for one sign-up within its days.
 */
import { useState } from "react";
import { LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { makeInvite } from "./api";
import { accountErrorMessage } from "./logic";

export function InviteCodes() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [invite, setInvite] = useState<{ code: string; validDays: number } | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  const make = async () => {
    setBusy(true);
    setError(null);
    setCopied(null);
    try {
      setInvite(await makeInvite());
    } catch (failure) {
      setError(accountErrorMessage(failure, "No invite code was made. Try again."));
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    if (!invite) return;
    try {
      await navigator.clipboard.writeText(invite.code);
      setCopied("Copied.");
    } catch {
      setCopied("Copy did not work: select the code and copy it by hand.");
    }
  };

  return (
    <div className="max-w-xl space-y-4 rounded-xl border bg-card p-4">
      <div className="space-y-1">
        <h3 className="text-base font-semibold">Invite codes</h3>
        <p className="text-sm text-muted-foreground">
          Sign-up on this server needs an invite code. Make one for each person you invite; it is shown only here, once.
        </p>
      </div>
      <Button onClick={() => void make()} disabled={busy}>
        {busy && <LoaderCircle className="animate-spin" aria-hidden="true" />}
        Make an invite code
      </Button>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {invite && (
        <div className="space-y-1.5">
          <Label htmlFor="invite-code">New invite code</Label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <Input
              id="invite-code"
              readOnly
              value={invite.code}
              aria-describedby="invite-code-help"
              className="font-mono"
              onFocus={(event) => event.currentTarget.select()}
            />
            <Button variant="outline" onClick={() => void copy()}>Copy</Button>
          </div>
          <p id="invite-code-help" className="text-xs text-muted-foreground">
            Give it to one person. It works once, for {invite.validDays} days.
          </p>
          <output className="block text-xs text-muted-foreground empty:hidden">{copied}</output>
        </div>
      )}
    </div>
  );
}
