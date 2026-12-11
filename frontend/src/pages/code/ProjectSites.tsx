/**
 * /code/:projectId/sites — a project's hosted sites (docs/coding-workspaces.md#publishing-a-site).
 * The person makes a draft from the project's built dist/, looks at it here (the same
 * sandbox the public link gets; only their signed-in browser is given the draft), and
 * publishes exactly that draft at a new link; published sites are listed with their
 * link and can be revoked at any time.
 */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { PageHeader } from "../../app/PageHeader";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { confirmDialog } from "@/components/ui/confirm";
import { addToast } from "../../components/Toast";
import { useProjects } from "../../features/code/projects";
import {
  draftLeft, previewSite, type Site, SiteError, type SiteList, siteLink, sitesApi, siteSummary, splitSites,
} from "../../features/code/sites";

const problemText = (problem: unknown) =>
  problem instanceof Error ? problem.message : "The request failed. Try again.";

function Section({ id, title, hint, children }: { id: string; title: string; hint: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className="space-y-3 rounded-xl border bg-card p-4">
      <div>
        <h2 id={id} className="text-sm font-semibold">{title}</h2>
        <p className="text-xs text-muted-foreground">{hint}</p>
      </div>
      {children}
    </section>
  );
}

function Draft({ projectId, draft }: { projectId: string; draft: Site | null }) {
  const queryClient = useQueryClient();
  const [indexable, setIndexable] = useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["code", "sites", projectId] });
  const make = useMutation({
    mutationFn: () => sitesApi<{ site: Site }>(projectId, "", { method: "POST" }),
    onSuccess: () => refresh(),
  });
  const publish = useMutation({
    mutationFn: (site: Site) => sitesApi<{ site: Site }>(projectId, `/${site.id}/publish`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ digest: site.digest, indexable }),
    }),
    onSuccess: () => {
      addToast({ type: "success", title: "Site published", description: "Anyone with its link can open it now." });
      void refresh();
    },
    onError: (problem) => {
      if (problem instanceof SiteError && (problem.code === "site_expired" || problem.code === "site_changed")) void refresh();
    },
  });
  const discard = useMutation({
    mutationFn: (site: Site) => sitesApi(projectId, `/${site.id}`, { method: "DELETE" }),
    onSuccess: () => refresh(),
  });
  // Only this signed-in browser may look at the draft: asking gives it the draft's cookie.
  const seen = useQuery({
    queryKey: ["code", "sites", projectId, "preview", draft?.id],
    queryFn: () => previewSite(projectId, draft!),
    enabled: Boolean(draft),
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: false,
  });
  const preview = seen.data?.site.preview_url ?? null;
  const ask = async (site: Site) => {
    const ok = await confirmDialog({
      title: "Publish this site?",
      description: "Anyone with its link can open what you see in the draft, without signing in. You can revoke it at any time.",
      confirmLabel: "Publish",
    });
    if (ok) publish.mutate(site);
  };
  const problem = make.error ?? publish.error ?? discard.error ?? seen.error;
  return (
    <Section id="sites-draft" title="Draft"
      hint="A snapshot of the project's dist/ folder that only you can see. Look at it here: publishing puts out exactly this snapshot, never a later build, at a new link.">
      {problem && (
        <p role="alert" className="rounded-lg border border-destructive px-3 py-2 text-sm text-destructive">{problemText(problem)}</p>
      )}
      {draft ? (
        <>
          <p className="text-sm text-muted-foreground">{siteSummary({ ...draft, indexable })} · {draftLeft(draft)}</p>
          {preview ? (
            <>
              {/* The draft runs as the public link will: sandboxed, never as MIZAN's origin. */}
              <iframe
                title="Draft of the site"
                src={preview}
                sandbox="allow-scripts allow-forms allow-popups"
                referrerPolicy="no-referrer"
                className="h-[55vh] w-full rounded-lg border bg-background"
              />
              <a href={preview} target="_blank" rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded text-sm text-brand underline focus-ring">
                Open the draft in a new tab <ExternalLink className="size-3.5" aria-hidden />
              </a>
            </>
          ) : seen.isPending ? (
            <p className="flex h-[55vh] items-center justify-center rounded-lg border text-sm text-muted-foreground">
              Opening the draft…
            </p>
          ) : (
            <Button variant="outline" size="sm" className="w-fit" onClick={() => void seen.refetch()}>
              Look at the draft again
            </Button>
          )}
          <div className="flex items-center gap-2">
            <Switch id="sites-indexable" checked={indexable} onCheckedChange={(checked) => setIndexable(Boolean(checked))} />
            <Label htmlFor="sites-indexable" className="font-normal">Let search engines list it</Label>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={publish.isPending} onClick={() => void ask(draft)}>
              {publish.isPending ? "Publishing…" : "Publish"}
            </Button>
            <Button variant="outline" size="sm" disabled={make.isPending} onClick={() => make.mutate()}>
              {make.isPending ? "Making a draft…" : "Make a new draft"}
            </Button>
            <Button variant="ghost" size="sm" disabled={discard.isPending} onClick={() => discard.mutate(draft)}>
              Discard the draft
            </Button>
          </div>
        </>
      ) : (
        <>
          <p className="text-sm text-muted-foreground">
            Build the project first (Run <code>npm run build</code> on the project), then make a draft from its dist/ folder.
            A draft you do not publish is gone after 15 minutes.
          </p>
          <Button variant="outline" size="sm" disabled={make.isPending} onClick={() => make.mutate()}>
            {make.isPending ? "Making a draft…" : "Make a draft"}
          </Button>
        </>
      )}
    </Section>
  );
}

