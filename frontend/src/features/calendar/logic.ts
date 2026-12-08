/**
 * The calendar page's arithmetic (docs/calendar.md), with no date library: the
 * browser's Intl.DateTimeFormat knows every time zone, so an instant's local date and
 * wall-clock minutes come from it, and daylight saving needs nothing more. Dates are
 * "YYYY-MM-DD" text throughout (they compare as text); instants are UTC ISO text.
 */

export type EventKind = "ics" | "caldav" | "local";

export interface CalEvent {
  id: string;
  kind: EventKind;
  source: string;
  source_id: string;
  uid: string;
  title: string;
  /** UTC ISO for a timed event; YYYY-MM-DD for an all-day one (end exclusive). */
  start: string;
  end: string;
  all_day: boolean;
  location: string;
  notes: string;
}

export interface Hijri {
  day: number;
  month: number;
  year: number;
  month_name: string;
  text: string;
}

export interface Prayer {
  name: string;
  start: string;
  end: string;
}

export interface Day {
  date: string;
  hijri: Hijri | null;
  prayers: Prayer[];
}

export interface Source {
  id: string;
  kind: "ics" | "caldav";
  name: string;
  host: string;
  writable: boolean;
  events: number;
  refreshed: string | null;
  error: string | null;
  skipped: number;
  created: string;
}

export interface EventsResponse {
  from: string;
  to: string;
  tz: string;
  events: CalEvent[];
  sources: Source[];
  covered: { from: string; to: string };
  days: Day[];
  place: { label: string; tz: string } | null;
  hijri_method: string;
}

export interface Todo {
  id: string;
  title: string;
  notes: string;
  due: string | null;
  due_kind: "date" | "time" | null;
  tz: string;
  done: boolean;
  remind: boolean;
  reminder_at: string | null;
  created: string;
  updated: string;
}

export type View = "week" | "agenda";

export const DAY_MINUTES = 24 * 60;
/** The shortest block drawn, so a moment with no length can still be seen and pressed. */
export const MIN_BLOCK = 15;
const AGENDA_DAYS = 14;

const PRAYER_LABELS: Record<string, string> = {
  fajr: "Fajr", dhuhr: "Dhuhr", jumuah: "Jumu'ah", asr: "Asr", maghrib: "Maghrib", isha: "Isha",
};

// ── Dates and zones ────────────────────────────────────────────────────

const partFormats = new Map<string, Intl.DateTimeFormat>();

/** A zone the browser knows, else UTC. */
export function knownZone(zone: string): string {
  try {
    new Intl.DateTimeFormat("en-GB", { timeZone: zone });
    return zone;
  } catch {
    return "UTC";
  }
}

