/** The password rule as the person types. A guide only: the server decides. */
import { Check, Circle, Info } from "lucide-react";
import type { PasswordHint } from "./logic";

const STATE_WORDS: Record<PasswordHint["state"], string> = {
  met: "done",
  unmet: "not yet",
  server: "checked when you save",
};

export function PasswordRules({ id, hints }: { id: string; hints: PasswordHint[] }) {
  return (
    <ul id={id} aria-label="Password rules" className="space-y-1 text-xs text-muted-foreground">
      {hints.map((hint) => (
        <li key={hint.id} className="flex items-start gap-1.5">
          {hint.state === "met" ? (
            <Check className="mt-px size-3.5 shrink-0 text-success" aria-hidden="true" />
          ) : hint.state === "server" ? (
            <Info className="mt-px size-3.5 shrink-0" aria-hidden="true" />
          ) : (
            <Circle className="mt-px size-3.5 shrink-0" aria-hidden="true" />
          )}
          <span className={hint.state === "met" ? "text-foreground" : undefined}>
            {hint.text} <span className="text-muted-foreground">· {STATE_WORDS[hint.state]}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}
