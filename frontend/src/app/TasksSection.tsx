/**
 * The Tasks section: the Tasks home and the automations pages under one title and one
 * row of tabs, so each is a click from the others. The automations pages keep their
 * /automations/* addresses (bookmarks, legacyTabs, links in notifications).
 */
import { useIsAdmin } from "./auth";
import { SectionLayout, type SectionTab } from "./SectionLayout";

/** The tabs a person sees; `admin` adds the administrators' pages, which only they may use. */
export function sectionTabs(admin: boolean): SectionTab[] {
  const tabs: SectionTab[] = [
    { to: "/tasks", label: "Tasks", end: true },
    { to: "/automations/watchers", label: "Watchers" },
    { to: "/automations/calendar", label: "Calendar" },
    { to: "/automations/schedules", label: "Schedules" },
  ];
  if (!admin) return tabs;
  // /automations/tasks gives one agent a job over the live connection: named for what it
  // is, so that only one thing is called Tasks.
  return [...tabs, { to: "/automations/tasks", label: "Background jobs" }, { to: "/automations/queue", label: "Queue" }];
}

export function TasksSection() {
  const admin = useIsAdmin();
  return <SectionLayout title="Tasks" tabs={sectionTabs(admin)} wrap />;
}
