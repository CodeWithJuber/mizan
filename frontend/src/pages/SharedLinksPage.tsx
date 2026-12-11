/**
 * Library → Shared links (docs/sharing.md): every read-only link you made, with its
 * views and when it stops opening. Update a link's snapshot (the same link shows the
 * chat as it is now), change its expiry, or turn it off for good. "New link" shares a
 * chat you choose here; a chat's own menu and an answer's actions share from the chat.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link2, RefreshCw, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { ShareError, shareApi, type Share } from "../features/share/api";
import { EXPIRY_CHOICES, expiryDays, expiryWords, kindWords, viewsWords } from "../features/share/logic";
import { SHARES_KEY, ShareDialog } from "../features/share/ShareDialog";

const PAGE = 20;

interface ChatRow {
  session_id: string;
  title?: string | null;
  first_message?: string;
  last_message_at: string;
}

function when(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString(undefined, { dateStyle: "medium" });
}

/** Choose one of your chats to share (the newest first, or by words in it). */
function ChatPicker({ open, onOpenChange, onPick }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onPick: (chatId: string) => void;
}) {
  const [query, setQuery] = useState("");
  const q = query.trim();
  const chats = useQuery({
    queryKey: ["shares", "chats", q],
    enabled: open,
    queryFn: async (): Promise<ChatRow[]> => {
      const params = new URLSearchParams({ limit: "20", offset: "0" });
      if (q) params.set("q", q);
      const response = await authFetch(`${config.API_URL}/chat/sessions/list?${params}`);
      if (!response.ok) throw new Error(`Request failed (${response.status})`);
      const body = (await response.json()) as { sessions?: ChatRow[] };
      return body.sessions ?? [];
    },
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Choose a chat to share</DialogTitle>
          <DialogDescription>You will see what the link shows before it is made.</DialogDescription>
        </DialogHeader>
        <div className="relative">
          <label htmlFor="share-chat-search" className="sr-only">Find a chat by its words</label>
          <Search className="pointer-events-none absolute start-2 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input id="share-chat-search" className="ps-8" placeholder="Find a chat" value={query} onChange={(event) => setQuery(event.target.value)} />
        </div>
        <div className="max-h-72 overflow-y-auto">
          {chats.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Loading your chats…</p>}
          {chats.isError && (
            <p role="alert" className="text-sm text-muted-foreground">
              Your chats could not be loaded.{" "}
              <button type="button" className="underline" onClick={() => void chats.refetch()}>Try again</button>
            </p>
          )}
          {chats.data && chats.data.length === 0 && (
            <p className="text-sm text-muted-foreground">
              {q ? "No chat holds those words. Try other words." : "No chats yet. Start one, then share it from here or from its menu."}
            </p>
          )}
          <ul className="divide-y divide-border">
            {(chats.data ?? []).map((chat) => (
              <li key={chat.session_id}>
                <button
                  type="button"
                  className="flex w-full items-center gap-3 rounded-lg px-2 py-2 text-start text-sm hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                  onClick={() => onPick(chat.session_id)}
                >
                  <span dir="auto" className="min-w-0 flex-1 truncate font-medium">
                    {chat.title?.trim() || chat.first_message?.trim() || "New chat"}
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground">{when(chat.last_message_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function ShareRow({ share, onChanged }: { share: Share; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const run = async (work: () => Promise<unknown>, done: string, failed: string) => {
    setBusy(true);
    try {
      await work();
      addToast({ type: "success", title: done });
      onChanged();
    } catch (exc) {
      addToast({ type: "error", title: failed, description: exc instanceof Error ? exc.message : "Network error" });
    } finally {
      setBusy(false);
    }
  };
  const revoke = async () => {
    const ok = await confirmDialog({
      title: "Turn this link off?",
      description: "No one can open it again, and its snapshot is deleted. A new link can be made at any time.",
      confirmLabel: "Turn off",
      destructive: true,
    });
    if (!ok) return;
    setBusy(true);
    try {
      await shareApi.revoke(share.id);
      addToast({ type: "success", title: "Link turned off" });
    } catch (exc) {
      // A link is turned off before its receipt is written, so this refusal still means off.
      const off = exc instanceof ShareError && exc.code === "receipt_failed";
      addToast({
        type: off ? "warning" : "error",
        title: off ? "Link turned off" : "The link was not turned off",
        description: exc instanceof Error ? exc.message : "Network error",
      });
    } finally {
      setBusy(false);
      onChanged();
    }
  };
  return (
    <li className="space-y-2 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <p dir="auto" className="min-w-0 flex-1 truncate text-sm font-medium">{share.title}</p>
        <p className="text-xs text-muted-foreground">
          {kindWords(share.kind)} · {viewsWords(share.views)} · made {when(share.created)}
          {share.updated !== share.created ? ` · updated ${when(share.updated)}` : ""}
        </p>
      </div>
      <p className="text-xs text-muted-foreground">{expiryWords(share)}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant="outline"
          disabled={busy}
          onClick={() => void run(() => shareApi.update(share.id, { refresh: true }), "Snapshot updated", "The snapshot was not updated")}
        >
          <RefreshCw aria-hidden /> Update snapshot
        </Button>
        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          <span>New expiry</span>
          <select
            className="h-7 rounded-md border border-input bg-background px-2 text-xs text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            value=""
            disabled={busy}
            onChange={(event) => {
              const value = event.target.value;
              if (!value) return;
              void run(
                () => shareApi.update(share.id, { expires_in_days: expiryDays(value) }),
                "Expiry changed",
                "The expiry was not changed",
              );
            }}
          >
            <option value="">Choose…</option>
            {EXPIRY_CHOICES.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.days ? `${choice.label} from now` : "Never"}
              </option>
            ))}
          </select>
        </label>
        <Button size="sm" variant="destructive" disabled={busy} onClick={() => void revoke()}>
          Turn off
        </Button>
      </div>
    </li>
  );
}

export default function SharedLinksPage() {
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [picking, setPicking] = useState(false);
  const [chatId, setChatId] = useState("");
  const list = useQuery({
    queryKey: [...SHARES_KEY, "list", offset],
    queryFn: () => shareApi.list(PAGE, offset),
  });
  const shares = list.data?.shares ?? [];
  const total = list.data?.total ?? 0;
  const refresh = () => void queryClient.invalidateQueries({ queryKey: [...SHARES_KEY, "list"] });

  const newButton = (
    <Button onClick={() => setPicking(true)}>
      <Link2 aria-hidden /> New link
    </Button>
  );

  return (
    <div className="page-body space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="page-description max-w-2xl">
          Read-only links to a chat, an answer or a file. Anyone with a link can read its snapshot without signing in;
          later messages are not added until you update it. Turn a link off and it stops opening at once.
        </p>
        {shares.length > 0 && newButton}
      </div>

      <section aria-labelledby="shares-title" className="card space-y-2 p-3">
        <h2 id="shares-title" className="font-medium">Your links{list.data ? ` (${total})` : ""}</h2>
        {list.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Loading…</p>}
        {list.isError && (
          <p role="alert" className="text-sm text-muted-foreground">
            Your links could not be loaded: {list.error instanceof Error ? list.error.message : "network error"}.{" "}
            <button type="button" className="underline" onClick={() => void list.refetch()}>Try again</button>
          </p>
        )}
        {list.data && total === 0 && (
          <div className="flex flex-col items-start gap-3 py-4">
            <p className="text-sm text-muted-foreground">
              No shared links yet. Choose a chat to share, or use Share in a chat's menu.
            </p>
            {newButton}
          </div>
        )}
        {shares.length > 0 && (
          <ul className="divide-y divide-border">
            {shares.map((share) => <ShareRow key={share.id} share={share} onChanged={refresh} />)}
          </ul>
        )}
        {total > PAGE && (
          <nav aria-label="Pages of links" className="flex items-center justify-between gap-2 pt-2 text-xs text-muted-foreground">
            <Button size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</Button>
            <span>{offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
            <Button size="sm" variant="outline" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Older</Button>
          </nav>
        )}
      </section>

      <ChatPicker
        open={picking}
        onOpenChange={setPicking}
        onPick={(id) => {
          setPicking(false);
          setChatId(id);
        }}
      />
      <ShareDialog open={Boolean(chatId)} onOpenChange={(open) => !open && setChatId("")} target={{ chatId }} />
    </div>
  );
}
