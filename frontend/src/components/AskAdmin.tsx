/**
 * "Ask an admin": hand one held action, run or chat of yours to an administrator with a
 * note (POST /api/escalations). They see that one case only; the answer appears on the
 * Oversight page.
 */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { addToast } from "./Toast";

export type EscalationKind = "held" | "run" | "chat";

/** "Ask an admin" about one held action, run or chat of yours, with a note. */
export function AskAdmin({ kind, refId }: { kind: EscalationKind; refId: string }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [sent, setSent] = useState(false);
  const queryClient = useQueryClient();
  if (sent) return <span className="text-xs text-muted-foreground">Sent to an administrator</span>;
  if (!open) {
    return (
      <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>
        Ask an admin
      </Button>
    );
  }
  const send = async () => {
    try {
      const response = await authFetch(`${config.API_URL}/escalations`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind, ref: refId, note: note.trim() }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
      setSent(true);
      addToast({ type: "success", title: "Sent", description: "An administrator can now see this one case. Their answer appears under Oversight." });
      void queryClient.invalidateQueries({ queryKey: ["oversight", "escalations"] });
    } catch (error) {
      addToast({ type: "error", title: "Not sent", description: error instanceof Error ? error.message : undefined });
    }
  };
  return (
    <form className="flex w-full flex-wrap items-center gap-2"
      onSubmit={(event) => { event.preventDefault(); void send(); }}>
      <label className="sr-only" htmlFor={`ask-${refId}`}>Your question for an administrator</label>
      <input id={`ask-${refId}`} className="input min-w-0 flex-1 text-sm" maxLength={1000} value={note} autoFocus
        placeholder="Your question (they will see this case only)" onChange={(e) => setNote(e.target.value)} />
      <Button size="sm" type="submit">Send</Button>
      <Button size="sm" variant="ghost" type="button" onClick={() => setOpen(false)}>Cancel</Button>
    </form>
  );
}
