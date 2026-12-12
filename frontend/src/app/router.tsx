/**
 * Every page has a URL. Pages load on demand; the chat, which nearly every
 * visit opens first, starts downloading as soon as the shell runs.
 */
import { lazy, Suspense, type ReactNode } from "react";
import { createBrowserRouter, Link, Navigate, Outlet, useLocation, useNavigate, type RouteObject } from "react-router-dom";
import { useApi } from "../hooks/useApi";
import { useSocketStatus } from "../realtime/socket";
import { addTerminalLine } from "../realtime/terminal";
import { AppShell } from "./AppShell";
import { RequireAdminPage } from "./adminOnly";
import { RequireAdmin, RequireAuth } from "./RequireAuth";
import { useIsAdmin, useMe } from "./auth";
import { RouteError } from "./ErrorBoundary";
import { SectionLayout } from "./SectionLayout";
import { TasksSection } from "./TasksSection";
import { SettingsLayout } from "./SettingsLayout";
import { PageFallback } from "./PageFallback";
import { chatForNoticeLink, takeLegacyTab } from "./legacyTabs";
import type { DeveloperTab } from "../pages/DeveloperPage";
import type { SettingsSection } from "../pages/SettingsPage";

const chatPage = import("../features/chat/ChatPage");
const ChatPage = lazy(() => chatPage);
const LoginPage = lazy(() => import("../pages/LoginPage"));
const WelcomePage = lazy(() => import("../pages/WelcomePage"));
const CodePage = lazy(() => import("../pages/code/CodePage"));
const ProjectSettingsPage = lazy(() => import("../pages/code/ProjectSettings"));
const AgentsPage = lazy(() => import("../pages/AgentsPage"));
const OversightPage = lazy(() => import("../pages/OversightPage"));
const MajlisPage = lazy(() => import("../pages/MajlisPage"));
const StandupPage = lazy(() => import("../pages/StandupPage"));
const MemoryPage = lazy(() => import("../pages/MemoryPage"));
const KnowledgePage = lazy(() => import("../pages/KnowledgePage"));
const MyKnowledgePage = lazy(() => import("../pages/MyKnowledgePage"));
const PersonalPage = lazy(() => import("../pages/PersonalPage"));
const SavedPromptsPage = lazy(() => import("../pages/SavedPromptsPage"));
const DocumentsPage = lazy(() => import("../pages/DocumentsPage"));
const FilesPage = lazy(() => import("../pages/FilesPage"));
const WritingPage = lazy(() => import("../pages/WritingPage"));
// The editor (TipTap) loads with its route only.
const WritingEditorPage = lazy(() => import("../pages/WritingEditorPage"));
const InboxPage = lazy(() => import("../pages/InboxPage"));
const SharedLinksPage = lazy(() => import("../pages/SharedLinksPage"));
const NotebookPage = lazy(() => import("../pages/NotebookPage"));
const WatchersPage = lazy(() => import("../pages/WatchersPage"));
const CalendarPage = lazy(() => import("../pages/CalendarPage"));
const AutomationPage = lazy(() => import("../pages/AutomationPage"));
const TasksPage = lazy(() => import("../pages/TasksPage"));
const TasksHome = lazy(() => import("../pages/TasksHome"));
const QueuePage = lazy(() => import("../pages/QueuePage"));
const SecurityPage = lazy(() => import("../pages/SecurityPage"));
const AccountPage = lazy(() => import("../pages/AccountPage"));
const AppearancePage = lazy(() => import("../pages/AppearancePage"));
const ChannelsPage = lazy(() => import("../pages/ChannelsPage"));
const ConnectedAppsPage = lazy(() => import("../pages/ConnectedAppsPage"));
const ConnectorsPage = lazy(() => import("../pages/ConnectorsPage"));
const SkillsPage = lazy(() => import("../pages/SkillsPage"));
const SpendingPanel = lazy(() => import("../components/SpendingPanel"));
const SakkPanel = lazy(() => import("../components/SakkPanel"));
const PhonePage = lazy(() => import("../pages/PhonePage"));
const SettingsPage = lazy(() => import("../pages/SettingsPage"));
const ProvidersPage = lazy(() => import("../pages/ProvidersPage"));
const DeveloperPage = lazy(() => import("../pages/DeveloperPage"));
const DebugPage = lazy(() => import("../pages/DebugPage"));
const ComparePanel = lazy(() => import("../components/ComparePanel"));
const HarnessProfiles = lazy(() => import("../components/HarnessProfiles"));
const ScannerPage = lazy(() => import("../pages/ScannerPage"));
const RuhModelPage = lazy(() => import("../pages/RuhModelPage"));
const CookbookPage = lazy(() => import("../pages/CookbookPage"));
const PerceptionPage = lazy(() => import("../pages/PerceptionPage"));
const PluginsPage = lazy(() => import("../pages/PluginsPage"));

