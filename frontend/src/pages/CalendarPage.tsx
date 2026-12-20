/**
 * Calendar (docs/calendar.md): the person's ICS feeds (read-only) and CalDAV calendars,
 * MIZAN's own calendar and their to-dos on one page. A week (desktop) or an agenda
 * (phone); each day shows its Hijri date (Umm al-Qura) under the Gregorian one and,
 * where the person set a place, the prayer times as quiet blocks from Muraqabah.
 */
import { useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, ChevronLeft, ChevronRight, Plus, RefreshCw, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { confirmDialog } from "@/components/ui/confirm";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import {
  DAY_MINUTES, addDays, agenda, allDayOn, browserZone, dayText, dueInstant, dueText, eventTimeText,
  hijriLabel, hijriShort, layoutDay, localParts, minutesText, prayerBlocks, rangeFor, sourceWords, todayIn,
  type CalEvent, type Day, type EventsResponse, type Source, type Todo, type View,
} from "../features/calendar/logic";

const HOUR_PX = 44;
const MAX_SOURCES = 5;

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
  }
  return body as T;
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : "network error";
}

function wide(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(min-width: 768px)").matches;
}

// ── Events ─────────────────────────────────────────────────────────────

function EventButton({ item, zone, onSelect, className = "", style, day }: {
  item: CalEvent; zone: string; onSelect: (item: CalEvent) => void; className?: string; style?: CSSProperties;
  /** The day it is drawn on, for a screen reader moving through the week. */
  day?: string;
}) {
  return (
    <button
      type="button"
      onClick={() => onSelect(item)}
      style={style}
      className={`overflow-hidden rounded-md border border-primary/40 bg-accent px-1.5 py-0.5 text-left text-xs text-foreground hover:border-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none ${className}`}
    >
      {/* The name read out is the text itself (what is seen, then the day and source). */}
      <span className="block truncate font-medium">{item.title}</span>
      <span className="sr-only">{`, ${day ? `${dayText(day)}, ` : ""}${item.all_day ? eventTimeText(item, zone) : ""}`}</span>
      {!item.all_day && <span className="block truncate text-muted-foreground">{eventTimeText(item, zone)}</span>}
      <span className="sr-only">{`, ${item.source}`}</span>
    </button>
  );
}

function DayHeader({ day, today }: { day: Day; today: string }) {
  const full = hijriLabel(day);
  return (
    <div className="px-1 py-1.5 text-center" data-today={day.date === today ? "" : undefined}>
      <div className={`text-xs ${day.date === today ? "font-semibold text-brand" : "font-medium"}`}>
        {dayText(day.date)}
        {day.date === today && <span className="sr-only"> (today)</span>}
      </div>
      {full && (
        <div className="text-micro leading-tight text-muted-foreground" title={`${full} (Umm al-Qura)`}>
          <span aria-hidden>{hijriShort(day)}</span>
          <span className="sr-only">{full}</span>
        </div>
      )}
    </div>
  );
}

