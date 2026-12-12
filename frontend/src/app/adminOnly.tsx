import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useMe } from "./auth";

/**
 * Pages whose server routes are for administrators (`_ADMIN_PREFIXES` in backend/api/main.py).
 * `page`: the whole page is guarded here; `redirect`: the Developer branch sends a person to
 * their own settings (`RequireAdmin`, docs/accounts.md); `inside`: the page also holds things
 * for everyone, so it draws `AdminOnly` where only the administrator's part would be.
 * A router test (`adminOnly.spec.tsx`) holds the routes to this list, keyed on the paths.
 */
export const ADMIN_ONLY_PAGES: { path: string; how: "page" | "redirect" | "inside" }[] = [
  { path: "/automations/tasks", how: "page" },
  { path: "/automations/queue", how: "page" },
  { path: "/library/knowledge", how: "page" },
  { path: "/library/notebooks", how: "page" },
  { path: "/settings/developer/system", how: "redirect" },
  { path: "/settings/developer/providers", how: "redirect" },
  { path: "/settings/developer/accounts", how: "redirect" },
  { path: "/settings/developer/agi", how: "redirect" },
  { path: "/agents/majlis", how: "inside" },
  { path: "/settings/channels", how: "inside" },
];

/** The plain state a person sees where only an administrator can go, with a way back. */
export function AdminOnly({ what }: { what?: string }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center" role="status">
      <h2 className="text-lg font-semibold">Only an administrator can open this</h2>
      <p className="max-w-md text-sm text-muted-foreground">
        {what ? `${what} is` : "This is"} kept for the administrators of this server. If you need something from it, ask an administrator.
      </p>
      <Link to="/chat" className="text-sm text-brand underline-offset-4 hover:underline">Back to chat</Link>
    </div>
  );
}

/** A page for administrators: others see the state above, never the page's form or its errors. */
export function RequireAdminPage({ children }: { children: ReactNode }) {
  const { isLoading, data } = useMe();
  if (isLoading) return null;
  if (!data?.roles?.includes("admin")) return <AdminOnly />;
  return <>{children}</>;
}