/** Pages written before the router take `api` (and sometimes a log line). */
function WithApi({ page: Page }: { page: React.ComponentType<{ api: ReturnType<typeof useApi>; addTerminalLine?: typeof addTerminalLine }> }) {
  const api = useApi();
  return <Page api={api} addTerminalLine={addTerminalLine} />;
}

function Settings({ section }: { section: SettingsSection }) {
  const api = useApi();
  return <SettingsPage api={api} section={section} />;
}

function Developer({ tab }: { tab: DeveloperTab }) {
  const api = useApi();
  return <DeveloperPage api={api} tab={tab} />;
}

function Panel({ children }: { children: ReactNode }) {
  return <div className="page-body">{children}</div>;
}

function SpendingRoute() {
  const api = useApi();
  return <Panel><SpendingPanel api={api} /></Panel>;
}

function ReceiptsRoute() {
  const api = useApi();
  return <Panel><SakkPanel api={api} /></Panel>;
}

function Welcome() {
  const api = useApi();
  const status = useSocketStatus((state) => state.status);
  const navigate = useNavigate();
  const admin = useIsAdmin();
  // Leaving setup for a page counts as finishing it; otherwise the app shell
  // sends the person straight back here.
  const leave = (to: string) => {
    try {
      localStorage.setItem("mizan_setup_complete", "true");
    } catch {
      // Storage blocked: the app shell skips setup anyway.
    }
    navigate(to, { replace: true });
  };
  return (
    <Suspense fallback={<PageFallback />}>
      <WelcomePage
        api={api}
        wsStatus={status}
        onComplete={() => navigate("/chat", { replace: true })}
        onOpenSettings={admin ? () => leave("/settings/developer/providers") : undefined}
        onNavigate={leave}
      />
    </Suspense>
  );
}

/** "/" lands where an old visit left off, else in the chat. */
function Home() {
  const { search } = useLocation();
  return <Navigate to={chatForNoticeLink(search) ?? takeLegacyTab() ?? "/chat"} replace />;
}

const page = (element: ReactNode) => ({ element });

