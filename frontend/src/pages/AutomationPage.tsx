/**
 * Automation Page (Qadr - قَدَر - Predestination/Scheduling)
 * Task scheduling, webhooks, and proactive automation
 */

import { useState, useEffect, useCallback } from "react";
import type { ApiClient, PageProps, ScheduledJob, Webhook } from "../types";
import { SkeletonCard } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { confirmDialog } from "@/components/ui/confirm";
import {
  JobProjectFields,
  NO_JOB_PROJECT,
  jobProjectBody,
  type JobProject,
} from "../features/code/JobProject";
import { useProjects } from "../features/code/projects";
import { JobCopiesDialog } from "../features/automation/JobCopiesDialog";
import { JobProjectDialog, type JobWithProject } from "../features/automation/JobProjectDialog";
import { AgentSelect, useAgentChoices } from "../features/automation/AgentSelect";
import { RunHistory } from "../features/automation/RunHistory";
import { SchedulePicker } from "../features/automation/SchedulePicker";
import { jobRuns } from "../features/automation/runs";
import { browserZone, cronProblem, describeJob } from "../features/automation/schedule";
import { detailMessage } from "../features/compare/logic";
import { ApiError } from "../hooks/useApi";
import { useIsAdmin, useMe } from "../app/auth";

const PAGE = 100;

/** The server's own words for a refusal (a typed code's message), else the error's. */
function refusal(error: unknown): string {
  if (error instanceof ApiError) return detailMessage(error.detail) ?? error.message;
  return error instanceof Error ? error.message : "";
}

/** One job's last runs, loaded when opened (`GET /api/automation/jobs/{id}/runs`). */
function JobRunHistory({ api, job }: { api: ApiClient; job: ScheduledJob }) {
  const load = useCallback(
    async () => jobRuns(await api.get(`/automation/jobs/${encodeURIComponent(job.id)}/runs`)),
    [api, job.id],
  );
  return <RunHistory load={load} label={`Last runs of ${job.name}`} />;
}

/** The full address to give another service for a webhook's route. */
function webhookUrl(path: string): string {
  try {
    return new URL(path, window.location.origin).toString();
  } catch {
    return path;
  }
}

