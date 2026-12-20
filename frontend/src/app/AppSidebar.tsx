/**
 * The sidebar: a new chat, the seven places, the person's chats (searchable,
 * grouped by date) and their account. On a phone it is a drawer.
 */
import { useDeferredValue, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  CircleDot, Ellipsis, Hand, LogOut, Monitor, Moon, PencilLine, Settings, SquarePen, Sun, Trash2, X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel,
  DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader,
  SidebarInput, SidebarMenu, SidebarMenuAction, SidebarMenuButton, SidebarMenuItem, SidebarMenuSkeleton,
  SidebarRail, SidebarTrigger, useSidebar,
} from "@/components/ui/sidebar";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { confirmDialog } from "../components/ui/confirm";
import { useTheme, type ThemeMode } from "../hooks/useTheme";
import { signOut, useMe } from "./auth";
import { connectionWords, useSocketStatus } from "../realtime/socket";
import { useChatActions } from "../features/chat/ChatProvider";
import { useChatSummary } from "../features/chat/liveStore";
import { chatTitle, groupChats, useChatSessions, type ChatSessionRow } from "../features/chat/sessions";
import { RenameDialog } from "../features/chat/RenameDialog";
import { chatMarker, type LiveState, statusWord, useLiveRuns } from "../features/code/sessions";
import { SidebarPlaces } from "./SidebarPlaces";

const DOT = { success: "bg-success", warning: "bg-warning", destructive: "bg-destructive" } as const;

/** A chat's live run in words, with a still icon (status never pulses). */
function RunMarker({ status }: { status: LiveState }) {
  const Icon = status === "needs_you" ? Hand : CircleDot;
  return (
    <span className={`ml-auto flex shrink-0 items-center gap-1 text-xs ${status === "needs_you" ? "font-medium text-brand" : "text-muted-foreground"}`}>
      <Icon className="size-3.5!" aria-hidden />
      {statusWord(status)}
    </span>
  );
}

function ChatItem({ row, active, status }: { row: ChatSessionRow; active: boolean; status?: LiveState }) {
  const actions = useChatActions();
  const navigate = useNavigate();
  const { setOpenMobile } = useSidebar();
  const [renaming, setRenaming] = useState(false);
  const title = chatTitle(row);
  return (
    <SidebarMenuItem>
      <SidebarMenuButton
        isActive={active}
        render={<NavLink to={`/chat/${encodeURIComponent(row.session_id)}`} onClick={() => setOpenMobile(false)} />}
        title={title}
      >
        <span className="truncate">{title}</span>
        {status && <RunMarker status={status} />}
      </SidebarMenuButton>
      <DropdownMenu>
        <DropdownMenuTrigger render={<SidebarMenuAction showOnHover aria-label={`Options for ${title}`} />}>
          <Ellipsis />
        </DropdownMenuTrigger>
        <DropdownMenuContent side="right" align="start" className="w-40">
          <DropdownMenuItem onClick={() => setRenaming(true)}>
            <PencilLine /> Rename
          </DropdownMenuItem>
          <DropdownMenuItem
            variant="destructive"
            onClick={async () => {
              if ((await actions.deleteSession(row.session_id)) && active) navigate("/chat");
            }}
          >
            <Trash2 /> Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <RenameDialog sessionId={row.session_id} current={title} open={renaming} onOpenChange={setRenaming} />
    </SidebarMenuItem>
  );
}

function ChatHistory() {
  const [search, setSearch] = useState("");
  const query = useDeferredValue(search);
  const { data, isLoading, isError, refetch, fetchNextPage, hasNextPage, isFetchingNextPage } =
    useChatSessions(query);
  const current = useChatSummary((state) => state.sessionId);
  const streaming = useChatSummary((state) => state.streaming);
  const live = useLiveRuns();
  const { pathname } = useLocation();
  const onChat = pathname.startsWith("/chat");
  const rows = data?.pages.flatMap((page) => page.sessions) ?? [];
  const groups = groupChats(rows);
  return (
    <SidebarGroup className="group-data-[collapsible=icon]:hidden">
      <SidebarGroupLabel>Chats</SidebarGroupLabel>
      <SidebarGroupContent className="space-y-2">
        <div className="relative">
          <SidebarInput
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            onKeyDown={(event) => {
              // Esc clears a search first; only an empty search lets Esc close the phone's drawer.
              if (event.key === "Escape" && search) {
                event.stopPropagation();
                setSearch("");
              }
            }}
            placeholder="Search chats"
            aria-label="Search chats"
            className={search ? "pr-8" : undefined}
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch("")}
              aria-label="Clear search"
              className="absolute right-1 top-1/2 flex size-6 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
              <X className="size-3.5" />
            </button>
          )}
        </div>
        {isLoading ? (
          <SidebarMenu>
            {Array.from({ length: 5 }).map((_, index) => (
              <SidebarMenuItem key={index}><SidebarMenuSkeleton /></SidebarMenuItem>
            ))}
          </SidebarMenu>
        ) : isError ? (
          <p role="alert" className="px-2 py-3 text-xs text-muted-foreground">
            Could not load your chats.{" "}
            <button type="button" className="rounded underline focus-ring" onClick={() => void refetch()}>
              Try again
            </button>
          </p>
        ) : rows.length === 0 ? (
          <p className="px-2 py-3 text-xs text-muted-foreground">{query ? "No chat matches." : "No chats yet."}</p>
        ) : (
          groups.map((group) => (
            <div key={group.label}>
              <p className="px-2 pb-1 pt-2 text-xs font-medium text-muted-foreground">{group.label}</p>
              <SidebarMenu>
                {group.rows.map((row) => (
                  <ChatItem
                    key={row.session_id}
                    row={row}
                    active={onChat && row.session_id === current}
                    status={chatMarker(live, row.session_id, { current, streaming })}
                  />
                ))}
              </SidebarMenu>
            </div>
          ))
        )}
        {hasNextPage && (
          <Button variant="ghost" size="sm" className="w-full text-muted-foreground" onClick={() => void fetchNextPage()} disabled={isFetchingNextPage}>
            {isFetchingNextPage ? "Loading…" : "Show more"}
          </Button>
        )}
      </SidebarGroupContent>
    </SidebarGroup>
  );
}

