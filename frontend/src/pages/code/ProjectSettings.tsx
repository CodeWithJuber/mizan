/**
 * /code/:projectId/settings — a project's whole configuration (coding workspace FR-005):
 * name and goal, the defaults a chat turn on it uses, its cap per run, its rules (with a
 * box that tries one), its protected paths, its connectors, its instructions file and the
 * history of changes (FR-007). Each section saves on its own.
 */
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Plus, Trash2 } from "lucide-react";
import { PageHeader } from "../../app/PageHeader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { addToast } from "../../components/Toast";
import { PERMISSION_LABELS } from "../../components/PermissionModeSwitch";
import { useConnectorList } from "../../features/connectors/api";
import { KnowledgeManager } from "../../features/context/KnowledgeManager";
import {
  jsonBody, type Project, type ProjectDefaults, type ProjectRule, useProjects, useUpdateProject, workspaceApi,
  WorkspaceError,
} from "../../features/code/projects";
import { connectorsOff, instructionsMeter, ownRules, pathLines, withConnectorsOff, withOwnRules } from "../../features/code/settings";
import { PERMISSION_MODES } from "../../utils/agentActivity";
import { AGENT_EFFORTS } from "../../utils/agentSettings";

const field = "h-8 w-full rounded-lg border bg-background px-2 text-sm focus-ring";
const INSTRUCTION_FILES = ["AGENTS.md", "CLAUDE.md", "GEMINI.md"];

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

function useSave(projectId: string) {
  const update = useUpdateProject(projectId);
  const save = (body: Record<string, unknown>, what: string) =>
    update.mutate(body, {
      onSuccess: () => addToast({ type: "success", title: `${what} saved` }),
      onError: (problem) => addToast({
        type: "error",
        title: `Could not save ${what.toLowerCase()}`,
        description: problem instanceof Error ? problem.message : undefined,
      }),
    });
  return { save, saving: update.isPending };
}

function General({ project }: { project: Project }) {
  const { save, saving } = useSave(project.id);
  const [name, setName] = useState(project.name);
  const [goal, setGoal] = useState(project.goal ?? "");
  return (
    <Section id="settings-general" title="General" hint="The project's name, and what it is for: each answer's work is read against the goal.">
      <div className="space-y-1">
        <Label htmlFor="settings-name">Name</Label>
        <Input id="settings-name" value={name} maxLength={100} onChange={(event) => setName(event.target.value)} />
      </div>
      <div className="space-y-1">
        <Label htmlFor="settings-goal">Goal</Label>
        <Textarea id="settings-goal" value={goal} maxLength={1000} rows={2} placeholder="Empty: the first request of the project's chat is its goal."
          onChange={(event) => setGoal(event.target.value)} />
      </div>
      <Button variant="outline" size="sm" disabled={saving || !name.trim()} onClick={() => save({ name: name.trim(), goal: goal.trim() }, "General")}>
        Save
      </Button>
    </Section>
  );
}

function Defaults({ project }: { project: Project }) {
  const { save, saving } = useSave(project.id);
  const [defaults, setDefaults] = useState<ProjectDefaults>(project.defaults ?? {});
  const set = (key: keyof ProjectDefaults, value: string) =>
    setDefaults((current) => {
      const next = { ...current };
      if (value) (next as Record<string, string>)[key] = value;
      else delete next[key];
      return next;
    });
  return (
    <Section id="settings-defaults" title="Defaults" hint="What a message on this project runs with when it names none. A message's own choice always wins.">
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-1">
          <Label htmlFor="settings-model">Model</Label>
          <Input id="settings-model" value={defaults.model ?? ""} placeholder="The agent's own" maxLength={200}
            onChange={(event) => set("model", event.target.value.trim())} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="settings-effort">Effort</Label>
          <select id="settings-effort" className={field} value={defaults.effort ?? ""} onChange={(event) => set("effort", event.target.value)}>
            <option value="">The agent's own</option>
            {AGENT_EFFORTS.map((level) => <option key={level} value={level}>{level}</option>)}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="settings-mode">Permission mode</Label>
          <select id="settings-mode" className={field} value={defaults.permission_mode ?? ""} onChange={(event) => set("permission_mode", event.target.value)}>
            <option value="">The agent's own</option>
            {PERMISSION_MODES.map((mode) => <option key={mode} value={mode}>{PERMISSION_LABELS[mode].title}</option>)}
          </select>
        </div>
      </div>
      <Button variant="outline" size="sm" disabled={saving} onClick={() => save({ defaults }, "Defaults")}>Save</Button>
    </Section>
  );
}

