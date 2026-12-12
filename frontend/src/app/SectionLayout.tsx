/** A section with a few pages (Library, Tasks, Agents): title and tabs, then the page. */
import { Suspense } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { cn } from "@/lib/utils";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { PageFallback } from "./PageFallback";

export interface SectionTab {
  to: string;
  label: string;
  end?: boolean;
}

/** `wrap` puts tabs that do not fit on a second line instead of scrolling the row sideways. */
export function SectionLayout({ title, tabs, wrap = false }: { title: string; tabs: SectionTab[]; wrap?: boolean }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="shrink-0 border-b px-4 pt-3 sm:px-6">
        <div className="flex items-center gap-2">
          <SidebarTrigger className="-ml-1 md:hidden" />
          <h1 className="text-lg font-semibold tracking-tight sm:text-xl">{title}</h1>
        </div>
        <nav className={cn("-mb-px mt-2 flex gap-1", wrap ? "flex-wrap" : "overflow-x-auto")} aria-label={`${title} pages`}>
          {tabs.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              end={tab.end}
              className={({ isActive }) =>
                cn(
                  // The ring is drawn inside the tab, so a row that scrolls never clips it.
                  "focus-ring whitespace-nowrap rounded-t-md border-b-2 px-3 py-2 text-sm transition-colors focus-visible:ring-inset",
                  isActive
                    ? "border-primary font-medium text-foreground"
                    : "border-transparent text-muted-foreground hover:text-foreground",
                )
              }
            >
              {tab.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
        <Suspense fallback={<PageFallback />}>
          <Outlet />
        </Suspense>
      </div>
    </div>
  );
}
