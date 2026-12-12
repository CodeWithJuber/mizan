/**
 * Eight recovery codes, shown once (at sign-up and when the person makes a new set).
 * Going on needs "I saved them" ticked: the server keeps only their hashes.
 */
import { useEffect, useId, useRef, useState } from "react";
import { Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { recoveryCodesText } from "./logic";

interface Props {
  codes: string[];
  username?: string;
  /** A sentence above the codes, e.g. that the old set stopped working. */
  note?: string;
  doneLabel: string;
  onDone: () => void;
  /** The heading's element: a page title, or the dialog that already has one. */
  heading?: "h1" | "h2" | "none";
}

export function RecoveryCodes({ codes, username, note, doneLabel, onDone, heading = "h2" }: Props) {
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const savedId = useId();
  const listId = useId();

  // Read from the top: the codes replace what the person was looking at.
  useEffect(() => titleRef.current?.focus(), []);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(recoveryCodesText(codes, username));
      setCopied("yes");
    } catch {
      setCopied("no");
    }
  };

  const Title = heading === "none" ? null : heading;
  return (
    <div className="space-y-4">
      {Title && (
        <Title ref={titleRef} tabIndex={-1} className="text-xl font-semibold tracking-tight outline-none">
          Save your recovery codes
        </Title>
      )}
      {note && <p className="text-sm font-medium">{note}</p>}
      <p className="text-sm text-muted-foreground">
        If you forget your password, one of these codes lets you choose a new one. Each works once. They are shown only now:
        keep them somewhere safe, apart from this device.
      </p>
      <ol
        id={listId}
        aria-label="Recovery codes"
        className="grid grid-cols-2 gap-x-4 gap-y-1.5 rounded-lg border bg-muted/50 p-3 font-mono text-sm"
      >
        {codes.map((code) => (
          <li key={code} className="select-all">{code}</li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" variant="outline" onClick={() => void copy()} aria-controls={listId}>
          <Copy /> Copy codes
        </Button>
        <output className="text-sm text-muted-foreground">
          {copied === "yes" ? "Copied." : copied === "no" ? "Copy did not work: select the codes and copy them by hand." : ""}
        </output>
      </div>
      <label htmlFor={savedId} className="flex min-h-6 items-center gap-2 text-sm">
        <input
          id={savedId}
          type="checkbox"
          checked={saved}
          onChange={(event) => setSaved(event.target.checked)}
          className="size-4 accent-primary"
        />
        I saved them
      </label>
      <Button type="button" className="h-10 w-full" disabled={!saved} onClick={onDone}>
        {doneLabel}
      </Button>
    </div>
  );
}