export default function AutomationPage({ api, addTerminalLine }: PageProps) {
  const { addToast } = useToast();
  const [activeTab, setActiveTab] = useState("jobs");
  const [jobs, setJobs] = useState<ScheduledJob[]>([]);
  const [jobTotal, setJobTotal] = useState(0);
  const [maxJobs, setMaxJobs] = useState<number | null>(null);
  // The least minutes between two runs the server allows you (null: none, administrators).
  const [minInterval, setMinInterval] = useState<number | null>(null);
  const [moreFailed, setMoreFailed] = useState(false);
  const [webhooks, setWebhooks] = useState<Webhook[]>([]);
  const { agents, failed: agentsFailed } = useAgentChoices(api);
  const isAdmin = useIsAdmin();
  // The person's own clock: the picker writes cron on it and the job keeps it as `tz`.
  const [zone] = useState(browserZone);
  // The jobs whose last runs are open.
  const [runsOpen, setRunsOpen] = useState<Set<string>>(() => new Set());
  const [showAddJob, setShowAddJob] = useState(false);
  const [showAddWebhook, setShowAddWebhook] = useState(false);
  const [newJob, setNewJob] = useState({
    name: "",
    cron: "0 9 * * *",
    task: "",
    agent_id: "",
  });
  const [jobProject, setJobProject] = useState<JobProject>(NO_JOB_PROJECT);
  // The job whose old copies are being reviewed ("Delete old copies"), if any.
  const [copiesOf, setCopiesOf] = useState<{ id: string; name: string } | null>(null);
  const [projectOf, setProjectOf] = useState<JobWithProject | null>(null);
  const { data: me } = useMe();
  const { data: projectList } = useProjects();
  const projectNames = new Map(
    (projectList?.workspaces ?? []).map((project) => [project.id, project.name]),
  );
  const [newWebhook, setNewWebhook] = useState({
    name: "",
    task_template: "",
    agent_id: "",
    signed: true,
  });
  // A new webhook's secret, shown this once: the server masks it from then on.
  const [createdSecret, setCreatedSecret] = useState<{
    name: string;
    url: string;
    secret: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const cronError = cronProblem(newJob.cron);

  const loadJobs = useCallback(async () => {
    try {
      const data = await api.get(`/automation/jobs?limit=${PAGE}`);
      setJobs((data.jobs as ScheduledJob[]) || []);
      setJobTotal(typeof data.total === "number" ? data.total : 0);
      setMaxJobs(typeof data.max_jobs === "number" ? data.max_jobs : null);
      setMinInterval(typeof data.min_interval_minutes === "number" ? data.min_interval_minutes : null);
      setMoreFailed(false);
      return true;
    } catch {
      return false;
    }
  }, [api]);

  const loadMoreJobs = async () => {
    setMoreFailed(false);
    try {
      const data = await api.get(`/automation/jobs?limit=${PAGE}&offset=${jobs.length}`);
      const page = (data.jobs as ScheduledJob[]) || [];
      setJobs((known) => [...known, ...page.filter((job) => !known.some((item) => item.id === job.id))]);
      if (typeof data.total === "number") setJobTotal(data.total);
    } catch {
      setMoreFailed(true);
    }
  };

  const loadWebhooks = useCallback(async () => {
    try {
      const data = await api.get("/automation/webhooks");
      setWebhooks((data.webhooks as Webhook[]) || []);
      return true;
    } catch {
      return false;
    }
  }, [api]);

  // Webhooks are an administrator's (the server refuses anyone else): only they load them.
  const fetchAll = useCallback(async () => {
    const [jobsOk, whOk] = await Promise.all([loadJobs(), isAdmin ? loadWebhooks() : Promise.resolve(false)]);
    return !jobsOk && (!isAdmin || !whOk);
  }, [isAdmin, loadJobs, loadWebhooks]);

  useEffect(() => {
    let live = true;
    void fetchAll().then((failed) => {
      if (!live) return;
      setLoadError(failed);
      setLoading(false);
    });
    return () => {
      live = false;
    };
  }, [fetchAll]);

  const reload = async () => {
    setLoading(true);
    setLoadError(false);
    setLoadError(await fetchAll());
    setLoading(false);
  };

  // Only an administrator has the Webhooks tab: anyone else is on the jobs.
  const shownTab = isAdmin ? activeTab : "jobs";

  const resetJobForm = () => {
    setNewJob({ name: "", cron: "0 9 * * *", task: "", agent_id: "" });
    setJobProject(NO_JOB_PROJECT);
  };

  const toggleRuns = (jobId: string) =>
    setRunsOpen((open) => {
      const next = new Set(open);
      if (next.has(jobId)) next.delete(jobId);
      else next.add(jobId);
      return next;
    });

  const agentName = (agentId: string | undefined) =>
    agentId ? (agents.find((agent) => agent.id === agentId)?.name ?? "an agent no longer yours") : "your default agent";

  const addJob = async () => {
    if (cronError) return;
    try {
      await api.post("/automation/jobs", { ...newJob, tz: zone, ...jobProjectBody(jobProject) });
      addToast({ type: "success", title: "Job created" });
      addTerminalLine?.(`Job created: ${newJob.name}`, "gold");
      setShowAddJob(false);
      resetJobForm();
      loadJobs();
    } catch (e) {
      // A typed refusal (job_limit, an agent not yours) says what to do in its message.
      addToast({
        type: "error",
        title: "Could not create the job",
        description: refusal(e) || "Check your connection, then try again.",
      });
      addTerminalLine?.("Failed to create job", "error");
    }
  };

  const removeJob = async (jobId: string) => {
    if (!(await confirmDialog({ title: "Delete this scheduled job?", destructive: true }))) return;
    try {
      await api.del(`/automation/jobs/${jobId}`);
      addToast({ type: "success", title: "Job deleted" });
      addTerminalLine?.("Job removed", "gold");
      loadJobs();
    } catch (e) {
      addToast({
        type: "error",
        title: (e as Error).message || "Could not delete the job",
      });
      addTerminalLine?.("Failed to remove job", "error");
    }
  };

  const toggleJob = async (jobId: string, currentlyEnabled: boolean) => {
    try {
      await api.patch(`/automation/jobs/${jobId}`, {
        enabled: !currentlyEnabled,
      });
      addToast({
        type: "success",
        title: currentlyEnabled ? "Job paused" : "Job resumed",
      });
      loadJobs();
    } catch (e) {
      addToast({
        type: "error",
        title: (e as Error).message || "Could not update the job",
      });
    }
  };

  const addWebhookHandler = async () => {
    try {
      const made = await api.post("/automation/webhooks", newWebhook);
      addToast({ type: "success", title: "Webhook created" });
      addTerminalLine?.(`Webhook created: ${newWebhook.name}`, "gold");
      if (typeof made.secret === "string" && made.secret) {
        setCreatedSecret({
          name: String(made.name ?? newWebhook.name),
          url: webhookUrl(String(made.path ?? "")),
          secret: made.secret,
        });
      }
      setShowAddWebhook(false);
      setActiveTab("webhooks");
      setNewWebhook({ name: "", task_template: "", agent_id: "", signed: true });
      loadWebhooks();
    } catch (e) {
      addToast({
        type: "error",
        title: (e as Error).message || "Could not create the webhook",
      });
      addTerminalLine?.("Failed to create webhook", "error");
    }
  };

  const copyText = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      addToast({ type: "success", title: "Copied" });
    } catch {
      addToast({ type: "error", title: "Could not copy to the clipboard" });
    }
  };

  const openAddJob = () => {
    resetJobForm();
    setShowAddJob(true);
  };

  return (
    <div className="page-wrapper">
      <div className="page-header">
        <div>
          <h2 className="page-title">Automation</h2>
          <p className="page-description">
            قَدَر (Qadr) — Scheduling and webhooks
          </p>
        </div>
        <div className="flex gap-2 flex-wrap">
          <button className="btn-gold btn-sm min-h-[44px]" onClick={openAddJob}>
            + Add Job
          </button>
          {isAdmin && (
            <button
              className="btn-secondary btn-sm min-h-[44px]"
              onClick={() => setShowAddWebhook(true)}
            >
              + Add Webhook
            </button>
          )}
        </div>
      </div>

      <div className="quran-quote">
        "Indeed, all things We created with predestination (Qadr)" — Quran 54:49
      </div>

      <div className="tab-bar">
        {[
          { id: "jobs", label: "Scheduled Jobs" },
          ...(isAdmin ? [{ id: "webhooks", label: "Webhooks" }] : []),
        ].map((tab) => (
          <button
            key={tab.id}
            className={`tab ${shownTab === tab.id ? "active" : ""}`}
            onClick={() => setActiveTab(tab.id)}
            aria-selected={shownTab === tab.id}
            role="tab"
          >
            {tab.label}
          </button>
        ))}
      </div>

      {loading && (
        <div className="p-5" aria-live="polite">
          <SkeletonCard count={2} />
        </div>
      )}

      <div className="page-body">
        {!loading && loadError && (
          <div className="empty-state">
            <div className="empty-arabic">قدر</div>
            <div className="empty-text">Could not load automations</div>
            <div className="empty-sub">
              Check your connection, then try again.
            </div>
            <button
              className="btn-gold btn-sm min-h-[44px] mt-3"
              onClick={() => {
                void reload();
              }}
            >
              Try again
            </button>
          </div>
        )}
        {!loadError && shownTab === "jobs" && (
          <>
            {jobs.length === 0 && (
              <div className="empty-state">
                <div className="empty-arabic">قدر</div>
                <div className="empty-text">No scheduled jobs</div>
                <div className="empty-sub">
                  Run a task on a schedule, as you: choose + Add Job.
                </div>
              </div>
            )}
            {jobs.map((job) => (
              <div key={job.id} className="memory-item">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center mb-2">
                  <div className="flex items-center gap-3 flex-1 min-w-0">
                    <div
                      className={`w-8 h-8 rounded-full flex items-center justify-center text-sm shrink-0
                      ${
                        job.enabled
                          ? "bg-emerald-500/15 border border-emerald-500/30"
                          : "bg-gray-200 dark:bg-zinc-700 border border-gray-300 dark:border-zinc-600"
                      }`}
                    >
                      {job.enabled ? "⏱" : "⏸"}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-semibold text-foreground truncate">
                        {job.name}
                      </div>
                      <div className="text-2xs text-mizan-gold truncate" title={job.cron}>
                        {describeJob(job.cron, job.tz, zone)}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <div className="text-left sm:text-right">
                      <div className="text-2xs font-mono text-muted-foreground/80">
                        Runs: {job.run_count}
                      </div>
                      <div className="text-2xs font-mono text-muted-foreground/80">
                        Next:{" "}
                        {job.next_run
                          ? new Date(job.next_run).toLocaleString()
                          : "Not scheduled yet."}
                      </div>
                    </div>
                    <button
                      className="btn-secondary btn-sm min-h-[44px]"
                      aria-expanded={runsOpen.has(job.id)}
                      aria-controls={`job-runs-${job.id}`}
                      onClick={() => toggleRuns(job.id)}
                    >
                      Runs
                    </button>
                    <button
                      className="btn-secondary btn-sm min-h-[44px]"
                      onClick={() => toggleJob(job.id, job.enabled)}
                      title={job.enabled ? "Pause job" : "Resume job"}
                    >
                      {job.enabled ? "Pause" : "Resume"}
                    </button>
                    {me?.user_id && me.user_id === job.owner_id && (
                      <button
                        className="btn-secondary btn-sm min-h-[44px]"
                        onClick={() => setProjectOf(job)}
                        title="Choose the project this job works on"
                      >
                        Change project
                      </button>
                    )}
                    {job.fresh_copy && job.workspace_id && me?.user_id === job.owner_id && (
                      <button
                        className="btn-secondary btn-sm min-h-[44px]"
                        onClick={() => setCopiesOf({ id: job.id, name: job.name })}
                        title="Delete the copies this job's runs made, except the newest"
                      >
                        Delete old copies
                      </button>
                    )}
                    <button
                      className="btn-danger btn-sm min-h-[44px]"
                      onClick={() => removeJob(job.id)}
                    >
                      Remove
                    </button>
                  </div>
                </div>
                <div className="detail-panel font-mono text-xs text-muted-foreground wrap-break-word">
                  Task: {job.task}
                </div>
                <div className="text-2xs text-muted-foreground mt-1">
                  Done by {agentName(job.agent_id)}
                </div>
                {job.workspace_id && (
                  <div className="text-2xs text-muted-foreground mt-1">
                    {job.fresh_copy ? "On a fresh copy of " : "On "}
                    {projectList
                      ? (projectNames.get(job.workspace_id) ?? "a project that is no longer listed")
                      : "a project"}
                  </div>
                )}
                {job.note && (
                  <div className="text-2xs text-muted-foreground mt-1">{job.note}</div>
                )}
                {runsOpen.has(job.id) && (
                  <div id={`job-runs-${job.id}`}>
                    <JobRunHistory api={api} job={job} />
                  </div>
                )}
              </div>
            ))}
            {jobs.length < jobTotal && (
              <div className="flex flex-wrap items-center gap-2 mt-2">
                <button className="btn-secondary btn-sm min-h-[44px]" onClick={() => void loadMoreJobs()}>
                  Show more ({jobTotal - jobs.length} left)
                </button>
                {moreFailed && (
                  <span className="text-xs text-muted-foreground" aria-live="polite">
                    More could not be loaded. Check your connection, then try again.
                  </span>
                )}
              </div>
            )}
          </>
        )}

        {!loadError && shownTab === "webhooks" && (
          <>
            {createdSecret && (
              <div className="detail-panel mb-3" aria-live="polite">
                <div className="text-sm font-semibold text-foreground">
                  Signing secret for {createdSecret.name}
                </div>
                <div className="text-2xs text-muted-foreground mt-1">
                  This is the only time MIZAN shows it. Give it to the service
                  that calls this webhook: each call must carry an HMAC-SHA256
                  of its body in X-Mizan-Signature (GitHub's
                  X-Hub-Signature-256 works too).
                </div>
                <code className="block font-mono text-xs text-foreground break-all mt-2">
                  {createdSecret.secret}
                </code>
                <div className="flex gap-2 flex-wrap mt-2">
                  <button
                    className="btn-secondary btn-sm min-h-[44px]"
                    onClick={() => copyText(createdSecret.secret)}
                  >
                    Copy secret
                  </button>
                  <button
                    className="btn-secondary btn-sm min-h-[44px]"
                    onClick={() => copyText(createdSecret.url)}
                  >
                    Copy URL
                  </button>
                  <button
                    className="btn-ghost btn-sm min-h-[44px]"
                    onClick={() => setCreatedSecret(null)}
                  >
                    I saved it
                  </button>
                </div>
              </div>
            )}
            {webhooks.length === 0 && (
              <div className="empty-state">
                <div className="empty-arabic">خطاف</div>
                <div className="empty-text">No webhooks configured</div>
                <div className="empty-sub">
                  Create webhook endpoints for event-driven automation
                </div>
              </div>
            )}
            {webhooks.map((wh) => (
              <div key={wh.id} className="memory-item">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
                  <div className="flex items-center gap-3 flex-1 min-w-0">
                    <div className="w-8 h-8 rounded-full bg-blue-500/15 border border-blue-500/30 flex items-center justify-center text-sm shrink-0">
                      🔗
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-semibold text-foreground truncate">
                        {wh.name}
                      </div>
                      <div className="text-2xs font-mono text-blue-500 dark:text-blue-400 break-all">
                        {wh.path}
                      </div>
                      <div className="text-2xs text-muted-foreground">
                        {wh.signed
                          ? "Signed: each call must carry its secret's signature"
                          : "Not signed: runs only with an administrator's sign-in"}
                      </div>
                      {wh.note && (
                        <div className="text-2xs text-muted-foreground">{wh.note}</div>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-3 flex-wrap">
                    <div className="text-2xs font-mono text-muted-foreground/80 shrink-0">
                      Triggered: {wh.trigger_count}x
                    </div>
                    <button
                      className="btn-secondary btn-sm min-h-[44px] shrink-0"
                      onClick={() => copyText(webhookUrl(wh.path))}
                    >
                      Copy URL
                    </button>
                    <button
                      className="btn-sm min-h-[44px] shrink-0 px-3 rounded-lg text-xs font-medium text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-500/10 transition-colors"
                      onClick={async () => {
                        if (!(await confirmDialog({ title: `Delete webhook "${wh.name}"?`, destructive: true })))
                          return;
                        try {
                          await api.del(`/automation/webhooks/${wh.id}`);
                          setWebhooks((prev) =>
                            prev.filter((w) => w.id !== wh.id),
                          );
                          addToast({
                            type: "success",
                            title: "Webhook deleted",
                          });
                        } catch {
                          addToast({
                            type: "error",
                            title: "Delete failed",
                            description: "Could not delete the webhook.",
                          });
                        }
                      }}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </>
        )}
      </div>

      {showAddJob && (
        <div
          className="modal-overlay"
          onClick={async () => {
            const dirty =
              newJob.name.trim() ||
              newJob.task.trim() ||
              newJob.agent_id ||
              jobProject.workspace_id;
            if (
              !dirty ||
              await confirmDialog({ title: "Discard this unfinished job?", confirmLabel: "Discard" })
            ) {
              setShowAddJob(false);
            }
          }}
        >
          <div
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="schedule-job-title"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-title">
              <span className="font-arabic text-2xl text-mizan-gold">قدر</span>
              <span id="schedule-job-title">Schedule New Job</span>
            </div>
            {maxJobs !== null && (
              <p className="text-2xs text-muted-foreground -mt-2 mb-3">
                It runs as you, on your clock ({zone}). Each person may keep up to {maxJobs} scheduled jobs.
              </p>
            )}

            <div className="form-group">
              <label className="form-label" htmlFor="job-name">
                Job Name
              </label>
              <input
                id="job-name"
                className="form-input"
                placeholder="e.g., Morning Briefing"
                value={newJob.name}
                onChange={(e) => setNewJob({ ...newJob, name: e.target.value })}
              />
            </div>

            <div className="form-group">
              <SchedulePicker
                cron={newJob.cron}
                zone={zone}
                minInterval={minInterval}
                onChange={(cron) => setNewJob({ ...newJob, cron })}
              />
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="job-task">
                Task Description
              </label>
              <textarea
                id="job-task"
                className="form-input min-h-[60px] resize-y"
                placeholder="What should the agent do?"
                value={newJob.task}
                onChange={(e) => setNewJob({ ...newJob, task: e.target.value })}
              />
            </div>

            <div className="form-group">
              <AgentSelect
                id="job-agent"
                label="Agent that does it"
                value={newJob.agent_id}
                onChange={(agent_id) => setNewJob({ ...newJob, agent_id })}
                agents={agents}
                failed={agentsFailed}
              />
            </div>

            <div className="form-group">
              <JobProjectFields
                idPrefix="job"
                value={jobProject}
                onChange={setJobProject}
              />
            </div>

            <div className="modal-footer">
              <button
                className="btn-secondary min-h-[44px]"
                onClick={() => setShowAddJob(false)}
              >
                Cancel
              </button>
              <button
                className="btn-gold min-h-[44px]"
                onClick={addJob}
                disabled={!newJob.name || !newJob.task || !!cronError}
                title={
                  !newJob.name
                    ? "Enter a job name first"
                    : !newJob.task
                      ? "Enter a task first"
                      : cronError
                        ? "Fix the schedule"
                        : ""
                }
              >
                Create Job
              </button>
            </div>
          </div>
        </div>
      )}

      {showAddWebhook && (
        <div
          className="modal-overlay"
          onClick={async () => {
            const dirty =
              newWebhook.name.trim() ||
              newWebhook.task_template.trim() ||
              newWebhook.agent_id;
            if (
              !dirty ||
              await confirmDialog({ title: "Discard this unfinished webhook?", confirmLabel: "Discard" })
            ) {
              setShowAddWebhook(false);
            }
          }}
        >
          <div
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="create-webhook-title"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-title">
              <span className="font-arabic text-2xl text-mizan-gold">خطاف</span>
              <span id="create-webhook-title">Create Webhook</span>
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="webhook-name">
                Webhook Name
              </label>
              <input
                id="webhook-name"
                className="form-input"
                placeholder="e.g., GitHub Push Handler"
                value={newWebhook.name}
                onChange={(e) =>
                  setNewWebhook({ ...newWebhook, name: e.target.value })
                }
              />
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="webhook-task">
                Task Template
              </label>
              <textarea
                id="webhook-task"
                className="form-input min-h-[60px] resize-y"
                placeholder="e.g., Process push event from {repo} by {sender}"
                value={newWebhook.task_template}
                onChange={(e) =>
                  setNewWebhook({
                    ...newWebhook,
                    task_template: e.target.value,
                  })
                }
              />
              <div className="text-2xs text-muted-foreground/80 mt-1">
                Use {"{key}"} placeholders for webhook payload values
              </div>
            </div>

            <div className="form-group">
              <AgentSelect
                id="webhook-agent"
                label="Agent that does it"
                value={newWebhook.agent_id}
                onChange={(agent_id) => setNewWebhook({ ...newWebhook, agent_id })}
                agents={agents}
                failed={agentsFailed}
              />
            </div>

            <div className="form-group">
              <label
                className="text-sm text-foreground flex items-center gap-2 min-h-[44px]"
                htmlFor="webhook-signed"
              >
                <input
                  id="webhook-signed"
                  type="checkbox"
                  className="size-5"
                  checked={newWebhook.signed}
                  onChange={(e) =>
                    setNewWebhook({ ...newWebhook, signed: e.target.checked })
                  }
                />
                Sign calls with a secret (recommended)
              </label>
              <div className="text-2xs text-muted-foreground/80 mt-1">
                {newWebhook.signed
                  ? "MIZAN makes a secret and shows it once. Other services (GitHub, a CI) can then call the webhook without signing in."
                  : "Without a secret the webhook runs only for a caller with an administrator's sign-in."}
              </div>
            </div>

            <div className="modal-footer">
              <button
                className="btn-secondary min-h-[44px]"
                onClick={() => setShowAddWebhook(false)}
              >
                Cancel
              </button>
              <button
                className="btn-gold min-h-[44px]"
                onClick={addWebhookHandler}
                disabled={!newWebhook.name || !newWebhook.task_template}
                title={
                  !newWebhook.name
                    ? "Enter a webhook name first"
                    : !newWebhook.task_template
                      ? "Enter a task template first"
                      : ""
                }
              >
                Create Webhook
              </button>
            </div>
          </div>
        </div>
      )}

      {projectOf && (
        <JobProjectDialog
          api={api}
          job={projectOf}
          onClose={() => setProjectOf(null)}
          onSaved={() => void loadJobs()}
        />
      )}

      {copiesOf && (
        <JobCopiesDialog
          api={api}
          job={copiesOf}
          onClose={() => setCopiesOf(null)}
        />
      )}
    </div>
  );
}
