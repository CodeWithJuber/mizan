/**
 * Hosted sites of a project (docs/coding-workspaces.md#publishing-a-site): its built
 * dist/ as a draft only its owner can look at (a cookie the signed-in page is given),
 * then published by the person's own click at a new link anyone may open, sandboxed
 * so it never runs as MIZAN. Revoking makes the link 404.
 */
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";
import { readableSize } from "../files/fileForms";

export interface Site {
  id: string;
  workspace_id: string;
  status: "draft" | "published";
  /** A published site's path on this server, `/sites/<capability>/`: the link is the
   * key. A draft has none: it is never served publicly. */
  url: string | null;
  /** Where its owner looks at a draft (`/sites/preview/<id>/`) once `previewSite` has
   * given this browser the draft's cookie; null once published. */
  preview_url: string | null;
  /** SHA-256 over the snapshot's files: publishing names it, so only what was seen goes out. */
  digest: string;
  files: number;
  bytes: number;
  paths: string[];
  indexable: boolean;
  created_at: string;
  published_at: string | null;
  /** A draft not published by then is gone; null once published. */
  expires_at: string | null;
}

export interface SiteList {
  sites: Site[];
  total: number;
}

export class SiteError extends Error {
  constructor(message: string, readonly status: number, readonly code: string) {
    super(message);
  }
}

/** A sites request on one of the person's projects; a typed error says why not. */
export async function sitesApi<T>(projectId: string, path: string, init?: RequestInit): Promise<T> {
  const response = await authFetch(`${config.API_URL}/workspaces/${encodeURIComponent(projectId)}/sites${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body?.detail;
    const code = typeof detail?.code === "string" ? detail.code : "";
    const message = typeof detail?.message === "string" ? detail.message
      : typeof detail === "string" ? detail : "";
    throw new SiteError(siteError(code, message), response.status, code);
  }
  return body as T;
}

/** Give this browser the cookie that lets it, and only it, look at the draft (the
 * cookie goes only to the draft's own preview paths and lasts as long as the draft). */
export function previewSite(projectId: string, site: Site): Promise<{ site: Site }> {
  return sitesApi<{ site: Site }>(projectId, `/${encodeURIComponent(site.id)}/preview`, {
    method: "POST",
    credentials: "same-origin",
  });
}

/** What to tell the person for a refused request. */
export function siteError(code: string, message: string): string {
  if (code === "site_not_built") {
    return "The project has no dist/ folder yet. Build it first (Run `npm run build` on the project), then make the draft again.";
  }
  return message || "The request failed. Try again.";
}

/** The draft to look at (the newest still open) and the published sites, newest first. */
export function splitSites(sites: Site[], now = Date.now()): { draft: Site | null; published: Site[] } {
  const open = sites
    .filter((item) => item.status === "draft" && item.expires_at && Date.parse(item.expires_at) > now)
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
  const published = sites
    .filter((item) => item.status === "published")
    .sort((a, b) => Date.parse(b.published_at ?? b.created_at) - Date.parse(a.published_at ?? a.created_at));
  return { draft: open[0] ?? null, published };
}

/** How long a draft stays before it must be made again. */
export function draftLeft(site: Site, now = Date.now()): string {
  if (site.status !== "draft" || !site.expires_at) return "";
  const left = Date.parse(site.expires_at) - now;
  if (!(left > 0)) return "Expired: make a new draft";
  const minutes = Math.ceil(left / 60_000);
  return `Expires in ${minutes} ${minutes === 1 ? "minute" : "minutes"}`;
}

/** The full link to share. */
export function siteLink(url: string, origin = window.location.origin): string {
  return new URL(url, origin).href;
}

export function siteSummary(site: Site): string {
  const files = `${site.files} ${site.files === 1 ? "file" : "files"}`;
  const search = site.indexable ? "search engines may list it" : "hidden from search engines";
  return `${files} · ${readableSize(site.bytes)} · ${search}`;
}
