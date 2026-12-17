/** The sidebar's seven places (DESIGN.md), each lit on the pages it holds. */
import { NavLink, useLocation } from "react-router-dom";
import { Bot, Code2, Library, ListTodo, MessageSquare, Scale, Settings, type LucideIcon } from "lucide-react";
import { SidebarMenu, SidebarMenuButton, SidebarMenuItem } from "@/components/ui/sidebar";

export interface Place {
  to: string;
  label: string;
  icon: LucideIcon;
  /** The address prefixes whose pages belong to this place. */
  match: string[];
}

export const PLACES: Place[] = [
  { to: "/chat", label: "Chat", icon: MessageSquare, match: ["/chat"] },
  { to: "/code", label: "Code", icon: Code2, match: ["/code"] },
  { to: "/agents", label: "Agents", icon: Bot, match: ["/agents"] },
  { to: "/library/memory", label: "Library", icon: Library, match: ["/library"] },
  // Tasks holds the Tasks home and the automations pages, which share its tab row (TasksSection).
  { to: "/tasks", label: "Tasks", icon: ListTodo, match: ["/tasks", "/automations"] },
  // The verifier is the trust surface: one answer checked claim by claim.
  { to: "/verifier", label: "Verifier", icon: Scale, match: ["/verifier"] },
  { to: "/settings/account", label: "Settings", icon: Settings, match: ["/settings"] },
];

/** True when `pathname` is one of the place's pages: the prefix itself or a page under it. */
export function placeActive(place: Place, pathname: string): boolean {
  return place.match.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

/** `chatTo` is where Chat opens (the open chat, when it has messages); `onPick` closes the phone's drawer. */
export function SidebarPlaces({ chatTo, onPick }: { chatTo: string; onPick?: () => void }) {
  const { pathname } = useLocation();
  return (
    <SidebarMenu>
      {PLACES.map((place) => (
        <SidebarMenuItem key={place.to}>
          <SidebarMenuButton
            tooltip={place.label}
            isActive={placeActive(place, pathname)}
            render={<NavLink to={place.to === "/chat" ? chatTo : place.to} onClick={onPick} />}
          >
            <place.icon />
            <span>{place.label}</span>
          </SidebarMenuButton>
        </SidebarMenuItem>
      ))}
    </SidebarMenu>
  );
}