function AccountMenu() {
  const { data: me } = useMe();
  const { theme, setTheme } = useTheme();
  const status = useSocketStatus((state) => state.status);
  const navigate = useNavigate();
  const { isMobile } = useSidebar();
  const admin = me?.roles?.includes("admin");
  const { data: version } = useQuery({
    queryKey: ["health-version"],
    enabled: Boolean(admin),
    staleTime: 10 * 60_000,
    queryFn: async () => {
      const response = await authFetch(`${config.API_URL}/health`);
      const data = await response.json();
      return typeof data.version === "string" ? data.version : null;
    },
  });
  const connection = connectionWords(status);
  const name = me?.username ?? "…";
  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <DropdownMenu>
          <DropdownMenuTrigger render={<SidebarMenuButton size="lg" title="Account and theme" />}>
            <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/15 text-sm font-medium text-brand">
              {name[0]?.toUpperCase()}
            </span>
            <span className="min-w-0 flex-1 text-left leading-tight">
              <span className="block truncate text-sm font-medium">{name}</span>
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground" title={connection.detail}>
                <span className={`size-1.5 rounded-full ${DOT[connection.tone]}`} />
                {connection.label}
                {connection.detail && <span className="sr-only">. {connection.detail}</span>}
              </span>
            </span>
          </DropdownMenuTrigger>
          {/* Beside the sidebar on a wide screen, so the chat list stays in view (#130); the phone's drawer has no room beside it. */}
          <DropdownMenuContent side={isMobile ? "top" : "right"} align="end" className="w-60">
            <DropdownMenuGroup>
              <DropdownMenuLabel>
                {name}
                {/* A space, not only a margin, so read aloud it is two words (#131). */}
                {admin && <>{" "}<span className="ml-1 text-xs font-normal text-muted-foreground">· administrator</span></>}
              </DropdownMenuLabel>
              {/* The footer has room for a word; here, what a dropped connection affects (#121). */}
              {connection.detail && (
                <p className="px-1.5 pb-1.5 text-xs text-muted-foreground">
                  {connection.label} {connection.detail}
                </p>
              )}
            </DropdownMenuGroup>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">Theme</DropdownMenuLabel>
              <DropdownMenuRadioGroup value={theme} onValueChange={(value) => setTheme(value as ThemeMode)}>
                <DropdownMenuRadioItem value="light"><Sun /> Light</DropdownMenuRadioItem>
                <DropdownMenuRadioItem value="dark"><Moon /> Dark</DropdownMenuRadioItem>
                <DropdownMenuRadioItem value="system"><Monitor /> Same as device</DropdownMenuRadioItem>
              </DropdownMenuRadioGroup>
            </DropdownMenuGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => navigate("/settings/account")}><Settings /> Settings</DropdownMenuItem>
            <DropdownMenuItem
              onClick={async () => {
                if (!(await confirmDialog({ title: "Sign out of MIZAN?", confirmLabel: "Sign out" }))) return;
                await authFetch(`${config.API_URL}/auth/logout`, {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: "{}",
                }).catch(() => undefined);
                signOut();
              }}
            >
              <LogOut /> Sign out
            </DropdownMenuItem>
            {version && (
              <p className="px-2 pb-1 pt-2 text-xs text-muted-foreground">MIZAN v{version}</p>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}

export function AppSidebar() {
  const navigate = useNavigate();
  const actions = useChatActions();
  const current = useChatSummary((state) => state.sessionId);
  const hasMessages = useChatSummary((state) => state.hasMessages);
  const { setOpenMobile } = useSidebar();
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <div className="flex items-center gap-2 px-1 pt-1">
          <NavLink to="/chat" className="flex min-w-0 items-center gap-2 group-data-[collapsible=icon]:hidden" aria-label="MIZAN home">
            <span className="font-arabic text-2xl leading-none text-brand" aria-hidden="true">ميزان</span>
            <span className="text-sm font-semibold tracking-wide">MIZAN</span>
          </NavLink>
          <SidebarTrigger className="ml-auto" />
        </div>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              tooltip="New chat"
              className="border bg-background shadow-xs hover:bg-muted"
              onClick={() => {
                actions.startNewSession();
                navigate("/chat");
                setOpenMobile(false);
              }}
            >
              <SquarePen />
              <span>New chat</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarPlaces
            chatTo={hasMessages ? `/chat/${encodeURIComponent(current)}` : "/chat"}
            onPick={() => setOpenMobile(false)}
          />
        </SidebarGroup>
        <ChatHistory />
      </SidebarContent>
      <SidebarFooter>
        <AccountMenu />
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