function WeekGrid({ data, zone, today, onSelect }: {
  data: EventsResponse; zone: string; today: string; onSelect: (item: CalEvent) => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // The morning, not midnight (with 07:00's own label in view).
    if (scroller.current) scroller.current.scrollTop = 7 * HOUR_PX - 12;
  }, []);
  useEffect(() => {
    // A narrow grid scrolls sideways: bring today's column into view (#115).
    const box = scroller.current;
    const cell = box?.querySelector("[data-today]");
    if (!box || !cell) return;
    const past = cell.getBoundingClientRect().right - box.getBoundingClientRect().right;
    if (past > 0) box.scrollLeft += past;
  }, [today, data.days]);
  const hours = Array.from({ length: 24 }, (_, hour) => hour);
  const columns = "grid grid-cols-[3rem_repeat(7,minmax(0,1fr))]";
  return (
    // One scroller both ways, so the day row (top) and the time column (left) can stick.
    <div ref={scroller} className="max-h-[65vh] overflow-auto">
      <div className="min-w-[42rem]">
        <div className="sticky top-0 z-20 bg-card">
          <div className={`${columns} border-b border-border`}>
            <div className="sticky left-0 z-10 bg-card" />
            {data.days.map((day) => <DayHeader key={day.date} day={day} today={today} />)}
          </div>
          <div className={`${columns} border-b border-border`}>
            <div className="sticky left-0 z-10 bg-card py-1 pr-1 text-right text-micro text-muted-foreground">All day</div>
            {data.days.map((day) => (
              <div key={day.date} className="min-h-7 space-y-0.5 border-l border-border p-0.5">
                {allDayOn(data.events, day.date).map((item) => (
                  <EventButton key={item.id} item={item} zone={zone} day={day.date} onSelect={onSelect} className="block w-full" />
                ))}
              </div>
            ))}
          </div>
        </div>
        <div className={columns} style={{ height: 24 * HOUR_PX }}>
          <div className="sticky left-0 z-10 bg-card">
            {hours.map((hour) => (
              <span key={hour} className="absolute right-1 -translate-y-1/2 text-micro text-muted-foreground" style={{ top: hour * HOUR_PX }}>
                {hour === 0 ? "" : minutesText(hour * 60)}
              </span>
            ))}
          </div>
          {data.days.map((day) => (
            <div key={day.date} className="relative border-l border-border">
              {hours.map((hour) => (
                <div key={hour} className="absolute inset-x-0 border-t border-border/60" style={{ top: hour * HOUR_PX }} aria-hidden />
              ))}
              {prayerBlocks(day, zone).map((prayer) => (
                <div
                  key={prayer.name}
                  className="absolute inset-x-0 overflow-hidden bg-muted px-1 text-micro text-muted-foreground"
                  style={{ top: (prayer.start / DAY_MINUTES) * 24 * HOUR_PX, height: ((prayer.end - prayer.start) / DAY_MINUTES) * 24 * HOUR_PX }}
                >
                  {prayer.label}
                  <span className="sr-only">: quiet from {minutesText(prayer.start)} to {minutesText(prayer.end)}</span>
                </div>
              ))}
              {layoutDay(data.events, day.date, zone).map((block) => (
                <EventButton
                  key={block.event.id}
                  item={block.event}
                  zone={zone}
                  day={day.date}
                  onSelect={onSelect}
                  className="absolute"
                  style={{
                    top: (block.start / DAY_MINUTES) * 24 * HOUR_PX,
                    height: Math.max(18, ((block.end - block.start) / DAY_MINUTES) * 24 * HOUR_PX - 2),
                    left: `calc(${(block.column / block.columns) * 100}% + 2px)`,
                    width: `calc(${100 / block.columns}% - 4px)`,
                  }}
                />
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function AgendaList({ data, zone, today, onSelect }: {
  data: EventsResponse; zone: string; today: string; onSelect: (item: CalEvent) => void;
}) {
  const groups = agenda(data.events, data.days, zone);
  if (groups.length === 0) {
    return (
      <p className="py-6 text-center text-sm text-muted-foreground">
        Nothing on these two weeks. Add a calendar below, or ask MIZAN in a chat to add an event.
      </p>
    );
  }
  return (
    <ol className="divide-y divide-border">
      {groups.map((group) => (
        <li key={group.date} className="flex gap-3 py-2">
          <div className="w-24 shrink-0">
            <div className={`text-sm ${group.date === today ? "font-semibold text-brand" : "font-medium"}`}>{dayText(group.date)}</div>
            {hijriLabel(group.day) && <div className="text-micro text-muted-foreground">{hijriLabel(group.day)}</div>}
          </div>
          <ul className="min-w-0 flex-1 space-y-1">
            {group.allDay.map((item) => (
              <li key={item.id}><EventButton item={item} zone={zone} onSelect={onSelect} className="block w-full" /></li>
            ))}
            {group.timed.map((block) => (
              <li key={block.event.id}><EventButton item={block.event} zone={zone} onSelect={onSelect} className="block w-full" /></li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  );
}

function EventDetail({ item, zone, onClose, onDeleted }: {
  item: CalEvent; zone: string; onClose: () => void; onDeleted: () => void;
}) {
  const remove = async () => {
    if (!(await confirmDialog({ title: `Delete ${item.title}?`, description: "It is removed from MIZAN's calendar.", destructive: true, confirmLabel: "Delete" }))) return;
    try {
      await call(`/calendar/events/${encodeURIComponent(item.id)}`, { method: "DELETE" });
      addToast({ type: "success", title: "Deleted" });
      onDeleted();
    } catch (error) {
      addToast({ type: "error", title: "The event was not deleted", description: message(error) });
    }
  };
  return (
    <section aria-live="polite" aria-label="The event" className="space-y-1 rounded-lg border border-border p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <h3 className="font-semibold">{item.title}</h3>
        <Button variant="ghost" size="icon-sm" onClick={onClose} aria-label="Close the event"><X /></Button>
      </div>
      <p>{item.all_day && addDays(item.end, -1) === item.start ? `${dayText(item.start)}, all day` : item.all_day ? eventTimeText(item, zone) : `${dayText(localParts(item.start, zone).date)}, ${eventTimeText(item, zone)}`}</p>
      <p className="text-muted-foreground">
        {item.source} · {item.kind === "local" ? "MIZAN's calendar" : item.kind === "caldav" ? "CalDAV calendar" : "ICS feed, read-only"}
      </p>
      {item.location && <p>{item.location}</p>}
      {item.notes && <p className="whitespace-pre-wrap text-muted-foreground">{item.notes}</p>}
      {item.kind === "local" && (
        <Button variant="destructive" size="sm" onClick={() => void remove()}><Trash2 /> Delete</Button>
      )}
    </section>
  );
}

// ── To-dos ─────────────────────────────────────────────────────────────

function TodoPanel({ zone }: { zone: string }) {
  const queryClient = useQueryClient();
  const [showDone, setShowDone] = useState(false);
  const [title, setTitle] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [remind, setRemind] = useState(false);
  const [sending, setSending] = useState(false);
  // A tick held in this component's state until the list is read again: React commits it
  // within the click, while the query cache tells React a task later, so a box read from
  // the cache alone springs back to unticked in between.
  const [ticked, setTicked] = useState<Record<string, boolean>>({});
  const list = useQuery({
    queryKey: ["calendar", "todos", showDone],
    queryFn: () => call<{ todos: Todo[]; total: number }>(`/todos?limit=100${showDone ? "" : "&done=false"}`),
  });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["calendar", "todos"] });
  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim()) return;
    setSending(true);
    try {
      const due = dueInstant(date, time, zone);
      await call("/todos", json("POST", { title: title.trim(), due, remind: remind && Boolean(due), tz: zone }));
      setTitle(""); setDate(""); setTime(""); setRemind(false);
      refresh();
    } catch (error) {
      addToast({ type: "error", title: "The to-do was not added", description: message(error) });
    } finally {
      setSending(false);
    }
  };
  const change = async (todo: Todo, body: Partial<Todo>) => {
    // Shown at once; the list read again afterwards (a done to-do then leaves the open list).
    const done = body.done;
    if (done !== undefined) setTicked((now) => ({ ...now, [todo.id]: done }));
    queryClient.setQueryData<{ todos: Todo[]; total: number }>(["calendar", "todos", showDone], (old) =>
      old && { ...old, todos: old.todos.map((item) => (item.id === todo.id ? { ...item, ...body } : item)) });
    try {
      await call(`/todos/${todo.id}`, json("PATCH", body));
    } catch (error) {
      addToast({ type: "error", title: "The to-do was not changed", description: message(error) });
    } finally {
      await queryClient.invalidateQueries({ queryKey: ["calendar", "todos"] });
      setTicked((now) => {
        const rest = { ...now };
        delete rest[todo.id];
        return rest;
      });
    }
  };
  const remove = async (todo: Todo) => {
    try {
      await call(`/todos/${todo.id}`, { method: "DELETE" });
      refresh();
    } catch (error) {
      addToast({ type: "error", title: "The to-do was not deleted", description: message(error) });
    }
  };
  const todos = list.data?.todos ?? [];
  return (
    <section aria-labelledby="todos-title" className="card space-y-3 p-3">
      <div className="flex items-center justify-between gap-2">
        <h2 id="todos-title" className="font-medium">To-dos</h2>
        <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <input type="checkbox" checked={showDone} onChange={(event) => setShowDone(event.target.checked)} />
          Show done
        </label>
      </div>
      <form onSubmit={(event) => void add(event)} className="space-y-2">
        <label className="sr-only" htmlFor="todo-title">New to-do</label>
        <Input id="todo-title" value={title} maxLength={300} placeholder="Add a to-do" onChange={(event) => setTitle(event.target.value)} />
        <div className="flex flex-wrap items-center gap-2">
          <label className="sr-only" htmlFor="todo-date">Due date</label>
          <Input id="todo-date" type="date" value={date} onChange={(event) => setDate(event.target.value)} className="w-auto" />
          <label className="sr-only" htmlFor="todo-time">Due time (optional)</label>
          <Input id="todo-time" type="time" value={time} disabled={!date} onChange={(event) => setTime(event.target.value)} className="w-auto" />
        </div>
        <div className="flex items-center justify-between gap-2">
          <label className="flex items-center gap-1.5 text-xs">
            <input type="checkbox" checked={remind} disabled={!date} onChange={(event) => setRemind(event.target.checked)} />
            Remind me {time ? "then" : "at 09:00 that day"}
          </label>
          <Button type="submit" size="sm" disabled={sending || !title.trim()}><Plus /> Add</Button>
        </div>
      </form>
      {list.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {list.isError && (
        <p role="alert" className="text-sm text-muted-foreground">
          Your to-dos could not be loaded: {message(list.error)}.{" "}
          <button type="button" className="underline" onClick={() => void list.refetch()}>Try again</button>
        </p>
      )}
      {list.data && todos.length === 0 && (
        <p className="text-sm text-muted-foreground">No to-dos{showDone ? "" : " left"}. Add one above, or ask MIZAN in a chat to add one for you.</p>
      )}
      <ul className="space-y-1">
        {todos.map((todo) => {
          const due = dueText(todo, zone);
          return (
            <li key={todo.id} className="flex items-start gap-2 rounded-lg px-1 py-1 hover:bg-muted/50">
              <input
                id={`todo-${todo.id}`}
                type="checkbox"
                className="mt-1"
                checked={ticked[todo.id] ?? todo.done}
                onChange={(event) => void change(todo, { done: event.target.checked })}
              />
              <div className="min-w-0 flex-1 text-sm">
                {/* The title names the box (ticked = done), and pressing it ticks it too. */}
                <label htmlFor={`todo-${todo.id}`} className={`block ${todo.done ? "text-muted-foreground line-through" : ""}`}>{todo.title}</label>
                {(due.text || todo.remind) && (
                  <div className={`flex items-center gap-1 text-xs ${due.overdue && !todo.done ? "text-destructive" : "text-muted-foreground"}`}>
                    {due.text}{due.overdue && !todo.done ? " (overdue)" : ""}
                    {todo.remind && <Bell className="size-3" aria-label="With a reminder" />}
                  </div>
                )}
              </div>
              <Button variant="ghost" size="icon-xs" aria-label={`Delete ${todo.title}`} onClick={() => void remove(todo)}><Trash2 /></Button>
            </li>
          );
        })}
      </ul>
      <p className="text-micro text-muted-foreground">A reminder arrives in your Muraqabah chat and holds only the title.</p>
    </section>
  );
}

// ── Sources ────────────────────────────────────────────────────────────

function AddSource({ onDone }: { onDone: () => void }) {
  const [kind, setKind] = useState<"ics" | "caldav">("ics");
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSending(true);
    setProblem("");
    try {
      await call("/calendar/sources", json("POST", { kind, url: url.trim(), name: name.trim(), username, password }));
      addToast({ type: "success", title: "Calendar added" });
      setUrl(""); setName(""); setUsername(""); setPassword("");
      onDone();
    } catch (error) {
      setProblem(message(error));
    } finally {
      setSending(false);
    }
  };
  return (
    <form onSubmit={(event) => void submit(event)} className="space-y-2 rounded-lg border border-border p-2" aria-label="Add a calendar">
      <fieldset className="flex gap-3 text-sm">
        <legend className="sr-only">Kind of calendar</legend>
        <label className="flex items-center gap-1.5">
          <input type="radio" name="kind" checked={kind === "ics"} onChange={() => setKind("ics")} /> ICS feed
        </label>
        <label className="flex items-center gap-1.5">
          <input type="radio" name="kind" checked={kind === "caldav"} onChange={() => setKind("caldav")} /> CalDAV
        </label>
      </fieldset>
      <label className="block text-xs" htmlFor="source-url">{kind === "ics" ? "The feed's address (https:// or webcal://)" : "The calendar's CalDAV address (https://)"}</label>
      <Input id="source-url" type="url" required value={url} onChange={(event) => setUrl(event.target.value)} autoComplete="off" />
      <label className="block text-xs" htmlFor="source-name">Name (optional)</label>
      <Input id="source-name" value={name} maxLength={80} onChange={(event) => setName(event.target.value)} />
      {kind === "caldav" && (
        <>
          <label className="block text-xs" htmlFor="source-user">Username</label>
          <Input id="source-user" required value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="off" />
          <label className="block text-xs" htmlFor="source-password">Password (an app password where the server offers one)</label>
          <Input id="source-password" type="password" required value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="new-password" />
        </>
      )}
      {problem && <p role="alert" className="text-xs text-destructive">{problem}</p>}
      <Button type="submit" size="sm" disabled={sending || !url.trim()}>{sending ? "Reading it…" : "Add"}</Button>
      <p className="text-micro text-muted-foreground">
        {kind === "ics"
          ? "MIZAN only reads a feed. Its address is kept sealed, since a private feed's address opens it."
          : "MIZAN adds an event here only when you allow it. The password is kept sealed and never shown again."}
      </p>
    </form>
  );
}

function SourcesPanel({ onChanged }: { onChanged: () => void }) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState("");
  const list = useQuery({
    queryKey: ["calendar", "sources"],
    queryFn: () => call<{ sources: Source[]; limit: number }>("/calendar/sources"),
  });
  const changed = () => {
    void queryClient.invalidateQueries({ queryKey: ["calendar", "sources"] });
    onChanged();
  };
  const act = async (source: Source, what: "refresh" | "remove") => {
    if (what === "remove" && !(await confirmDialog({
      title: `Remove ${source.name}?`, description: "MIZAN forgets its address and erases the events it read from it.",
      destructive: true, confirmLabel: "Remove",
    }))) return;
    setBusy(source.id);
    try {
      await call(
        what === "refresh" ? `/calendar/sources/${source.id}/refresh` : `/calendar/sources/${source.id}`,
        { method: what === "refresh" ? "POST" : "DELETE" },
      );
      changed();
    } catch (error) {
      addToast({ type: "error", title: what === "refresh" ? "Not read again" : "Not removed", description: message(error) });
    } finally {
      setBusy("");
    }
  };
  const sources = list.data?.sources ?? [];
  const full = sources.length >= (list.data?.limit ?? MAX_SOURCES);
  return (
    <section aria-labelledby="sources-title" className="card space-y-2 p-3">
      <div className="flex items-center justify-between gap-2">
        <h2 id="sources-title" className="font-medium">Calendars ({sources.length} of {list.data?.limit ?? MAX_SOURCES})</h2>
        <Button variant="outline" size="sm" disabled={full} onClick={() => setAdding((now) => !now)} aria-expanded={adding}>
          <Plus /> Add
        </Button>
      </div>
      {adding && <AddSource onDone={() => { setAdding(false); changed(); }} />}
      {list.isError && (
        <p role="alert" className="text-sm text-muted-foreground">
          Your calendars could not be loaded: {message(list.error)}.{" "}
          <button type="button" className="underline" onClick={() => void list.refetch()}>Try again</button>
        </p>
      )}
      {list.data && sources.length === 0 && !adding && (
        <p className="text-sm text-muted-foreground">
          None yet. Add an ICS feed's address (read-only) or a CalDAV calendar; MIZAN reads 7 days back and 60 ahead.
        </p>
      )}
      <ul className="space-y-2">
        {sources.map((source) => (
          <li key={source.id} className="text-sm">
            <div className="flex items-center justify-between gap-2">
              <span className="min-w-0 truncate font-medium">{source.name}</span>
              <span className="flex shrink-0 gap-1">
                <Button variant="ghost" size="icon-xs" disabled={busy === source.id} aria-label={`Read ${source.name} again`} onClick={() => void act(source, "refresh")}><RefreshCw /></Button>
                <Button variant="ghost" size="icon-xs" disabled={busy === source.id} aria-label={`Remove ${source.name}`} onClick={() => void act(source, "remove")}><Trash2 /></Button>
              </span>
            </div>
            <div className="text-xs text-muted-foreground">
              {source.host} · {sourceWords(source)} · {source.events} events
              {source.skipped > 0 && ` · ${source.skipped} left out (repeating too often, or unreadable)`}
            </div>
            {source.error && <p className="text-xs text-destructive">Last read failed: {source.error}. Showing what was read before.</p>}
          </li>
        ))}
      </ul>
    </section>
  );
}

// ── The page ───────────────────────────────────────────────────────────

export default function CalendarPage() {
  const queryClient = useQueryClient();
  const zone = useMemo(() => browserZone(), []);
  const today = todayIn(zone);
  const [view, setView] = useState<View>(() => (wide() ? "week" : "agenda"));
  const [anchor, setAnchor] = useState(today);
  const [selected, setSelected] = useState<CalEvent | null>(null);
  const range = rangeFor(view, anchor);
  const events = useQuery({
    queryKey: ["calendar", "events", range.from, range.to, zone],
    queryFn: () => call<EventsResponse>(
      `/calendar/events?from=${range.from}&to=${range.to}&tz=${encodeURIComponent(zone)}`,
    ),
  });
  const step = view === "week" ? 7 : 14;
  const reload = () => void queryClient.invalidateQueries({ queryKey: ["calendar", "events"] });
  const data = events.data;
  const outside = data && (range.from < data.covered.from || range.to > data.covered.to) && data.sources.length > 0;
  return (
    <div className="page-body space-y-4">
      <p className="page-description">
        Your calendars and to-dos in one place. Feeds are read-only; MIZAN adds an event or a to-do for you only when you allow it.
      </p>
      {/* The side panel sits beside the week only when the page itself has room for both
          (a container query, so the app sidebar's width counts): else the week was cut (#115). */}
      <div className="@container">
        <div className="grid gap-4 @6xl:grid-cols-[minmax(0,1fr)_20rem]">
          <section aria-labelledby="calendar-title" className="card min-w-0 space-y-3 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1">
                <Button variant="outline" size="icon-sm" aria-label={view === "week" ? "Previous week" : "Earlier"} onClick={() => setAnchor(addDays(anchor, -step))}><ChevronLeft /></Button>
                <Button variant="outline" size="sm" onClick={() => setAnchor(today)}>Today</Button>
                <Button variant="outline" size="icon-sm" aria-label={view === "week" ? "Next week" : "Later"} onClick={() => setAnchor(addDays(anchor, step))}><ChevronRight /></Button>
                <h2 id="calendar-title" className="ml-2 text-sm font-medium">
                  {dayText(range.from)} – {dayText(addDays(range.to, -1))}
                </h2>
              </div>
              <fieldset className="flex gap-1">
                <legend className="sr-only">View</legend>
                {(["week", "agenda"] as const).map((name) => (
                  <Button key={name} variant={view === name ? "secondary" : "ghost"} size="sm" aria-pressed={view === name} onClick={() => setView(name)}>
                    {name === "week" ? "Week" : "Agenda"}
                  </Button>
                ))}
              </fieldset>
            </div>
            {data && !data.place && (
              <p className="text-xs text-muted-foreground">
                Prayer times are not shown. <Link to="/automations/watchers" className="text-brand underline">Set your place</Link> to see them as quiet blocks.
              </p>
            )}
            {outside && (
              <p className="text-xs text-muted-foreground">
                Your calendars are read from {dayText(data.covered.from)} to {dayText(addDays(data.covered.to, -1))}; events outside those days are not shown.
              </p>
            )}
            {selected && (
              <EventDetail item={selected} zone={zone} onClose={() => setSelected(null)} onDeleted={() => { setSelected(null); reload(); }} />
            )}
            {events.isLoading && <p className="py-6 text-center text-sm text-muted-foreground">Loading your calendar…</p>}
            {events.isError && (
              <p role="alert" className="py-6 text-center text-sm text-muted-foreground">
                Your calendar could not be loaded: {message(events.error)}.{" "}
                <button type="button" className="underline" onClick={() => void events.refetch()}>Try again</button>
              </p>
            )}
            {data && (view === "week"
              ? <WeekGrid data={data} zone={zone} today={today} onSelect={setSelected} />
              : <AgendaList data={data} zone={zone} today={today} onSelect={setSelected} />)}
            {data && (
              <p className="text-micro text-muted-foreground">
                Times in {zone}{data.place ? `; prayer times for ${data.place.label}` : ""}. Hijri dates: {data.hijri_method}
              </p>
            )}
          </section>
          <div className="space-y-4">
            <TodoPanel zone={zone} />
            <SourcesPanel onChanged={reload} />
          </div>
        </div>
      </div>
    </div>
  );
}
