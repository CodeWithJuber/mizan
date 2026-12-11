/**
 * The chat's "+" menu for connectors: which of the person's connectors this
 * chat may use (all on until switched off), a search, and the ways to add and
 * manage connectors. The choice is saved per chat on the server
 * (GET/PUT /api/chat/{id}/connectors) and a tool of a switched-off connector
 * is refused in that chat.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { Plug, Plus, Settings2 } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Switch } from "@/components/ui/switch";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../app/auth";
import { matches } from "./catalogue";
import { STATUS_META } from "./logic";
import { Dot } from "./parts";
import type { ConnectorStatus } from "./types";

export const MANAGE_CONNECTORS = "/settings/connectors";
export const ADD_CONNECTORS = "/settings/connectors?add=1";

export interface ChatConnectorRow {
  id: string;
  name: string;
  transport: string;
  status: ConnectorStatus;
  enabled: boolean;
  usable: boolean;
  tools: number;
  on: boolean;
}

export interface ChatConnectors {
  readable: boolean;
  connectors: ChatConnectorRow[];
}

const STATUSES = Object.keys(STATUS_META) as ConnectorStatus[];

function normalizeRows(raw: Record<string, unknown>): ChatConnectors {
  const rows = Array.isArray(raw.connectors) ? raw.connectors : [];
  return {
    readable: raw.readable !== false,
    connectors: rows
      .filter((row): row is Record<string, unknown> => Boolean(row) && typeof row === "object")
      .map((row) => ({
        id: String(row.id ?? ""),
        name: String(row.name ?? "Connector"),
        transport: String(row.transport ?? ""),
        status: STATUSES.includes(row.status as ConnectorStatus) ? row.status as ConnectorStatus : "disconnected",
        enabled: row.enabled !== false,
        usable: row.usable === true,
        tools: typeof row.tools === "number" ? row.tools : 0,
        on: row.on === true,
      }))
      .filter((row) => row.id),
  };
}

/** The complete set to switch off after one switch changes (what PUT takes). */
export function offAfter(rows: ChatConnectorRow[], id: string, on: boolean): string[] {
  return rows.filter((row) => (row.id === id ? !on : !row.on)).map((row) => row.id);
}

function useChatConnectors(chatId: string | null) {
  const api = useApi();
  const { token } = useAuth();
  return useQuery({
    queryKey: ["chat-connectors", chatId],
    enabled: Boolean(token && chatId),
    staleTime: 10_000,
    queryFn: async () => normalizeRows(await api.get(`/chat/${encodeURIComponent(chatId ?? "")}/connectors?limit=100`)),
  });
}

interface PanelProps {
  /** The chat's id; null before its first message (nothing to save yet). */
  chatId: string | null;
}

export function ConnectorMenuPanel({ chatId }: PanelProps) {
  const api = useApi();
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
  const { data, isLoading, error, refetch } = useChatConnectors(chatId);
  const save = useMutation({
    mutationFn: async (off: string[]) =>
      normalizeRows(await api.put(`/chat/${encodeURIComponent(chatId ?? "")}/connectors`, { off })),
    onSuccess: (next) => queryClient.setQueryData(["chat-connectors", chatId], next),
  });
  const rows = data?.connectors ?? [];
  const shown = rows.filter((row) => matches(query, [row.name]));

  let body: React.ReactNode;
  if (!chatId) {
    body = <p className="text-xs text-muted-foreground">Send the first message, then choose which connectors this chat may use.</p>;
  } else if (isLoading) {
    body = <output className="block text-xs text-muted-foreground">Loading your connectors…</output>;
  } else if (error) {
    body = (
      <p className="text-xs text-destructive">
        Could not load your connectors: {error.message}{" "}
        <Button size="xs" variant="outline" onClick={() => void refetch()}>Try again</Button>
      </p>
    );
  } else if (!rows.length) {
    body = <p className="text-xs text-muted-foreground">You have no connectors yet.</p>;
  } else {
    body = (
      <>
        <Input aria-label="Search your connectors" placeholder="Search your connectors" value={query}
          onChange={(event) => setQuery(event.target.value)} className="h-8" />
        {!data?.readable && (
          <output className="block rounded-md border border-warning/40 bg-warning/10 px-2 py-1.5 text-xs text-foreground">
            Your earlier choices for this chat could not be read, so every connector is off here until you choose again.
          </output>
        )}
        {shown.length === 0 ? (
          <p className="text-xs text-muted-foreground">No connector matches “{query.trim()}”.</p>
        ) : (
          <ul className="max-h-64 space-y-1 overflow-y-auto" aria-label="Connectors in this chat">
            {shown.map((row) => {
              const meta = STATUS_META[row.status];
              const offEverywhere = !row.enabled;
              return (
                <li key={row.id} className="flex min-h-10 items-center gap-2 rounded-md px-1.5 py-1 hover:bg-muted/60">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{row.name}</p>
                    <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                      {offEverywhere ? "Off on the Connectors page" : (
                        <>
                          <Dot tone={meta.tone} /> {meta.label} · {row.tools} {row.tools === 1 ? "tool" : "tools"}
                        </>
                      )}
                    </p>
                  </div>
                  <Switch
                    aria-label={`Use ${row.name} in this chat`}
                    checked={row.on && !offEverywhere}
                    disabled={offEverywhere || save.isPending}
                    onCheckedChange={(on) => save.mutate(offAfter(rows, row.id, on))}
                  />
                </li>
              );
            })}
          </ul>
        )}
        {save.error && <p className="text-xs text-destructive" role="alert">Not saved: {save.error.message}</p>}
      </>
    );
  }

  return (
    <div className="space-y-2.5">
      <div>
        <p className="text-sm font-medium">Connectors in this chat</p>
        <p className="text-xs text-muted-foreground">MIZAN may use only the ones switched on here.</p>
      </div>
      {body}
      <div className="flex flex-wrap gap-2 border-t pt-2.5">
        <Link to={ADD_CONNECTORS} className={buttonVariants({ variant: "outline", size: "sm" })}>
          <Plus aria-hidden /> Add connectors
        </Link>
        <Link to={MANAGE_CONNECTORS} className={buttonVariants({ variant: "ghost", size: "sm" })}>
          <Settings2 aria-hidden /> Manage connectors
        </Link>
      </div>
    </div>
  );
}

/** The "+" button with the panel above it (for the chat's composer). */
export function ConnectorMenu({ chatId }: PanelProps) {
  return (
    <Popover>
      <PopoverTrigger render={<Button type="button" variant="ghost" size="icon-sm" aria-label="Connectors for this chat" />}>
        <Plug aria-hidden />
      </PopoverTrigger>
      <PopoverContent side="top" align="start" className="w-80 max-w-[calc(100vw-2rem)] p-3">
        <ConnectorMenuPanel chatId={chatId} />
      </PopoverContent>
    </Popover>
  );
}