function Published({ projectId, sites }: { projectId: string; sites: Site[] }) {
  const queryClient = useQueryClient();
  const revoke = useMutation({
    mutationFn: (site: Site) => sitesApi(projectId, `/${site.id}`, { method: "DELETE" }),
    onSuccess: () => {
      addToast({ type: "success", title: "Site taken down", description: "Its link no longer works." });
      void queryClient.invalidateQueries({ queryKey: ["code", "sites", projectId] });
    },
  });
  const ask = async (site: Site) => {
    const ok = await confirmDialog({
      title: "Take this site down?",
      description: "Its link stops working at once, for everyone. To put it back, publish a new draft (it gets a new link).",
      confirmLabel: "Revoke",
      destructive: true,
    });
    if (ok) revoke.mutate(site);
  };
  const copy = async (site: Site) => {
    try {
      await navigator.clipboard.writeText(siteLink(site.url ?? ""));
      addToast({ type: "success", title: "Link copied" });
    } catch {
      addToast({ type: "error", title: "Could not copy the link", description: "Select the link and copy it yourself." });
    }
  };
  return (
    <Section id="sites-published" title="Published"
      hint="Anyone with a link can open its site, without signing in. A site runs sandboxed: it cannot read MIZAN or your account.">
      {revoke.error && (
        <p role="alert" className="rounded-lg border border-destructive px-3 py-2 text-sm text-destructive">{problemText(revoke.error)}</p>
      )}
      {sites.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nothing published yet. Make a draft above, look at it, then publish it.</p>
      ) : (
        <ul className="divide-y rounded-lg border" aria-label="Published sites">
          {sites.map((site) => (
            <li key={site.id} className="space-y-2 px-3 py-3">
              <a href={site.url ?? undefined} target="_blank" rel="noopener noreferrer"
                className="block break-all rounded font-mono text-xs text-brand underline focus-ring">
                {siteLink(site.url ?? "")}
              </a>
              <p className="text-xs text-muted-foreground">
                Published {site.published_at ? new Date(site.published_at).toLocaleString() : ""} · {siteSummary(site)}
              </p>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" size="sm" onClick={() => void copy(site)}>Copy link</Button>
                <Button variant="destructive" size="sm" disabled={revoke.isPending} onClick={() => void ask(site)}
                  aria-label={`Revoke ${siteLink(site.url ?? "")}`}>
                  Revoke
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

export default function ProjectSites() {
  const { projectId = "" } = useParams();
  const projects = useProjects();
  const project = projects.data?.workspaces.find((item) => item.id === projectId);
  const sites = useQuery({
    queryKey: ["code", "sites", projectId],
    queryFn: () => sitesApi<SiteList>(projectId, "?limit=100"),
    enabled: Boolean(project),
  });
  if (!projects.isLoading && projects.data && !project) {
    return (
      <div className="page-wrapper items-center justify-center gap-3 p-6 text-center">
        <p className="font-medium">This project is gone</p>
        <p className="text-sm text-muted-foreground">It was deleted, or it belongs to someone else.</p>
        <Link to="/code" className="text-sm text-brand underline">Back to your projects</Link>
      </div>
    );
  }
  const { draft, published } = splitSites(sites.data?.sites ?? []);
  return (
    <div className="page-wrapper">
      <PageHeader title={project ? `${project.name} sites` : "Project sites"}
        description="Publish the project's built dist/ folder as a site with its own link." />
      <div className="mx-auto w-full max-w-3xl flex-1 space-y-4 overflow-y-auto px-4 py-6 sm:px-6">
        <Link to={`/code/${encodeURIComponent(projectId)}`} className="inline-flex items-center gap-1 rounded text-sm text-brand underline focus-ring">
          <ArrowLeft className="size-4" aria-hidden /> Back to the project
        </Link>
        {!project || sites.isLoading ? (
          <p className="text-sm text-muted-foreground">Loading the project's sites…</p>
        ) : sites.error ? (
          <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
            <p>Could not load the project's sites: {problemText(sites.error)}</p>
            <Button variant="outline" size="sm" onClick={() => void sites.refetch()}>Try again</Button>
          </div>
        ) : (
          <>
            <Draft projectId={projectId} draft={draft} />
            <Published projectId={projectId} sites={published} />
          </>
        )}
      </div>
    </div>
  );
}
