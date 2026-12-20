/**
 * A project's GitHub repository: link it, import its base branch, see what a pull
 * request would propose, and save your own GitHub token. Pull requests themselves are
 * opened from the project's chat by MIZAN, and you are asked before each one.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { confirmDialog } from "@/components/ui/confirm";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { addToast } from "../../components/Toast";
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";
import { jsonBody, type Project, workspaceApi } from "../../features/code/projects";
import { SECRET_FIELD } from "../../utils/secretField";

interface Credentials {
  token: boolean;
  login: string | null;
  connector: boolean;
  app: boolean;
}

interface Changes {
  added: string[];
  modified: string[];
  deleted: string[];
  workflows: boolean;
}

async function githubApi<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await authFetch(`${config.API_URL}/github${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `GitHub request failed (${response.status})`);
  return body as T;
}

const problem = (title: string) => (error: unknown) =>
  addToast({ type: "error", title, description: error instanceof Error ? error.message : undefined });

export function GitHubDialog({ project, onClose, onSaved }: {
  project: Project | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  return (
    <Dialog open={project !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg">
        {project && <GitHubForm key={project.id} project={project} onClose={onClose} onSaved={onSaved} />}
      </DialogContent>
    </Dialog>
  );
}

function GitHubForm({ project, onClose, onSaved }: {
  project: Project;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [repo, setRepo] = useState(project.github?.repo ?? "");
  const [base, setBase] = useState(project.github?.base ?? "main");
  const [via, setVia] = useState<string>(project.github?.via ?? "");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const id = encodeURIComponent(project.id);
  const linked = Boolean(project.github);
  const { data: credentials, refetch: reloadCredentials } = useQuery({
    queryKey: ["github", "credentials"],
    queryFn: () => githubApi<Credentials>(""),
    retry: false,
  });
  const found = useQuery({
    queryKey: ["workspaces", project.id, "github-changes", project.github?.repo, project.github?.base],
    queryFn: () => workspaceApi<Changes>(`/${id}/github/changes`),
    enabled: linked,
    retry: false,
  });
  const changes = found.data ?? null;
  const changesNote = found.error instanceof Error ? found.error.message : "";
  const loadChanges = () => found.refetch();

  const save = async () => {
    setBusy(true);
    try {
      const github = repo.trim() ? { repo: repo.trim(), base: base.trim() || "main", ...(via ? { via } : {}) } : null;
      await workspaceApi(`/${id}`, jsonBody("PATCH", { github }));
      addToast({ type: "success", title: github ? `Linked to ${github.repo}` : "Repository unlinked" });
      onSaved();
    } catch (error) {
      problem("Could not save the repository")(error);
    } finally {
      setBusy(false);
    }
  };

  const importBase = async () => {
    const confirmed = await confirmDialog({
      title: `Import ${project.github?.repo}@${project.github?.base}?`,
      description: "The project's files are replaced by the branch's. A checkpoint is taken first, so you can restore them from Changes.",
      confirmLabel: "Import",
    });
    if (!confirmed) return;
    setBusy(true);
    try {
      const done = await workspaceApi<{ files: number; sha: string }>(`/${id}/github/import`, { method: "POST" });
      addToast({ type: "success", title: `Imported ${done.files} files`, description: `Base commit ${done.sha.slice(0, 7)}` });
      await loadChanges();
      onSaved();
    } catch (error) {
      problem("Could not import the branch")(error);
    } finally {
      setBusy(false);
    }
  };

  const saveToken = async () => {
    setBusy(true);
    try {
      const saved = await githubApi<{ login: string }>("/token", jsonBody("PUT", { token: token.trim() }));
      setToken("");
      addToast({ type: "success", title: `Token saved for ${saved.login}` });
      await reloadCredentials();
    } catch (error) {
      problem("Token not saved")(error);
    } finally {
      setBusy(false);
    }
  };

  const forgetToken = async () => {
    await githubApi("/token", { method: "DELETE" }).catch(problem("Token not removed"));
    await reloadCredentials();
  };

  const total = changes ? changes.added.length + changes.modified.length + changes.deleted.length : 0;

  return (
    <>
        <DialogHeader>
          <DialogTitle>GitHub for {project.name}</DialogTitle>
          <DialogDescription>
            Link a repository, import its base branch, then ask MIZAN in the project's chat to open a pull request.
            You are asked before every pull request, and the token never enters the sandbox.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-[2fr_1fr]">
            <div className="space-y-1">
              <Label htmlFor="gh-repo">Repository</Label>
              <Input id="gh-repo" value={repo} placeholder="owner/name" maxLength={140} onChange={(e) => setRepo(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="gh-base">Base branch</Label>
              <Input id="gh-base" value={base} maxLength={200} onChange={(e) => setBase(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1">
            <Label htmlFor="gh-via">Credential</Label>
            <select id="gh-via" className="input w-full" value={via} onChange={(e) => setVia(e.target.value)}>
              <option value="">Automatic: your token, then your GitHub connector, then MIZAN's App</option>
              <option value="token">Your token</option>
              <option value="connector">Your GitHub connector</option>
              <option value="app">MIZAN's GitHub App</option>
            </select>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => void save()} disabled={busy}>{repo.trim() ? "Save link" : "Unlink"}</Button>
            {linked && <Button variant="outline" onClick={() => void importBase()} disabled={busy}>Import base branch</Button>}
          </div>

          {linked && (
            <div className="rounded-lg border p-3 text-sm" aria-live="polite">
              {changes ? (
                total ? (
                  <>
                    <p className="font-medium">A pull request would propose {total} file{total === 1 ? "" : "s"}:</p>
                    <ul className="mt-1 max-h-40 overflow-y-auto font-mono text-xs">
                      {changes.added.map((p) => <li key={`a${p}`}>A {p}</li>)}
                      {changes.modified.map((p) => <li key={`m${p}`}>M {p}</li>)}
                      {changes.deleted.map((p) => <li key={`d${p}`}>D {p}</li>)}
                    </ul>
                    {changes.workflows && <p className="mt-1 text-xs text-muted-foreground">Includes GitHub Actions workflows: review them closely.</p>}
                  </>
                ) : (
                  <p className="text-muted-foreground">No changes since the import yet.</p>
                )
              ) : (
                <p className="text-muted-foreground">{changesNote || "Import the base branch to start."}</p>
              )}
            </div>
          )}

          <div className="space-y-1 border-t pt-3">
            <Label htmlFor="gh-token">Your GitHub token</Label>
            <p className="text-xs text-muted-foreground">
              {credentials?.login
                ? `Saved for ${credentials.login}. `
                : "None saved. A fine-grained token with Contents and Pull requests (read and write) on the repository is enough. "}
              {credentials?.connector ? "Your GitHub connector can also be used. " : ""}
              {credentials?.app ? "MIZAN's GitHub App is set up." : ""}
            </p>
            <div className="flex gap-2">
              <Input id="gh-token" type="password" {...SECRET_FIELD} value={token} placeholder="github_pat_…" onChange={(e) => setToken(e.target.value)} />
              <Button variant="outline" onClick={() => void saveToken()} disabled={busy || token.trim().length < 20}>Save</Button>
              {credentials?.login && <Button variant="ghost" onClick={() => void forgetToken()}>Remove</Button>}
            </div>
          </div>
        </div>

        <DialogFooter className="mt-2">
          <Button variant="outline" onClick={onClose}>Close</Button>
        </DialogFooter>
    </>
  );
}