export const routes: RouteObject[] = [
  {
    path: "/login",
    errorElement: <RouteError />,
    element: (
      <Suspense fallback={<PageFallback />}>
        <LoginPage />
      </Suspense>
    ),
  },
  {
    path: "/welcome",
    errorElement: <RouteError />,
    element: <RequireAuth><Welcome /></RequireAuth>,
  },
  {
    path: "/",
    errorElement: <RouteError />,
    element: <RequireAuth><AppShell /></RequireAuth>,
    children: [
      { index: true, element: <Home /> },
      { path: "chat/:sessionId?", element: <ChatPage /> },
      { path: "code/:projectId?", element: <CodePage /> },
      { path: "code/:projectId/settings", element: <ProjectSettingsPage /> },
      {
        path: "agents",
        element: <SectionLayout title="Agents" tabs={[{ to: "/agents", label: "Your agents", end: true }, { to: "/agents/standup", label: "Standup" }, { to: "/agents/majlis", label: "Majlis" }]} />,
        children: [
          { index: true, element: <AgentsPage /> },
          { path: "standup", ...page(<StandupPage />) },
          { path: "majlis", ...page(<WithApi page={MajlisPage} />) },
        ],
      },
      {
        path: "library",
        element: (
          <SectionLayout
            title="Library"
            tabs={[
              { to: "/library/memory", label: "Memory" },
              { to: "/library/my-knowledge", label: "My knowledge" },
              { to: "/library/knowledge", label: "Knowledge" },
              { to: "/library/documents", label: "Documents" },
              { to: "/library/writing", label: "Writing" },
              { to: "/library/files", label: "Files" },
              { to: "/library/inbox", label: "Inbox" },
              { to: "/library/notebooks", label: "Notebooks" },
              { to: "/library/shared", label: "Shared links" },
            ]}
          />
        ),
        children: [
          { index: true, element: <Navigate to="memory" replace /> },
          { path: "memory", element: <MemoryPage /> },
          { path: "my-knowledge", element: <MyKnowledgePage /> },
          // The server-wide pages and PDFs are the administrator's; everyone else has My knowledge.
          { path: "knowledge", element: <ServerKnowledge /> },
          { path: "documents", element: <DocumentsPage /> },
          { path: "writing", element: <WritingPage /> },
          { path: "writing/:docId", element: <WritingEditorPage /> },
          { path: "files", element: <FilesPage /> },
          { path: "inbox", element: <InboxPage /> },
          { path: "notebooks", ...page(<RequireAdminPage><WithApi page={NotebookPage} /></RequireAdminPage>) },
          { path: "shared", element: <SharedLinksPage /> },
        ],
      },
      {
        // The Tasks section: the Tasks home and the automations pages share one title and
        // tab row; the automations pages keep their addresses.
        element: <TasksSection />,
        children: [
          { path: "tasks", element: <TasksHome /> },
          {
            path: "automations",
            children: [
              { index: true, element: <Navigate to="watchers" replace /> },
              { path: "watchers", ...page(<WithApi page={WatchersPage} />) },
              { path: "calendar", element: <CalendarPage /> },
              { path: "schedules", ...page(<WithApi page={AutomationPage} />) },
              { path: "tasks", element: <RequireAdminPage><TasksPage /></RequireAdminPage> },
              { path: "queue", element: <RequireAdminPage><QueuePage /></RequireAdminPage> },
            ],
          },
        ],
      },
      {
        path: "settings",
        element: <SettingsLayout />,
        children: [
          { index: true, element: <Navigate to="account" replace /> },
          { path: "account", element: <AccountPage /> },
          { path: "appearance", element: <AppearancePage /> },
          { path: "personal", element: <PersonalPage /> },
          { path: "prompts", element: <SavedPromptsPage /> },
          { path: "channels", ...page(<WithApi page={ChannelsPage} />) },
          { path: "apps", ...page(<WithApi page={ConnectedAppsPage} />) },
          { path: "connectors", ...page(<WithApi page={ConnectorsPage} />) },
          { path: "skills", ...page(<WithApi page={SkillsPage} />) },
          { path: "spending", element: <SpendingRoute /> },
          { path: "receipts", element: <ReceiptsRoute /> },
          { path: "oversight", element: <OversightPage /> },
          { path: "phone", element: <PhonePage /> },
          // Debug compare: administrators, and everyone when MIZAN_DEBUG_MODE=users.
          { path: "developer/debug", element: <Panel><DebugPage /></Panel> },
          {
            path: "developer",
            element: <RequireAdmin><SettingsOutlet /></RequireAdmin>,
            children: [
              { index: true, element: <Navigate to="system" replace /> },
              { path: "system", element: <Settings section="system" /> },
              { path: "providers", ...page(<WithApi page={ProvidersPage} />) },
              { path: "harness", element: <Panel><WithApi page={HarnessProfiles} /></Panel> },
              { path: "keys", element: <Settings section="providers" /> },
              { path: "bots", element: <Settings section="channels" /> },
              { path: "security", element: <Settings section="security" /> },
              // The administrators' console: tokens, the audit log, accounts and invite codes.
              { path: "accounts", ...page(<WithApi page={SecurityPage} />) },
              { path: "vault", element: <Settings section="vault" /> },
              { path: "memory", element: <Settings section="memory" /> },
              { path: "about", element: <Developer tab="system" /> },
              { path: "compare", element: <Panel><WithApi page={ComparePanel} /></Panel> },
              { path: "agi", element: <Developer tab="agi" /> },
              { path: "teach", element: <Developer tab="teach" /> },
              { path: "scanner", ...page(<WithApi page={ScannerPage} />) },
              { path: "cookbook", element: <CookbookPage /> },
              { path: "ruh", ...page(<WithApi page={RuhModelPage} />) },
              { path: "perception", ...page(<WithApi page={PerceptionPage} />) },
              { path: "plugins", ...page(<WithApi page={PluginsPage} />) },
              { path: "events", element: <Developer tab="events" /> },
              { path: "hooks", element: <Developer tab="hooks" /> },
              { path: "guide", element: <Developer tab="guide" /> },
            ],
          },
        ],
      },
      { path: "*", element: <NotFound /> },
    ],
  },
];

export const router = createBrowserRouter(routes);


/** The administrator's Knowledge page; anyone else is sent to their own (My knowledge). */
function ServerKnowledge() {
  const me = useMe();
  if (me.isPending) return <PageFallback />;
  return me.data?.roles?.includes("admin") ? <KnowledgePage /> : <Navigate to="/library/my-knowledge" replace />;
}

function SettingsOutlet() {
  return <Outlet />;
}

function NotFound() {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
      <p className="font-arabic text-4xl text-brand">ميزان</p>
      <h1 className="text-lg font-semibold">This page does not exist</h1>
      <Link to="/chat" className="text-sm text-brand underline-offset-4 hover:underline">Back to chat</Link>
    </div>
  );
}
