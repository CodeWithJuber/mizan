/** The chat's title, who answers, and what can be done with the chat. */
import { lazy, Suspense, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Download, Ellipsis, FileStack, FolderCode, PencilLine, Share2, SquarePen, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuSub, DropdownMenuSubContent,
  DropdownMenuSubTrigger, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { AgentPicker } from "../agents/AgentPicker";
import { LazyShareDialog } from "../share/LazyShareDialog";
import { useChatActions, useChatState } from "./ChatProvider";
import { chatTitle, useChatRow } from "./sessions";
import { RenameDialog } from "./RenameDialog";

const ArtifactsPanel = lazy(() =>
  import("../../components/ArtifactsPanel").then((module) => ({ default: module.ArtifactsPanel })),
);

export function ChatHeader() {
  const state = useChatState();
  const actions = useChatActions();
  const navigate = useNavigate();
  const row = useChatRow(state.sessionId);
  const [renaming, setRenaming] = useState(false);
  const [sharing, setSharing] = useState(false);
  const hasChat = state.messages.length > 0;
  const previewReady = Boolean(state.workspaceId) && state.livePreview?.workspaceId === state.workspaceId;
  // An existing chat still loading is never called new (#116): its listed title, or just "Chat".
  const title = hasChat
    ? chatTitle(row ?? { first_message: state.messages.find((m) => m.role === "user")?.content })
    : state.historyLoading ? (row ? chatTitle(row) : "Chat") : "New chat";

  return (
    <header className="flex h-14 shrink-0 items-center gap-2 border-b px-3 sm:px-4">
      <SidebarTrigger className="-ml-1 md:hidden" />
      <h1 className="min-w-0 flex-1 truncate text-sm font-medium" title={title}>{title}</h1>

      {state.workspaceId && (
        <Link
          to={`/code/${encodeURIComponent(state.workspaceId)}?chat=${encodeURIComponent(state.sessionId)}`}
          className={cn(buttonVariants({ variant: "outline", size: "sm" }), "gap-1.5")}
          aria-label={previewReady ? "Open project (preview ready)" : "Open project"}
          title={previewReady ? "The project's server is running: open it beside this chat" : "Open the project beside this chat"}
        >
          <FolderCode className="text-brand" />
          <span className="hidden sm:inline">Open project</span>
          {previewReady && <span className="size-2 rounded-full bg-success" />}
        </Link>
      )}

      {/* Who answers this chat: use another agent here, make one your default, or back to MIZAN. */}
      <AgentPicker />

      <Button
        variant="ghost"
        size="icon"
        aria-label="New chat"
        title="New chat"
        className="md:hidden"
        onClick={() => {
          actions.startNewSession();
          navigate("/chat");
        }}
      >
        <SquarePen />
      </Button>

      <DropdownMenu>
        <DropdownMenuTrigger render={<Button variant="ghost" size="icon" aria-label="Chat options" />}>
          <Ellipsis />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-52">
          <DropdownMenuItem disabled={!hasChat} onClick={() => setRenaming(true)}>
            <PencilLine /> Rename
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => actions.setShowArtifacts(!state.showArtifacts)}>
            <FileStack /> Artifacts{state.artifacts.length ? ` (${state.artifacts.length})` : ""}
          </DropdownMenuItem>
          <DropdownMenuSub>
            <DropdownMenuSubTrigger disabled={!hasChat}>
              <Download /> Export
            </DropdownMenuSubTrigger>
            <DropdownMenuSubContent>
              <DropdownMenuItem onClick={() => void actions.exportChat("markdown")}>Markdown (.md)</DropdownMenuItem>
              <DropdownMenuItem onClick={() => void actions.exportChat("text")}>Plain text (.txt)</DropdownMenuItem>
              <DropdownMenuItem onClick={() => void actions.exportChat("json")}>JSON (.json)</DropdownMenuItem>
            </DropdownMenuSubContent>
          </DropdownMenuSub>
          <DropdownMenuItem disabled={!hasChat} onClick={() => setSharing(true)}>
            <Share2 /> Share chat
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            variant="destructive"
            disabled={!hasChat}
            onClick={async () => {
              if (await actions.deleteSession(state.sessionId)) navigate("/chat");
            }}
          >
            <Trash2 /> Delete chat
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <RenameDialog sessionId={state.sessionId} current={hasChat ? title : ""} open={renaming} onOpenChange={setRenaming} />
      <LazyShareDialog target={sharing ? { chatId: state.sessionId } : null} onClose={() => setSharing(false)} />
      {state.showArtifacts && (
        <Suspense fallback={null}>
          <ArtifactsPanel
            artifacts={state.artifacts}
            sessionId={state.sessionId}
            onClose={() => actions.setShowArtifacts(false)}
          />
        </Suspense>
      )}
    </header>
  );
}
