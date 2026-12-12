/**
 * The composer's connectors button, beside "+": this chat's connector switches
 * with Add and Manage (ConnectorMenu.tsx), loaded when the panel first opens so
 * the chat page carries only the button.
 */
import { lazy, Suspense } from "react";
import { Plug } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

const ConnectorMenuPanel = lazy(() => import("./ConnectorMenu"));

/** chatId: the chat's id; null before its first message (nothing to save yet). */
export function ConnectorMenu({ chatId }: { chatId: string | null }) {
  return (
    <Popover>
      <PopoverTrigger
        render={<Button type="button" variant="ghost" size="icon" aria-label="Connectors for this chat" className="rounded-full text-muted-foreground" />}
      >
        <Plug aria-hidden />
      </PopoverTrigger>
      <PopoverContent side="top" align="start" aria-label="Connectors in this chat" className="w-80 max-w-[calc(100vw-2rem)] p-3">
        <Suspense fallback={<output className="block text-xs text-muted-foreground">Loading your connectors…</output>}>
          <ConnectorMenuPanel chatId={chatId} />
        </Suspense>
      </PopoverContent>
    </Popover>
  );
}