function Budget({ project }: { project: Project }) {
  const { save, saving } = useSave(project.id);
  const [cap, setCap] = useState(project.run_usd ? String(project.run_usd) : "");
  const value = Number(cap);
  const valid = cap.trim() !== "" && Number.isFinite(value) && value >= 0.01 && value <= 100;
  return (
    <Section id="settings-budget" title="Cost cap per run" hint="Once a run on this project has spent this much, it reports what it did and stops. Your daily and monthly limits still apply.">
      <div className="flex flex-wrap items-end gap-2">
        <div className="space-y-1">
          <Label htmlFor="settings-cap">US dollars a run</Label>
          <Input id="settings-cap" inputMode="decimal" className="w-32" value={cap} placeholder="No cap"
            aria-describedby="settings-cap-hint" onChange={(event) => setCap(event.target.value)} />
        </div>
        <Button variant="outline" size="sm" disabled={saving || !valid} onClick={() => save({ run_usd: value }, "Cost cap")}>Save</Button>
        <Button variant="ghost" size="sm" disabled={saving || !project.run_usd} onClick={() => { setCap(""); save({ run_usd: null }, "Cost cap"); }}>
          Remove the cap
        </Button>
      </div>
      <p id="settings-cap-hint" className="text-xs text-muted-foreground">From $0.01 to $100.</p>
    </Section>
  );
}

const WORDS: Record<string, string> = {
  deny: "Denied by a rule",
  ask: "Asks you, by a rule",
  allow: "Allowed by a rule",
};

