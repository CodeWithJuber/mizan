/** Signed-in layout: the sidebar, and the page beside it. */
import { Suspense, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ChatProvider } from "../features/chat/ChatProvider";
import { useRealtimeSocket } from "../realtime/socket";
import { welcomeTarget } from "../features/account/logic";
import { AppSidebar } from "./AppSidebar";
import { useMe } from "./auth";
import { ErrorBoundary } from "./ErrorBoundary";
import { PageFallback } from "./PageFallback";

function readSidebarCookie(): boolean {
  return !document.cookie.split("; ").includes("sidebar_state=false");
}

function Realtime() {
  useRealtimeSocket();
  return null;
}

export function AppShell() {
  const { pathname } = useLocation();
  const me = useMe();
  // Once the shell is shown it stays: a fresh token (a password change) refetches /me,
  // and that must not unmount the page the person is on.
  const [shown, setShown] = useState(false);
  let setupDone = true;
  try {
    setupDone = Boolean(localStorage.getItem("mizan_setup_complete"));
  } catch {
    // Storage blocked: skip the first-run setup.
  }
  // The setup wizard configures the server, so only an administrator is sent there.
  const target = shown
    ? "shell"
    : welcomeTarget({ setupDone, loading: me.isPending, admin: Boolean(me.data?.roles?.includes("admin")) });
  if (target === "shell" && !shown) setShown(true);
  if (target === "wait") return <PageFallback />;
  if (target === "welcome") return <Navigate to="/welcome" replace />;
  return (
    <ChatProvider>
      <Realtime />
      <TooltipProvider delay={400}>
        <SidebarProvider defaultOpen={readSidebarCookie()} className="h-dvh min-h-0 overflow-hidden">
          <a
            href="#main"
            className="sr-only z-50 rounded-md bg-background px-3 py-2 focus:not-sr-only focus:absolute focus:left-2 focus:top-2"
          >
            Skip to content
          </a>
          <AppSidebar />
          <SidebarInset id="main" className="min-h-0 overflow-hidden">
            <ErrorBoundary resetKey={pathname}>
              {/* A navigation is a transition, which keeps the old page up while the next one's
                  code loads; a new boundary per section shows the fallback instead (#116). */}
              <Suspense key={pathname.split("/")[1] ?? ""} fallback={<PageFallback />}>
                <Outlet />
              </Suspense>
            </ErrorBoundary>
          </SidebarInset>
        </SidebarProvider>
      </TooltipProvider>
    </ChatProvider>
  );
}