export function browserZone(): string {
  return knownZone(Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
}

function partsFormat(zone: string): Intl.DateTimeFormat {
  const name = knownZone(zone);
  let format = partFormats.get(name);
  if (!format) {
    format = new Intl.DateTimeFormat("en-GB", {
      timeZone: name, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit",
    });
    partFormats.set(name, format);
  }
  return format;
}

/** An instant's local date and minutes since local midnight (wall clock). */
export function localParts(instant: string | Date, zone: string): { date: string; minutes: number } {
  const moment = typeof instant === "string" ? new Date(instant) : instant;
  const found: Record<string, string> = {};
  for (const part of partsFormat(zone).formatToParts(moment)) found[part.type] = part.value;
  return {
    date: `${found.year}-${found.month}-${found.day}`,
    minutes: (Number(found.hour) % 24) * 60 + Number(found.minute),
  };
}

export function todayIn(zone: string, now: Date = new Date()): string {
  return localParts(now, zone).date;
}

export function addDays(date: string, days: number): string {
  const [year, month, day] = date.split("-").map(Number);
  return new Date(Date.UTC(year ?? 1970, (month ?? 1) - 1, (day ?? 1) + days)).toISOString().slice(0, 10);
}

/** 0 for Monday … 6 for Sunday. */
export function weekday(date: string): number {
  const [year, month, day] = date.split("-").map(Number);
  return (new Date(Date.UTC(year ?? 1970, (month ?? 1) - 1, day ?? 1)).getUTCDay() + 6) % 7;
}

export function weekStart(date: string): string {
  return addDays(date, -weekday(date));
}

export function rangeFor(view: View, anchor: string): { from: string; to: string } {
  if (view === "week") {
    const from = weekStart(anchor);
    return { from, to: addDays(from, 7) };
  }
  return { from: anchor, to: addDays(anchor, AGENDA_DAYS) };
}

/** The minutes a zone is ahead of UTC at an instant. */
function offsetMinutes(instant: number, zone: string): number {
  const { date, minutes } = localParts(new Date(instant), zone);
  const [year, month, day] = date.split("-").map(Number);
  const wall = Date.UTC(year ?? 1970, (month ?? 1) - 1, day ?? 1) + minutes * 60_000;
  return Math.round((wall - Math.floor(instant / 60_000) * 60_000) / 60_000);
}

/** A due date the person picked, with an optional time where they are: a date alone,
 * or the UTC instant of that wall-clock time (null when there is no date). */
export function dueInstant(date: string, time: string, zone: string): string | null {
  if (!date) return null;
  if (!time) return date;
  const [year, month, day] = date.split("-").map(Number);
  const [hour, minute] = time.split(":").map(Number);
  const wall = Date.UTC(year ?? 1970, (month ?? 1) - 1, day ?? 1, hour ?? 0, minute ?? 0);
  let instant = wall - offsetMinutes(wall, zone) * 60_000;
  instant = wall - offsetMinutes(instant, zone) * 60_000; // the offset at that moment, not the guess
  return new Date(instant).toISOString().replace(/\.\d{3}Z$/, "Z");
}

const dayFormat = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
const timeFormats = new Map<string, Intl.DateTimeFormat>();

/** "Tue 8 Dec" for a YYYY-MM-DD date. */
export function dayText(date: string): string {
  return dayFormat.format(new Date(`${date}T00:00:00Z`));
}

/** "09:30" where the person is. */
export function timeText(instant: string, zone: string): string {
  const name = knownZone(zone);
  let format = timeFormats.get(name);
  if (!format) {
    format = new Intl.DateTimeFormat("en-GB", { timeZone: name, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    timeFormats.set(name, format);
  }
  return format.format(new Date(instant));
}

export function minutesText(minutes: number): string {
  const hour = Math.floor(minutes / 60) % 24;
  return `${String(hour).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

// ── Laying out a day ───────────────────────────────────────────────────

export interface Block {
  event: CalEvent;
  /** Wall-clock minutes from the day's midnight, end clipped to the day. */
  start: number;
  end: number;
  column: number;
  columns: number;
}

/** The part of a timed span that falls on a local date, in wall-clock minutes. */
function slice(start: string, end: string, date: string, zone: string): { start: number; end: number } | null {
  const first = localParts(start, zone);
  const last = localParts(end, zone);
  if (first.date > date || last.date < date) return null;
  // Ending at midnight belongs to the day before only (unless it also starts there).
  if (last.date === date && last.minutes === 0 && first.date < date) return null;
  const from = first.date < date ? 0 : first.minutes;
  const to = last.date > date ? DAY_MINUTES : last.minutes;
  return { start: from, end: Math.min(DAY_MINUTES, Math.max(to, from + MIN_BLOCK)) };
}

/** The timed events of a local date, placed side by side where they overlap. */
export function layoutDay(events: CalEvent[], date: string, zone: string): Block[] {
  const items = events
    .filter((item) => !item.all_day)
    .map((item) => ({ event: item, span: slice(item.start, item.end, date, zone) }))
    .filter((item): item is { event: CalEvent; span: { start: number; end: number } } => item.span !== null)
    .map(({ event, span }) => ({ event, start: span.start, end: span.end, column: 0, columns: 1 }))
    .sort((a, b) => a.start - b.start || b.end - a.end);
  const placed: Block[] = [];
  let group: Block[] = [];
  let columnEnds: number[] = [];
  let groupEnd = -1;
  const close = () => {
    for (const block of group) block.columns = Math.max(1, columnEnds.length);
    placed.push(...group);
    group = [];
    columnEnds = [];
  };
  for (const block of items) {
    if (group.length > 0 && block.start >= groupEnd) close();
    const free = columnEnds.findIndex((end) => end <= block.start);
    block.column = free === -1 ? columnEnds.length : free;
    columnEnds[block.column] = block.end;
    groupEnd = group.length === 0 ? block.end : Math.max(groupEnd, block.end);
    group.push(block);
  }
  close();
  return placed;
}

/** The all-day events covering a date (their end date is left out). */
export function allDayOn(events: CalEvent[], date: string): CalEvent[] {
  return events.filter((item) => item.all_day && item.start <= date && date < item.end);
}

export interface PrayerBlock {
  name: string;
  label: string;
  start: number;
  end: number;
}

/** A day's prayer holds (quiet times from Muraqabah) in wall-clock minutes. */
export function prayerBlocks(day: Day, zone: string): PrayerBlock[] {
  return day.prayers.flatMap((prayer) => {
    const span = slice(prayer.start, prayer.end, day.date, zone);
    return span ? [{ name: prayer.name, label: PRAYER_LABELS[prayer.name] ?? prayer.name, ...span }] : [];
  });
}

export interface AgendaDay {
  date: string;
  day: Day;
  allDay: CalEvent[];
  timed: Block[];
}

/** The days that hold something, each with its all-day and timed events. */
export function agenda(events: CalEvent[], days: Day[], zone: string): AgendaDay[] {
  return days
    .map((day) => ({
      date: day.date,
      day,
      allDay: allDayOn(events, day.date),
      timed: layoutDay(events, day.date, zone).sort((a, b) => a.start - b.start || a.end - b.end),
    }))
    .filter((group) => group.allDay.length > 0 || group.timed.length > 0);
}

// ── Labels ─────────────────────────────────────────────────────────────

/** "7 Jumada al-Akhirah 1448 AH" (Umm al-Qura, from the server), or "". */
export function hijriLabel(day: Day): string {
  return day.hijri?.text ?? "";
}

/** "7 Jumada al-Akhirah", for a narrow day header. */
export function hijriShort(day: Day): string {
  return day.hijri ? `${day.hijri.day} ${day.hijri.month_name}` : "";
}

/** "Due Sun 20 Dec" or "Due Tue 8 Dec, 10:00", and whether that has passed. */
export function dueText(todo: Pick<Todo, "due" | "due_kind">, zone: string, now: Date = new Date()): { text: string; overdue: boolean } {
  if (!todo.due) return { text: "", overdue: false };
  if (todo.due_kind === "date") {
    return { text: `Due ${dayText(todo.due)}`, overdue: todo.due < todayIn(zone, now) };
  }
  const { date } = localParts(todo.due, zone);
  return {
    text: `Due ${dayText(date)}, ${timeText(todo.due, zone)}`,
    overdue: new Date(todo.due).getTime() < now.getTime(),
  };
}

export function eventTimeText(item: CalEvent, zone: string): string {
  if (item.all_day) {
    const last = addDays(item.end, -1);
    return last === item.start ? "All day" : `All day, ${dayText(item.start)} – ${dayText(last)}`;
  }
  return `${timeText(item.start, zone)} – ${timeText(item.end, zone)}`;
}

export function sourceWords(source: Pick<Source, "kind">): string {
  return source.kind === "caldav" ? "CalDAV calendar" : "ICS feed, read-only";
}
