/**
 * The title row of a page, with the mobile menu button and page actions.
 * Inside a section (Agents, Library, Tasks, Settings) the section already shows
 * its title, the line under it and the menu button, so `sub` draws the page's own
 * title, description and actions on the surface, as the page-header utility does.
 */
import type { ReactNode } from "react";
import { SidebarTrigger } from "@/components/ui/sidebar";

interface Props {
  title?: string;
  description?: string;
  actions?: ReactNode;
  sub?: boolean;
}

export function PageHeader({ title, description, actions, sub = false }: Props) {
  const text = (
    <div className="min-w-0 flex-1">
      {title &&
        (sub ? (
          <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
        ) : (
          <h1 className="truncate text-lg font-semibold tracking-tight sm:text-xl">{title}</h1>
        ))}
      {description && <p className="mt-0.5 max-w-prose text-sm text-muted-foreground">{description}</p>}
    </div>
  );
  const buttons = actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>;
  if (sub) {
    return (
      <div className="flex shrink-0 flex-wrap items-start gap-3 px-4 pt-5 sm:px-6">
        {text}
        {buttons}
      </div>
    );
  }
  return (
    <header className="flex shrink-0 flex-wrap items-center gap-3 border-b px-4 py-3 sm:px-6 sm:py-4">
      <SidebarTrigger className="-ml-1 md:hidden" />
      {text}
      {buttons}
    </header>
  );
}
