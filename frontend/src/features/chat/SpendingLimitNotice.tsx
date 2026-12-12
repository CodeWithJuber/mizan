/**
 * A run stopped by a spending limit: the server's words, and the way to see
 * what was spent. Not shown as an error in red: nothing broke, a limit held.
 */
import { Link } from "react-router-dom";
import type { ChatMessage } from "../../types";

export function SpendingLimitNotice({ error }: { error: NonNullable<ChatMessage["error"]> }) {
  return (
    <output className="mt-2 block break-words rounded-lg border bg-muted px-3 py-2 text-sm">
      <span className="block">{error.message}</span>
      <span className="mt-1 block">
        See what was used in{" "}
        <Link to="/settings/spending" className="font-medium text-brand underline-offset-4 hover:underline">
          Settings → Spending
        </Link>
        .
      </span>
    </output>
  );
}