function Rules({ project }: { project: Project }) {
  const { save, saving } = useSave(project.id);
  // The connector switches are the Connectors section's; these are the rest.
  const [rules, setRules] = useState<ProjectRule[]>(() => ownRules(project.rules ?? []));
  const [tool, setTool] = useState("workspace_run");
  const [subject, setSubject] = useState("");
  const [answer, setAnswer] = useState("");
  const change = (index: number, patch: Partial<ProjectRule>) =>
    setRules((current) => current.map((rule, at) => (at === index ? { ...rule, ...patch } : rule)));
  const tryRule = async () => {
    const file = !/run|bash|sandbox|exec|test|lint|git/i.test(tool);
    try {
      const result = await workspaceApi<{ effect: string | null }>(
        `/${encodeURIComponent(project.id)}/rules/test`,
        jsonBody("POST", { tool, rules: withOwnRules(project.rules ?? [], rules), ...(file ? { path: subject } : { command: subject }) }),
      );
      setAnswer(result.effect ? WORDS[result.effect] : "No rule matches: the permission mode decides");
    } catch (problem) {
      setAnswer(problem instanceof WorkspaceError ? problem.message : "Could not try the rule");
    }
  };
  return (
    <Section id="settings-rules" title="Rules" hint="Allow, ask or deny a tool for matching commands or paths. Deny holds in every mode; the most restrictive matching rule wins.">
      {rules.length === 0 && <p className="text-sm text-muted-foreground">No rules: the permission mode decides every call.</p>}
      <ul className="space-y-2" aria-label="Project rules">
        {rules.map((rule, index) => (
          <li key={index} className="flex flex-wrap items-center gap-2">
            <select aria-label={`Rule ${index + 1} effect`} className={`${field} w-24`} value={rule.effect}
              onChange={(event) => change(index, { effect: event.target.value as ProjectRule["effect"] })}>
              <option value="allow">allow</option>
              <option value="ask">ask</option>
              <option value="deny">deny</option>
            </select>
            <Input aria-label={`Rule ${index + 1} tool`} className="w-44" value={rule.tool} maxLength={100} placeholder="workspace_run"
              onChange={(event) => change(index, { tool: event.target.value })} />
            <Input aria-label={`Rule ${index + 1} match`} className="min-w-40 flex-1" value={rule.match ?? "*"} maxLength={200} placeholder="git push*"
              onChange={(event) => change(index, { match: event.target.value })} />
            <Button variant="ghost" size="icon-sm" aria-label={`Remove rule ${index + 1}`} onClick={() => setRules((current) => current.filter((_, at) => at !== index))}>
              <Trash2 />
            </Button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button variant="ghost" size="sm" onClick={() => setRules((current) => [...current, { effect: "ask", tool: "workspace_run", match: "*" }])}>
          <Plus /> Add a rule
        </Button>
        <Button variant="outline" size="sm" disabled={saving || rules.some((rule) => !rule.tool.trim())}
          onClick={() => save({ rules: withOwnRules(project.rules ?? [], rules.map((rule) => ({ ...rule, match: rule.match?.trim() || "*" }))) }, "Rules")}>
          Save
        </Button>
      </div>
      <fieldset className="space-y-2 rounded-lg border p-3">
        <legend className="px-1 text-xs font-medium text-muted-foreground">Try the rules above, saved or not, with the connectors switched off below</legend>
        <div className="flex flex-wrap items-end gap-2">
          <Input aria-label="Tool to try" className="w-44" value={tool} onChange={(event) => setTool(event.target.value)} />
          <Input aria-label="Command or path to try" className="min-w-40 flex-1" value={subject} placeholder="git push origin main"
            onChange={(event) => setSubject(event.target.value)} />
          <Button variant="outline" size="sm" disabled={!tool.trim()} onClick={() => void tryRule()}>Try</Button>
        </div>
        <p aria-live="polite" className="text-sm">{answer}</p>
      </fieldset>
    </Section>
  );
}

function ProtectedPaths({ project }: { project: Project }) {
  const { save, saving } = useSave(project.id);
  const [text, setText] = useState((project.protected_paths ?? []).join("\n"));
  return (
    <Section id="settings-protected" title="Protected paths" hint="A change the agent makes to one of these asks you in every mode. One pattern a line; ! exempts. Empty protects nothing.">
      <Textarea aria-label="Protected path patterns" rows={5} className="font-mono text-xs" value={text} onChange={(event) => setText(event.target.value)} />
      <Button variant="outline" size="sm" disabled={saving} onClick={() => save({ protected_paths: pathLines(text) }, "Protected paths")}>Save</Button>
    </Section>
  );
}

function Connectors({ project }: { project: Project }) {
  const { save, saving } = useSave(project.id);
  const list = useConnectorList();
  const [off, setOff] = useState<string[]>(connectorsOff(project.rules ?? []));
  const connectors = list.data?.connectors ?? [];
  return (
    <Section id="settings-connectors" title="Connectors" hint="A connector switched off here gives no tool to runs on this project (kept as a deny rule).">
      {list.isLoading ? (
        <p className="text-sm text-muted-foreground">Loading your connectors…</p>
      ) : connectors.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No connectors yet. <Link to="/settings/connectors" className="text-brand underline">Add one in Settings → Connectors</Link>.
        </p>
      ) : (
        <ul className="divide-y rounded-lg border" aria-label="Connectors for this project">
          {connectors.map((connector) => {
            // Tools are named from the slug, so the switch's rule is too.
            const on = !off.includes(connector.slug);
            return (
              <li key={connector.id} className="flex items-center justify-between gap-3 px-3 py-2">
                <Label htmlFor={`connector-${connector.id}`} className="font-normal">{connector.name}</Label>
                <Switch id={`connector-${connector.id}`} checked={on}
                  onCheckedChange={(checked) => setOff((current) => checked ? current.filter((slug) => slug !== connector.slug) : [...current, connector.slug])} />
              </li>
            );
          })}
        </ul>
      )}
      <Button variant="outline" size="sm" disabled={saving || connectors.length === 0}
        onClick={() => save({ rules: withConnectorsOff(project.rules ?? [], off) }, "Connectors")}>
        Save
      </Button>
    </Section>
  );
}

function Instructions({ project }: { project: Project }) {
  const base = `/${encodeURIComponent(project.id)}`;
  const [file, setFile] = useState<{ path: string; sha: string; exists: boolean } | null>(null);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setProblem("");
    void (async () => {
      for (const path of INSTRUCTION_FILES) {
        try {
          const found = await workspaceApi<{ content: string; sha256: string }>(`${base}/file?path=${encodeURIComponent(path)}`);
          if (cancelled) return;
          setFile({ path, sha: found.sha256, exists: true });
          setText(found.content);
          return;
        } catch (error) {
          // Only "no such file" moves on to the next name; anything else would offer to
          // create a file that may well exist.
          if (error instanceof WorkspaceError && error.status === 404) continue;
          if (!cancelled) setProblem(error instanceof Error ? error.message : "The request failed");
          return;
        }
      }
      if (!cancelled) setFile({ path: "AGENTS.md", sha: "", exists: false });
    })();
    return () => {
      cancelled = true;
    };
  }, [base, attempt]);
  const meter = instructionsMeter(text);
  const write = async () => {
    if (!file) return;
    setSaving(true);
    try {
      const saved = await workspaceApi<{ sha256: string }>(`${base}/file`, jsonBody("PUT", { path: file.path, content: text, expected_sha256: file.sha }));
      setFile({ ...file, sha: saved.sha256, exists: true });
      addToast({ type: "success", title: `${file.path} saved` });
    } catch (problem) {
      addToast({ type: "error", title: `Could not save ${file.path}`, description: problem instanceof Error ? problem.message : undefined });
    } finally {
      setSaving(false);
    }
  };
  return (
    <Section id="settings-instructions" title="Instructions"
      hint="The project's own rules for the agent, read before each run. The first 8 KB reach the agent; the rest is cut.">
      {problem ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <p>Could not read the project's instructions file: {problem}</p>
          <Button variant="outline" size="sm" onClick={() => setAttempt((value) => value + 1)}>Try again</Button>
        </div>
      ) : !file ? (
        <p className="text-sm text-muted-foreground">Looking for the project's instructions file…</p>
      ) : (
        <>
          <p className="text-xs text-muted-foreground">
            {file.exists ? <>Editing <code>{file.path}</code>.</> : <>No instructions file yet: saving creates <code>AGENTS.md</code>.</>}
          </p>
          <Textarea aria-label={`${file.path} contents`} rows={8} className="font-mono text-xs" value={text} onChange={(event) => setText(event.target.value)} />
          <div className="flex items-center gap-2 text-xs">
            <span className="inline-flex h-1.5 w-24 overflow-hidden rounded-full bg-muted" aria-hidden>
              <span className={meter.cut ? "h-full bg-warning" : "h-full bg-primary"} style={{ width: `${Math.round(meter.share * 100)}%` }} />
            </span>
            <span className={meter.cut ? "text-warning" : "text-muted-foreground"}>
              {meter.bytes.toLocaleString()} of {meter.limit.toLocaleString()} bytes{meter.cut ? ": the end will be cut" : ""}
            </span>
          </div>
          <Button variant="outline" size="sm" disabled={saving} onClick={() => void write()}>Save</Button>
        </>
      )}
    </Section>
  );
}

