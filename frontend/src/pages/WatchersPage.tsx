/**
 * Muraqabah: watchers that work for you and judge when to interrupt.
 * Your place sets the prayer times; nothing is delivered from 5 minutes
 * before each adhan until 20 after (Jumu'ah: 30 before Dhuhr to 60 after).
 * "Useful" and "Not now" on each notice teach MIZAN when to interrupt you.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { ApiClient } from "../types";
import { useToast } from "../components/Toast";
import { confirmDialog } from "../components/ui/confirm";
import { AgentSelect, useAgentChoices } from "../features/automation/AgentSelect";
import { RunHistory } from "../features/automation/RunHistory";
import { watcherRuns } from "../features/automation/runs";
import {
  PRAYERS,
  STATUS_LABELS,
  localTime,
  triggerFrom,
  usefulShare,
  type Overview,
  type TriggerForm,
} from "../utils/muraqabah.ts";

interface Notice {
  id: string;
  kind: string;
  text: string;
  status: string;
  created: string;
}

const TASKS = [
  { key: "ayah_of_the_day", label: "Ayah of the day, with the Hijri date" },
  { key: "morning_brief", label: "Morning brief: today's calendar, to-dos and prayer times" },
  { key: "remind", label: "A reminder (your words)" },
  { key: "ask", label: "Ask MIZAN each time (for example \"today's hadith from Riyad as-Salihin\")" },
];

// Tasks MIZAN does itself, with no agent: a built-in or a reminder in the person's words.
const BUILT_IN = new Set(["ayah_of_the_day", "morning_brief"]);
const NAMES: Record<string, string> = { ayah_of_the_day: "Ayah of the day", morning_brief: "Morning brief" };
// Mirrors the server's `muraqabah.by_agent`: a page watcher only compares the page.
const byAgent = (watcher: { task: string; trigger: { kind: string } }) =>
  watcher.trigger.kind !== "page" && !BUILT_IN.has(watcher.task) && !watcher.task.startsWith("remind:");

/** One watcher's last firings, loaded when opened (`GET /api/muraqabah/watchers/{id}/runs`). */
function WatcherRunHistory({ api, id, title }: { api: ApiClient; id: string; title: string }) {
  const load = useCallback(
    async () => watcherRuns(await api.get(`/muraqabah/watchers/${encodeURIComponent(id)}/runs`)),
    [api, id],
  );
  return <RunHistory load={load} label={`Last runs of ${title}`} />;
}

