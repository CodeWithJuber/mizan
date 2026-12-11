/**
 * The approval card for an address MIZAN put together itself after a run read outside
 * text (backend/security/composed.py, docs/amanah.md#addresses-the-model-put-together).
 * The full address is shown as text, never as a link, so nothing here opens it.
 */
import { useState } from "react";
import { Globe, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { ApprovalDecision } from "../../components/AgentActivity";
import type { ApprovalRequest, ComposedAddress } from "../../utils/agentActivity";

export const COMPOSED_WORDS = {
  eyebrow: "MIZAN asks before it opens this address",
  title: "MIZAN wants to open an address it put together itself",
  why:
    "This exact address was not in your messages or in anything a tool returned in this chat. " +
    "An address can carry your data to the site that receives it.",
  once: "Allow once",
  always: (host: string) => `Always for ${host} in this chat`,
  deny: "Deny",
};

export const DATA_WORDS = {
  eyebrow: "MIZAN asks before it sends this",
  title: "MIZAN wants to send data to this address",
  why:
    "MIZAN has read outside text in this run, and a page or a file can plant a request that carries " +
    "your data out. So every request that sends something asks first, every time.",
  sent: "What would be sent",
};

export const COMMAND_WORDS = {
  eyebrow: "MIZAN asks before it runs this",
  title: "MIZAN wants to run a command it cannot show stays on this machine",
  why:
    "MIZAN has read outside text in this run. This is not a short read-only command MIZAN knows, or it is code, " +
    "and a host shell has no network limits of its own, so it asks every time.",
  sent: "The command",
};

/** What the card says once answered: one quiet line in the run's steps. */
export function composedOutcome(composed: ComposedAddress, decision: string): string {
  if (decision === "deny") return "declined";
  if (decision === "always") return `allowed for ${composed.host} in this chat`;
  if (decision === "expired") return "expired";
  return "allowed once";
}

export function ComposedAddressPrompt({
  approval,
  composed,
  onDecision,
  onStop,
}: {
  approval: ApprovalRequest;
  composed: ComposedAddress;
  onDecision?: (approvalId: string, decision: ApprovalDecision, reason?: string) => Promise<void> | void;
  onStop?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  if (approval.decision) {
    return (
      <li className="flex min-w-0 items-center gap-2 px-1.5 text-xs text-muted-foreground">
        <Globe className="size-3.5 shrink-0" aria-hidden />
        <span className="truncate">{composed.kind === "command" ? "Command on" : composed.kind === "data" ? "Data to" : "Address on"} {composed.host}</span>
        <span className="shrink-0">· {composedOutcome(composed, approval.decision)}</span>
      </li>
    );
  }
  const decide = async (decision: ApprovalDecision) => {
    if (!onDecision) return;
    setBusy(true);
    try {
      await onDecision(approval.approvalId, decision);
    } finally {
      setBusy(false);
    }
  };
  const addressId = `composed-${approval.approvalId}`;
  const sends = composed.kind === "data" || composed.kind === "command";
  const words = composed.kind === "command" ? COMMAND_WORDS : sends ? DATA_WORDS : COMPOSED_WORDS;
  return (
    <li>
      <div role="alert" className="rounded-lg border border-primary/60 bg-card p-3">
        <div className="flex items-start gap-2">
          <Globe className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden />
          <div className="min-w-0 flex-1">
            <p className="text-xs text-muted-foreground">{words.eyebrow}</p>
            <p className="mt-0.5 text-sm font-medium">{words.title}</p>
            <p id={addressId} className="sr-only">The address</p>
            <code
              aria-labelledby={addressId}
              className="mt-1.5 block max-h-32 overflow-auto whitespace-pre-wrap break-all rounded-md bg-muted px-2 py-1.5 font-mono text-xs text-foreground"
            >
              {composed.address}
            </code>
            {sends && (
              <>
                <p id={`${addressId}-data`} className="mt-1.5 text-xs text-muted-foreground">{(composed.kind === "command" ? COMMAND_WORDS : DATA_WORDS).sent}</p>
                <code
                  aria-labelledby={`${addressId}-data`}
                  className="mt-1 block max-h-40 overflow-auto whitespace-pre-wrap break-all rounded-md bg-muted px-2 py-1.5 font-mono text-xs text-foreground"
                >
                  {composed.data}
                </code>
              </>
            )}
            <p className="mt-1.5 text-xs text-muted-foreground">{words.why}</p>
            {onDecision && (
              <div className="mt-2.5 flex flex-wrap gap-2">
                <Button size="sm" disabled={busy} onClick={() => decide("allow")}>
                  {COMPOSED_WORDS.once}
                </Button>
                {!sends && (
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => decide("always")}>
                    {COMPOSED_WORDS.always(composed.host)}
                  </Button>
                )}
                <Button size="sm" variant="destructive" disabled={busy} onClick={() => decide("deny")}>
                  {COMPOSED_WORDS.deny}
                </Button>
                {onStop && (
                  <Button size="sm" variant="ghost" onClick={onStop}>
                    <Square className="size-3 fill-current" aria-hidden /> Stop the run
                  </Button>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </li>
  );
}