function History({ projectId }: { projectId: string }) {
  const history = useQuery({
    queryKey: ["code", "settings-history", projectId],
    queryFn: () => workspaceApi<{ changes: { fields: string[]; at: string }[] }>(`/${encodeURIComponent(projectId)}/settings/history`),
  });
  const changes = history.data?.changes ?? [];
  return (
    <Section id="settings-history" title="History" hint="Each change to these settings, from your signed receipts: which settings changed and when, never their values.">
      {changes.length === 0 ? (
        <p className="text-sm text-muted-foreground">{history.isLoading ? "Loading…" : "No changes yet."}</p>
      ) : (
        <ul className="space-y-1 text-sm" aria-label="Settings changes">
          {changes.map((change, index) => (
            <li key={`${change.at}-${index}`} className="flex flex-wrap gap-x-2">
              <span className="text-muted-foreground">{new Date(change.at).toLocaleString()}</span>
              <span>{change.fields.join(", ")}</span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

export default function ProjectSettings() {
  const { projectId = "" } = useParams();
  const { data, isLoading } = useProjects();
  const project = data?.workspaces.find((item) => item.id === projectId);
  if (!isLoading && data && !project) {
    return (
      <div className="page-wrapper items-center justify-center gap-3 p-6 text-center">
        <p className="font-medium">This project is gone</p>
        <p className="text-sm text-muted-foreground">It was deleted, or it belongs to someone else.</p>
        <Link to="/code" className="text-sm text-brand underline">Back to your projects</Link>
      </div>
    );
  }
  return (
    <div className="page-wrapper">
      <PageHeader title={project ? `${project.name} settings` : "Project settings"} description="How runs on this project behave. Each section saves on its own." />
      <div className="mx-auto w-full max-w-3xl flex-1 space-y-4 overflow-y-auto px-4 py-6 sm:px-6">
        <Link to={`/code/${encodeURIComponent(projectId)}`} className="inline-flex items-center gap-1 rounded text-sm text-brand underline focus-ring">
          <ArrowLeft className="size-4" aria-hidden /> Back to the project
        </Link>
        {!project ? (
          <p className="text-sm text-muted-foreground">Loading the project…</p>
        ) : (
          <>
            <General project={project} />
            <Defaults project={project} />
            <Budget project={project} />
            {/* Each keyed on its own saved part: it reloads when that part changes on the server,
                and saving the other section leaves its unsaved edits alone. */}
            <Rules key={JSON.stringify(ownRules(project.rules ?? []))} project={project} />
            <ProtectedPaths project={project} />
            <Connectors key={connectorsOff(project.rules ?? []).join(",")} project={project} />
            <Instructions project={project} />
            <Section
              id="settings-files"
              title="Files for this project"
              hint="PDF, Word, Markdown, CSV and text files MIZAN reads in chats on this project only, and cites. They go when the project does."
            >
              <KnowledgeManager scope={`project:${project.id}`} bare />
            </Section>
            <Section id="settings-network" title="Network" hint="Where commands in the project's sandbox may connect.">
              <p className="text-sm text-muted-foreground">
                The sandbox's allowed hosts are the same for every project and are set by the server's administrator.
              </p>
            </Section>
            <History projectId={project.id} />
          </>
        )}
      </div>
    </div>
  );
}
