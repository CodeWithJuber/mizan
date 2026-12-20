/**
 * A schedule in plain words, and the cron the server keeps (docs/automation.md).
 *
 * The server reads a job's cron on the clock of the time zone saved with it (`tz`),
 * so "Every day at 09:00" saved in London stays 09:00 there across a clock change:
 * the words and the cron say the same wall-clock time, and no conversion to UTC is
 * made here. A job saved before jobs kept a zone has none and is read in UTC.
 */

export const WEEKDAYS = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
] as const;

/** The schedules the picker writes; anything else is a cron under Advanced. */
export type Schedule =
  | { kind: "daily"; time: string }
  | { kind: "weekly"; day: number; time: string }
  | { kind: "hourly" };

const CLOCK = /^([01]\d|2[0-3]):([0-5]\d)$/;
const NUMBER = /^\d{1,2}$/;

function clock(time: string): [number, number] | null {
  const found = CLOCK.exec(time);
  return found ? [Number(found[1]), Number(found[2])] : null;
}

const pad = (value: number) => String(value).padStart(2, "0");

/** The cron the server keeps for a schedule ("Every Monday at 08:30" → "30 8 * * 1"). */
export function toCron(schedule: Schedule): string {
  if (schedule.kind === "hourly") return "0 * * * *";
  const [hour, minute] = clock(schedule.time) ?? [9, 0];
  const day = schedule.kind === "weekly" ? String(((schedule.day % 7) + 7) % 7) : "*";
  return `${minute} ${hour} * * ${day}`;
}

/** The schedule a cron says, when it is one the picker writes; otherwise null. */
export function fromCron(cron: string): Schedule | null {
  const fields = cron.trim().split(/\s+/);
  if (fields.length !== 5) return null;
  const [minute, hour, dom, month, dow] = fields;
  if (dom !== "*" || month !== "*") return null;
  if (minute === "0" && hour === "*" && dow === "*") return { kind: "hourly" };
  if (!NUMBER.test(minute) || !NUMBER.test(hour)) return null;
  const [m, h] = [Number(minute), Number(hour)];
  if (m > 59 || h > 23) return null;
  const time = `${pad(h)}:${pad(m)}`;
  if (dow === "*") return { kind: "daily", time };
  if (!/^[0-7]$/.test(dow)) return null;
  return { kind: "weekly", day: Number(dow) % 7, time };
}

export type ScheduleKind = Schedule["kind"];

/** The kinds the picker offers when the server keeps `minInterval` minutes between two
 * runs (null: no minimum, as for administrators): it never offers what would be refused. */
export function kindsOffered(minInterval: number | null | undefined): ScheduleKind[] {
  const kinds: ScheduleKind[] = ["daily", "weekly"];
  if (minInterval == null || minInterval <= 60) kinds.push("hourly");
  return kinds;
}

/** The minimum in the words the server's refusal uses: 60 → "once an hour". */
export function intervalWords(minutes: number): string {
  if (minutes === 1) return "once a minute";
  if (minutes === 1440) return "once a day";
  if (minutes === 60) return "once an hour";
  if (minutes % 60 === 0) return `once every ${minutes / 60} hours`;
  return `once every ${minutes} minutes`;
}

/** The schedule in words: "Every day at 09:00", "Every Monday at 08:30", "Every hour". */
export function describe(schedule: Schedule): string {
  if (schedule.kind === "hourly") return "Every hour";
  if (schedule.kind === "daily") return `Every day at ${schedule.time}`;
  return `Every ${WEEKDAYS[schedule.day] ?? "week"} at ${schedule.time}`;
}

/** A job's cron in words, naming its zone when it is not the reader's own. */
export function describeJob(cron: string, tz: string | null | undefined, viewer: string): string {
  const schedule = fromCron(cron);
  const zone = tz || "UTC";
  const words = schedule ? describe(schedule) : `A custom schedule (${cron.trim()})`;
  // Always the zone, so a time never reads as unanchored (#131).
  return zone === viewer ? `${words} (your time, ${zone})` : `${words} (${zone} time)`;
}

/** Why a cron cannot be saved, in words, or null when it can. */
export function cronProblem(cron: string): string | null {
  const parts = cron.trim().split(/\s+/);
  if (parts.length !== 5) return "Enter 5 fields: minute hour day month weekday (for example 0 9 * * *)";
  const ranges: [number, number][] = [[0, 59], [0, 23], [1, 31], [1, 12], [0, 7]];
  const names = ["minute", "hour", "day", "month", "weekday"];
  for (let i = 0; i < 5; i++) {
    for (const token of parts[i].split(",")) {
      const found = token.match(/^\*(\/(\d+))?$|^(\d+)(?:-(\d+))?(\/(\d+))?$/);
      if (!found) return `Could not read "${parts[i]}" in the ${names[i]} field`;
      const numbers = [found[2], found[3], found[4], found[6]].filter(Boolean).map(Number);
      const [low, high] = ranges[i];
      if (numbers.some((n) => n < low || n > high)) return `The ${names[i]} must be between ${low} and ${high}`;
    }
  }
  return null;
}

/** The reader's own time zone (the browser's), UTC when it cannot be read. */
export function browserZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

interface Wall {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
}

function wallClock(at: Date, zone: string): Wall {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: zone,
    hourCycle: "h23",
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
  }).formatToParts(at);
  const part = (type: string) => Number(parts.find((p) => p.type === type)?.value ?? 0);
  return { year: part("year"), month: part("month"), day: part("day"), hour: part("hour"), minute: part("minute") };
}

/** The moment a wall-clock time in a zone falls at (Date.UTC carries day overflow). */
function atWallClock(year: number, month: number, day: number, hour: number, minute: number, zone: string): Date {
  const asUtc = Date.UTC(year, month - 1, day, hour, minute);
  const offsetAt = (instant: number) => {
    const wall = wallClock(new Date(instant), zone);
    return Date.UTC(wall.year, wall.month - 1, wall.day, wall.hour, wall.minute) - instant;
  };
  const first = asUtc - offsetAt(asUtc);
  const second = asUtc - offsetAt(first);
  return new Date(second);
}

/** When a schedule next runs after `from`, read on `zone`'s clock as the server does. */
export function nextRun(schedule: Schedule, zone: string, from: Date): Date {
  const now = wallClock(from, zone);
  if (schedule.kind === "hourly") {
    return atWallClock(now.year, now.month, now.day, now.hour + 1, 0, zone);
  }
  const [hour, minute] = clock(schedule.time) ?? [9, 0];
  for (let ahead = 0; ahead <= 8; ahead++) {
    const date = new Date(Date.UTC(now.year, now.month - 1, now.day + ahead));
    if (schedule.kind === "weekly" && date.getUTCDay() !== schedule.day) continue;
    const at = atWallClock(date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate(), hour, minute, zone);
    if (at.getTime() > from.getTime()) return at;
  }
  return atWallClock(now.year, now.month, now.day + 7, hour, minute, zone);
}
