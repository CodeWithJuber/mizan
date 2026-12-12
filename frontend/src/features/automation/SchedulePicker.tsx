/**
 * The schedule of a job in plain words: how often, which day, what time. It writes the
 * cron the server keeps and says it back in words, on the person's own clock; the cron
 * itself is only under Advanced (docs/automation.md).
 */
import { useId, useState } from "react";
import {
  WEEKDAYS,
  cronProblem,
  describe,
  fromCron,
  intervalWords,
  kindsOffered,
  nextRun,
  toCron,
  type Schedule,
} from "./schedule";

const DEFAULT_TIME = "09:00";

function label(date: Date, zone: string): string {
  try {
    return date.toLocaleString(undefined, {
      timeZone: zone, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
    });
  } catch {
    return date.toLocaleString();
  }
}

export function SchedulePicker({
  cron,
  onChange,
  zone,
  minInterval = null,
}: {
  cron: string;
  onChange: (cron: string) => void;
  zone: string;
  /** The least minutes between two runs the server allows you (null: no minimum). */
  minInterval?: number | null;
}) {
  const id = useId();
  // "Next run" is counted from when the picker opened; it is a preview, not a promise.
  const [now] = useState(() => new Date());
  const schedule = fromCron(cron);
  const problem = cronProblem(cron);
  const time = schedule && schedule.kind !== "hourly" ? schedule.time : DEFAULT_TIME;
  const day = schedule?.kind === "weekly" ? schedule.day : 1;

  const choose = (next: Schedule) => onChange(toCron(next));
  const offered = kindsOffered(minInterval);
  // A saved schedule the picker no longer offers (every hour, under a longer minimum)
  // shows as a custom one, so the list never holds a choice the server would refuse.
  const kind = schedule && offered.includes(schedule.kind) ? schedule.kind : "custom";
  const limit = minInterval != null ? ` Runs at most ${intervalWords(minInterval)}.` : "";

  return (
    <fieldset className="space-y-2">
      <legend className="form-label">How often?</legend>
      <div className="flex flex-wrap items-end gap-2">
        <label className="space-y-1 text-xs text-muted-foreground" htmlFor={`${id}-kind`}>
          <span className="block">Repeat</span>
          <select
            id={`${id}-kind`}
            className="form-select min-h-[44px]"
            value={kind}
            onChange={(event) => {
              const value = event.target.value;
              if (value === "hourly") choose({ kind: "hourly" });
              else if (value === "weekly") choose({ kind: "weekly", day, time });
              else if (value === "daily") choose({ kind: "daily", time });
            }}
          >
            <option value="daily">Every day</option>
            <option value="weekly">Every week</option>
            {offered.includes("hourly") && <option value="hourly">Every hour</option>}
            {kind === "custom" && <option value="custom">A custom schedule</option>}
          </select>
        </label>
        {kind === "weekly" && (
          <label className="space-y-1 text-xs text-muted-foreground" htmlFor={`${id}-day`}>
            <span className="block">On</span>
            <select
              id={`${id}-day`}
              className="form-select min-h-[44px]"
              value={day}
              onChange={(event) => choose({ kind: "weekly", day: Number(event.target.value), time })}
            >
              {WEEKDAYS.map((name, index) => (
                <option key={name} value={index}>{name}</option>
              ))}
            </select>
          </label>
        )}
        {(kind === "daily" || kind === "weekly") && (
          <label className="space-y-1 text-xs text-muted-foreground" htmlFor={`${id}-time`}>
            <span className="block">At</span>
            <input
              id={`${id}-time`}
              type="time"
              className="form-input min-h-[44px]"
              value={time}
              onChange={(event) => {
                const value = event.target.value || DEFAULT_TIME;
                choose(kind === "weekly" ? { kind: "weekly", day, time: value } : { kind: "daily", time: value });
              }}
            />
          </label>
        )}
      </div>
      <p className="text-xs text-foreground" aria-live="polite" id={`${id}-said`}>
        {schedule && kind !== "custom"
          ? `${describe(schedule)}, ${zone} time. Next run: ${label(nextRun(schedule, zone, now), zone)}.`
          : problem
            ? "Fix the cron under Advanced, or choose how often above."
            : `A custom schedule, read on ${zone} time.`}
      </p>
      <details className="text-xs" open={kind === "custom"}>
        <summary className="inline-flex min-h-6 cursor-pointer items-center rounded-sm text-muted-foreground focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50">
          Advanced: the schedule as cron
        </summary>
        <div className="mt-2 space-y-1">
          <label className="form-label" htmlFor={`${id}-cron`}>
            Cron (minute hour day month weekday)
          </label>
          <input
            id={`${id}-cron`}
            className="form-input font-mono"
            value={cron}
            aria-invalid={Boolean(problem)}
            aria-describedby={`${id}-cron-help`}
            onChange={(event) => onChange(event.target.value)}
          />
          <p id={`${id}-cron-help`} className={problem ? "text-destructive" : "text-muted-foreground"}>
            {problem ?? `Read on ${zone} time. * means every: 0 9 * * 1-5 is 09:00 on weekdays.${limit}`}
          </p>
        </div>
      </details>
    </fieldset>
  );
}
