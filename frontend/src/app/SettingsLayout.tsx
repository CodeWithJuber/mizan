/**
 * Settings: the person's own settings, and — for administrators — Developer:
 * the server, models, quality tools and extensions. Connectors have their own place
 * in the sidebar (/connectors).
 */
import { lazy, Suspense, useEffect, useRef } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { cn } from "@/lib/utils";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { useIsMobile } from "@/hooks/use-mobile";
import { useIsAdmin } from "./auth";
import { useDeveloperMode } from "../hooks/useDeveloperMode";
import { useChatState } from "../features/chat/ChatProvider";
import { PageFallback } from "./PageFallback";

export interface Item {
  to: string;
  label: string;
}

export interface Group {
  label: string;
  items: Item[];
}

// The phone's picker brings the Select along; desktops never load it (app shell budget).
const SettingsPagePicker = lazy(() => import("./SettingsPagePicker"));

export const USER_GROUPS: Group[] = [
  {
    label: "Personal",
    items: [
      { to: "/settings/account", label: "Account" },
      { to: "/settings/appearance", label: "Appearance" },
    ],
  },
  {
    label: "Where MIZAN answers",
    items: [
      { to: "/settings/apps", label: "Connected apps" },
      { to: "/settings/channels", label: "Channels" },
      { to: "/settings/phone", label: "Phone" },
    ],
  },
  {
    label: "What MIZAN can use",
    items: [{ to: "/settings/skills", label: "Skills" }],
  },
  {
    label: "Spending and records",
    items: [
      { to: "/settings/spending", label: "Spending" },
      { to: "/settings/receipts", label: "Receipts" },
      { to: "/settings/oversight", label: "Oversight" },
    ],
  },
];

export const DEVELOPER_GROUPS: Group[] = [
  {
    label: "Developer: server",
    items: [
      { to: "/settings/developer/system", label: "System settings" },
      { to: "/settings/developer/providers", label: "Models & providers" },
      { to: "/settings/developer/harness", label: "Harness profiles" },
      { to: "/settings/developer/keys", label: "API keys" },
      { to: "/settings/developer/bots", label: "Bot tokens" },
      { to: "/settings/developer/security", label: "Server security" },
      { to: "/settings/developer/accounts", label: "Security" },
      { to: "/settings/developer/vault", label: "Secret vault" },
      { to: "/settings/developer/memory", label: "Memory upkeep" },
      { to: "/settings/developer/about", label: "Version & updates" },
    ],
  },
  {
    label: "Developer: quality",
    items: [
      { to: "/settings/developer/debug", label: "Debug compare" },
      { to: "/settings/developer/compare", label: "Blind compare" },
      { to: "/settings/developer/agi", label: "AGI test" },
      { to: "/settings/developer/teach", label: "Teach MIZAN" },
      { to: "/settings/developer/scanner", label: "Scanner" },
    ],
  },
  {
    label: "Developer: models and senses",
    items: [
      { to: "/settings/developer/cookbook", label: "Cookbook" },
      { to: "/settings/developer/ruh", label: "Ruh model" },
      { to: "/settings/developer/perception", label: "Perception" },
    ],
  },
  {
    label: "Developer: extensions",
    items: [
      { to: "/settings/developer/plugins", label: "Plugins" },
      { to: "/settings/developer/events", label: "Events" },
      { to: "/settings/developer/hooks", label: "Hooks" },
      { to: "/settings/developer/guide", label: "Developer guide" },
    ],
  },
];

function Link({ item }: { item: Item }) {
  return (
    <NavLink
      to={item.to}
      className={({ isActive }) =>
        cn(
          "focus-ring block rounded-md px-2.5 py-1.5 text-sm transition-colors",
          isActive
            ? "bg-accent font-medium text-foreground"
            : "text-muted-foreground hover:bg-muted hover:text-foreground",
        )
      }
    >
      {item.label}
    </NavLink>
  );
}

/** The groups this person sees: developer pages for administrators in Developer mode. */
function useGroups(): Group[] {
  const admin = useIsAdmin();
  const { debugAllowed } = useChatState();
  const [developerMode] = useDeveloperMode();
  // A developer page opened by its address keeps its menu, so the person is never lost there.
  const onDeveloperPage = useLocation().pathname.startsWith(
    "/settings/developer",
  );
  if (!(developerMode || onDeveloperPage)) return USER_GROUPS;
  if (admin) return [...USER_GROUPS, ...DEVELOPER_GROUPS];
  return debugAllowed
    ? [
        ...USER_GROUPS,
        {
          label: "Developer",
          items: [{ to: "/settings/developer/debug", label: "Debug compare" }],
        },
      ]
    : USER_GROUPS;
}

export function SettingsLayout() {
  const groups = useGroups();
  const phone = useIsMobile();
  const { pathname } = useLocation();
  const menu = useRef<HTMLElement>(null);
  // A page opened by its address can sit past the end of the menu's own scroll.
  useEffect(() => {
    menu.current?.querySelector('[aria-current="page"]')?.scrollIntoView?.({ block: "nearest" });
  }, [pathname, groups.length]);
  return (
    <div className="flex min-h-0 flex-1 flex-col md:flex-row">
      {/* The menu scrolls inside itself: taller than the window, it used to scroll the
          whole page, and a page opened from its end sat above the fold (#114). */}
      <aside className="shrink-0 border-b md:flex md:min-h-0 md:w-60 md:flex-col md:border-b-0 md:border-r">
        <div className="flex items-center gap-2 px-4 pb-2 pt-3 md:pt-4">
          <SidebarTrigger className="-ml-1 md:hidden" />
          <h1 className="text-lg font-semibold tracking-tight sm:text-xl">
            Settings
          </h1>
        </div>
        {phone && (
          <div className="px-4 pb-3">
            <Suspense fallback={<div className="h-9 rounded-md border" aria-hidden />}>
              <SettingsPagePicker groups={groups} />
            </Suspense>
          </div>
        )}
        <nav
          ref={menu}
          aria-label="Settings"
          className="hidden min-h-0 flex-1 space-y-4 overflow-y-auto px-3 pb-6 md:block"
        >
          {groups.map((group) => (
            <div key={group.label} className="space-y-0.5">
              <p className="px-2.5 pb-1 pt-2 text-xs font-medium text-muted-foreground">
                {group.label}
              </p>
              {group.items.map((item) => (
                <Link key={item.to} item={item} />
              ))}
            </div>
          ))}
        </nav>
      </aside>
      <div
        data-settings-page
        className="flex min-h-0 flex-1 flex-col overflow-y-auto"
      >
        <Suspense fallback={<PageFallback />}>
          <Outlet />
        </Suspense>
      </div>
    </div>
  );
}