export default function WatchersPage({ api }: { api: ApiClient }) {
  const { addToast } = useToast();
  const [data, setData] = useState<Overview | null>(null);
  const [notices, setNotices] = useState<Notice[]>([]);
  const [city, setCity] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState("");
  const [taskKind, setTaskKind] = useState("ayah_of_the_day");
  const [taskText, setTaskText] = useState("");
  const [always, setAlways] = useState(false);
  const [goalOf, setGoalOf] = useState<{ id: string; text: string } | null>(null);
  const [agentId, setAgentId] = useState("");
  const [agentOf, setAgentOf] = useState<{ id: string; agent: string } | null>(null);
  const [runsOpen, setRunsOpen] = useState<Set<string>>(() => new Set());
  const { agents, failed: agentsFailed } = useAgentChoices(api);
  // A watcher named in the address (the chat card's Open): scrolled to and marked.
  const [params] = useSearchParams();
  const picked = params.get("watcher");
  const pickedSeen = useRef<string | null>(null);
  const [form, setForm] = useState<TriggerForm>({
    kind: "prayer", time: "08:00", prayer: "fajr", offset: 20, days: "13, 14, 15", url: "", hours: 6,
  });

  const load = useCallback(async () => {
    try {
      setData((await api.get("/muraqabah")) as unknown as Overview);
      setNotices(((await api.get("/muraqabah/notices")).notices as Notice[]) ?? []);
    } catch {
      addToast({ type: "error", title: "Watchers could not be loaded" });
    } finally {
      setLoaded(true);
    }
  }, [api, addToast]);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await action();
      if (done) addToast({ type: "success", title: done });
      await load();
    } catch (error) {
      addToast({ type: "error", title: "That did not work", description: (error as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const savePlace = (changes: Record<string, unknown>) =>
    act(() => api.put("/muraqabah/place", changes), "Saved");

  const addWatcher = () => {
    const task = BUILT_IN.has(taskKind) ? taskKind : taskKind === "remind" ? `remind:${taskText.trim()}` : taskText.trim();
    const name = title.trim() || NAMES[taskKind] || taskText.trim().slice(0, 60);
    const agent = taskKind === "ask" && agentId ? { agent_id: agentId } : {};
    return act(async () => {
      await api.post("/muraqabah/watchers", { title: name, trigger: triggerFrom(form), task, priority: always ? "always" : "judge", ...agent });
      setTitle("");
      setTaskText("");
    }, "Watcher saved");
  };

  const toggleRuns = (watcherId: string) =>
    setRunsOpen((open) => {
      const next = new Set(open);
      if (next.has(watcherId)) next.delete(watcherId);
      else next.add(watcherId);
      return next;
    });

  const agentName = (id: string | null | undefined) =>
    id ? (agents.find((agent) => agent.id === id)?.name ?? "an agent no longer yours (MIZAN's own runs it)") : "your default agent";

  useEffect(() => {
    if (!picked || !data || pickedSeen.current === picked) return;
    const element = document.getElementById(`watcher-${picked}`);
    if (!element) return;
    pickedSeen.current = picked;
    element.scrollIntoView({ block: "center" });
    element.focus({ preventScroll: true });
  }, [picked, data]);

  const place = data?.place ?? null;
  const tz = place?.tz;
  // Prayer times come from the place: no watcher around a prayer before a city is set (#131).
  const needsPlace = form.kind === "prayer" && !place;

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      <div className="px-5 py-3 border-b border-border">
        <h2 className="page-title">Watchers · مراقبة</h2>
        <p className="page-description">
          Things MIZAN does for you on a schedule, quiet during salah, learning when to interrupt you
        </p>
      </div>

      <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4">
        <section className="card space-y-3" aria-label="Your place and today's prayer times">
          <div className="flex flex-wrap items-end gap-2">
            <div className="flex-1 min-w-[12rem]">
              <div className="text-xxs font-semibold text-muted-foreground/80 uppercase tracking-widest mb-1">
                Your place
              </div>
              <p className="text-sm text-foreground">
                {place ? `${place.label} · ${place.tz}` : "Not set: prayer-time watchers and quiet windows need it."}
              </p>
            </div>
            <input
              className="input text-sm py-1.5 w-full sm:w-48"
              placeholder="City, e.g. Karachi"
              value={city}
              onChange={(event) => setCity(event.target.value)}
              onKeyDown={(event) => event.key === "Enter" && city.trim() && savePlace({ city: city.trim() })}
            />
            <button className="btn-secondary btn-sm" disabled={busy || !city.trim()} onClick={() => savePlace({ city: city.trim() })}>
              Set city
            </button>
          </div>

          {place && (
            <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
              <label className="flex items-center gap-1">
                Method
                <select className="input text-xs py-1" value={place.method} onChange={(event) => savePlace({ method: event.target.value })}>
                  {data?.methods.map((method) => (
                    <option key={method} value={method}>
                      {method.replace(/_/g, " ").toLowerCase()}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={place.hanafi} onChange={(event) => savePlace({ hanafi: event.target.checked })} />
                Hanafi Asr
              </label>
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={place.quiet} onChange={(event) => savePlace({ quiet: event.target.checked })} />
                Quiet during salah
              </label>
              <label className="flex items-center gap-1">
                Notices a day
                <input
                  type="number"
                  min={0}
                  max={50}
                  className="input text-xs py-1 w-16"
                  defaultValue={place.budget}
                  onBlur={(event) => Number(event.target.value) !== place.budget && savePlace({ budget: Number(event.target.value) })}
                />
              </label>
              <label className="flex items-center gap-1">
                Digest at
                <input
                  type="time"
                  className="input text-xs py-1"
                  defaultValue={place.digest}
                  onBlur={(event) => event.target.value && event.target.value !== place.digest && savePlace({ digest: event.target.value })}
                />
              </label>
            </div>
          )}

          {data?.today && (
            <div>
              <div className="flex flex-wrap gap-2">
                {Object.entries(data.today.times).map(([name, value]) => (
                  <div key={name} className="rounded-lg border border-border px-3 py-1.5 text-center min-w-[4.5rem]">
                    <div className="text-micro uppercase tracking-wide text-gray-400">{name}</div>
                    <div className="font-mono text-sm text-foreground">{value}</div>
                  </div>
                ))}
              </div>
              <p className="text-micro text-muted-foreground mt-2">
                {data.today.quiet_now ? "🕌 Quiet now: notices wait until salah ends. " : ""}
                Quiet: {data.today.quiet.map((w) => `${w.prayer === "jumuah" ? "Jumu'ah" : w.prayer} ${w.from}–${w.to}`).join(" · ")}
                {" · "}Delivered today: {data.delivered_today} of {data.budget}
              </p>
            </div>
          )}
        </section>

        <section className="card space-y-3" aria-label="New watcher">
          <div className="text-xxs font-semibold text-muted-foreground/80 uppercase tracking-widest">New watcher</div>
          <p className="text-xs text-muted-foreground">
            Or just ask in chat: “Har subah Fajr ke baad ek ayat aur Hijri date bhejo”.
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="text-xs text-muted-foreground space-y-1">
              <span>When</span>
              <select className="input text-sm w-full" value={form.kind} onChange={(event) => setForm({ ...form, kind: event.target.value as TriggerForm["kind"] })}>
                <option value="prayer">Around a prayer</option>
                <option value="daily">Every day at a time</option>
                <option value="hijri">On Hijri days of the month</option>
                <option value="page">When a page changes</option>
              </select>
            </label>
            {form.kind === "prayer" && (
              <div className="flex items-end gap-2 text-xs">
                <input
                  type="number"
                  className="input text-sm w-20"
                  value={Math.abs(form.offset)}
                  onChange={(event) => setForm({ ...form, offset: Math.sign(form.offset || 1) * Number(event.target.value) })}
                  aria-label="Minutes"
                />
                <select className="input text-sm" value={form.offset < 0 ? "before" : "after"} onChange={(event) => setForm({ ...form, offset: (event.target.value === "before" ? -1 : 1) * Math.abs(form.offset) })} aria-label="Before or after">
                  <option value="after">min after</option>
                  <option value="before">min before</option>
                </select>
                <select className="input text-sm" value={form.prayer} onChange={(event) => setForm({ ...form, prayer: event.target.value })} aria-label="Prayer">
                  {PRAYERS.map((prayer) => (
                    <option key={prayer} value={prayer}>
                      {prayer[0].toUpperCase() + prayer.slice(1)}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {(form.kind === "daily" || form.kind === "hijri") && (
              <div className="flex items-end gap-2">
                {form.kind === "hijri" && (
                  <input className="input text-sm flex-1" value={form.days} onChange={(event) => setForm({ ...form, days: event.target.value })} aria-label="Hijri days" placeholder="13, 14, 15" />
                )}
                <input type="time" className="input text-sm" value={form.time} onChange={(event) => setForm({ ...form, time: event.target.value })} aria-label="Time" />
              </div>
            )}
            {form.kind === "page" && (
              <input className="input text-sm" placeholder="https://your-masjid.example/timetable" value={form.url} onChange={(event) => setForm({ ...form, url: event.target.value })} aria-label="Page address" />
            )}
          </div>
          {form.kind !== "page" && (
            <div className="space-y-2">
              <select className="input text-sm w-full" value={taskKind} onChange={(event) => setTaskKind(event.target.value)} aria-label="What to do">
                {TASKS.map((task) => (
                  <option key={task.key} value={task.key}>
                    {task.label}
                  </option>
                ))}
              </select>
              {!BUILT_IN.has(taskKind) && (
                <input className="input text-sm w-full" placeholder={taskKind === "remind" ? "Pray witr" : "What MIZAN should do each time"} value={taskText} onChange={(event) => setTaskText(event.target.value)} aria-label={taskKind === "remind" ? "Reminder" : "Task"} />
              )}
              {taskKind === "morning_brief" && (
                <p className="text-xs text-muted-foreground">
                  MIZAN puts it together itself, with no model: your calendar for today, open to-dos, prayer times and the notices that waited overnight. It waits for salah like any notice.
                </p>
              )}
              {taskKind === "ask" && (
                <AgentSelect id="watcher-agent" label="Agent that does it" value={agentId} onChange={setAgentId} agents={agents} failed={agentsFailed} />
              )}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <input className="input text-sm py-1.5 flex-1 min-w-[10rem]" placeholder="Name (optional)" value={title} onChange={(event) => setTitle(event.target.value)} />
            <label className="text-xs text-muted-foreground flex items-center gap-1">
              <input type="checkbox" checked={always} onChange={(event) => setAlways(event.target.checked)} />
              Always deliver (still waits for salah)
            </label>
            <button
              className="btn-gold btn-sm"
              disabled={busy || needsPlace || (form.kind !== "page" && !BUILT_IN.has(taskKind) && !taskText.trim()) || (form.kind === "page" && !form.url.trim())}
              onClick={addWatcher}
              aria-describedby={needsPlace ? "watcher-needs-place" : undefined}
            >
              Save watcher
            </button>
            {needsPlace && (
              <p id="watcher-needs-place" className="w-full text-xs text-muted-foreground">
                Set your city above first: a watcher around a prayer needs its times.
              </p>
            )}
          </div>
        </section>

        <section className="space-y-2" aria-label="Your watchers">
          {!loaded && <p className="text-sm text-muted-foreground text-center py-4">Loading…</p>}
          {loaded && (data?.watchers ?? []).length === 0 && <p className="text-sm text-gray-400 text-center py-4">No watchers yet.</p>}
          {data?.watchers.map((watcher) => (
            <article
              key={watcher.id}
              id={`watcher-${watcher.id}`}
              tabIndex={-1}
              aria-current={picked === watcher.id ? "true" : undefined}
              className={`card space-y-1 focus-visible:outline-none ${picked === watcher.id ? "ring-2 ring-ring" : ""} ${watcher.enabled ? "" : "opacity-60"}`}
            >
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-medium text-sm text-foreground flex-1 min-w-0 wrap-break-word">{watcher.title}</h3>
                {watcher.priority === "always" && <span className="badge-gold">always</span>}
              </div>
              <p className="text-xs text-muted-foreground">
                {watcher.when} · next {localTime(watcher.next_due, tz)}
              </p>
              {watcher.goal && <p className="text-xs text-muted-foreground wrap-break-word">Goal: {watcher.goal}</p>}
              {byAgent(watcher) && <p className="text-xs text-muted-foreground">Done by {agentName(watcher.agent_id)}</p>}
              {agentOf?.id === watcher.id && (
                <form
                  className="flex flex-wrap items-end gap-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    // "" clears the choice: the person's default agent runs it again.
                    act(() => api.patch(`/muraqabah/watchers/${watcher.id}`, { agent_id: agentOf.agent }), "Agent saved");
                    setAgentOf(null);
                  }}
                >
                  <div className="flex-1 min-w-[12rem]">
                    <AgentSelect
                      id={`agent-of-${watcher.id}`}
                      label={`Agent for ${watcher.title}`}
                      value={agentOf.agent}
                      onChange={(agent) => setAgentOf({ id: watcher.id, agent })}
                      agents={agents}
                      failed={agentsFailed}
                    />
                  </div>
                  <button type="submit" className="btn-gold btn-sm" disabled={busy}>Save agent</button>
                  <button type="button" className="btn-ghost btn-sm" onClick={() => setAgentOf(null)}>Cancel</button>
                </form>
              )}
              {goalOf?.id === watcher.id && (
                <form
                  className="flex flex-wrap items-center gap-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    act(() => api.patch(`/muraqabah/watchers/${watcher.id}`, { goal: goalOf.text.trim() }), "Goal saved");
                    setGoalOf(null);
                  }}
                >
                  <input
                    className="input text-sm py-1.5 flex-1 min-w-[10rem]"
                    aria-label={`Goal of ${watcher.title}`}
                    placeholder="What its work is for (empty: its task)"
                    maxLength={1000}
                    value={goalOf.text}
                    onChange={(event) => setGoalOf({ id: watcher.id, text: event.target.value })}
                  />
                  <button type="submit" className="btn-gold btn-sm" disabled={busy}>Save goal</button>
                  <button type="button" className="btn-ghost btn-sm" onClick={() => setGoalOf(null)}>Cancel</button>
                </form>
              )}
              <div className="flex flex-wrap gap-2 pt-1">
                <button className="btn-ghost btn-sm" disabled={busy} onClick={() => act(() => api.post(`/muraqabah/watchers/${watcher.id}/run`), "Ran now")}>
                  Run now
                </button>
                <button className="btn-ghost btn-sm" disabled={busy} onClick={() => act(() => api.patch(`/muraqabah/watchers/${watcher.id}`, { enabled: !watcher.enabled }), "")}>
                  {watcher.enabled ? "Pause" : "Resume"}
                </button>
                <button className="btn-ghost btn-sm" disabled={busy} onClick={() => setGoalOf({ id: watcher.id, text: watcher.goal ?? "" })}>
                  {watcher.goal ? "Change goal" : "Set goal"}
                </button>
                {byAgent(watcher) && (
                  <button className="btn-ghost btn-sm" disabled={busy} onClick={() => setAgentOf({ id: watcher.id, agent: watcher.agent_id ?? "" })}>
                    Change agent
                  </button>
                )}
                {watcher.trigger.kind !== "once" && (
                  <button
                    className="btn-ghost btn-sm"
                    aria-expanded={runsOpen.has(watcher.id)}
                    aria-controls={`watcher-runs-${watcher.id}`}
                    onClick={() => toggleRuns(watcher.id)}
                  >
                    Runs
                  </button>
                )}
                <button className="btn-danger btn-sm" disabled={busy} onClick={async () => {
                    const ok = await confirmDialog({
                      title: "Remove this watcher?",
                      description: "It stops running and its schedule is deleted. This cannot be undone.",
                      confirmLabel: "Remove",
                      destructive: true,
                    });
                    if (ok) act(() => api.del(`/muraqabah/watchers/${watcher.id}`), "Removed");
                  }}>
                  Remove
                </button>
              </div>
              {runsOpen.has(watcher.id) && (
                <div id={`watcher-runs-${watcher.id}`}>
                  <WatcherRunHistory api={api} id={watcher.id} title={watcher.title} />
                </div>
              )}
            </article>
          ))}
        </section>

        <section className="card space-y-2" aria-label="Recent notices">
          <div className="text-xxs font-semibold text-muted-foreground/80 uppercase tracking-widest">Recent notices</div>
          {data && (
            <p className="text-micro text-muted-foreground">
              Useful so far:{" "}
              {Object.entries(data.attention)
                .filter(([, counts]) => counts.useful + counts.not_now > 3)
                .map(([kind, counts]) => `${kind} ${usefulShare(counts)}%`)
                .join(" · ") || "MIZAN is still learning"}
            </p>
          )}
          {loaded && notices.length === 0 && <p className="text-sm text-gray-400">Nothing yet.</p>}
          <ul className="divide-y divide-gray-200/60 dark:divide-gray-700/60">
            {notices.map((notice) => (
              <li key={notice.id} className="py-2 space-y-1">
                <p className="text-sm text-foreground/90 whitespace-pre-wrap wrap-break-word line-clamp-4">
                  {notice.text.replace(/\*\*/g, "")}
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-micro text-gray-400">
                    {STATUS_LABELS[notice.status] ?? notice.status} · {localTime(notice.created, tz)}
                  </span>
                  <span className="flex-1" />
                  {!["opened", "dismissed"].includes(notice.status) && (
                    <>
                      <button className="btn-ghost btn-sm" onClick={() => act(() => api.post(`/muraqabah/notices/${notice.id}/feedback`, { useful: true }), "")}>
                        Useful
                      </button>
                      <button className="btn-ghost btn-sm" onClick={() => act(() => api.post(`/muraqabah/notices/${notice.id}/feedback`, { useful: false }), "")}>
                        Not now
                      </button>
                    </>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
