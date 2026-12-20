import { describe, expect, it } from "vitest";
import {
  cronProblem,
  describe as words,
  describeJob,
  fromCron,
  intervalWords,
  kindsOffered,
  nextRun,
  toCron,
  type Schedule,
} from "./schedule";
import { jobRuns, watcherRuns } from "./runs";

// Words ⇄ cron, both ways: each row's words write that cron, and the cron reads back as
// the same words.
const TABLE: [Schedule, string, string][] = [
  [{ kind: "daily", time: "09:00" }, "0 9 * * *", "Every day at 09:00"],
  [{ kind: "daily", time: "00:05" }, "5 0 * * *", "Every day at 00:05"],
  [{ kind: "daily", time: "23:59" }, "59 23 * * *", "Every day at 23:59"],
  [{ kind: "weekly", day: 1, time: "08:30" }, "30 8 * * 1", "Every Monday at 08:30"],
  [{ kind: "weekly", day: 0, time: "07:00" }, "0 7 * * 0", "Every Sunday at 07:00"],
  [{ kind: "weekly", day: 5, time: "13:15" }, "15 13 * * 5", "Every Friday at 13:15"],
  [{ kind: "hourly" }, "0 * * * *", "Every hour"],
];

describe("words and cron", () => {
  it.each(TABLE)("%o writes %s and reads back as %s", (schedule, cron, said) => {
    expect(toCron(schedule)).toBe(cron);
    expect(fromCron(cron)).toEqual(schedule);
    expect(words(schedule)).toBe(said);
    expect(words(fromCron(toCron(schedule))!)).toBe(said);
  });

  it("reads Sunday written as 7 as Sunday", () => {
    expect(fromCron("0 7 * * 7")).toEqual({ kind: "weekly", day: 0, time: "07:00" });
  });

  it.each(["*/15 * * * *", "0 9 1 * *", "0 9 * * 1-5", "30 * * * *", "0 9 * 6 *", "0 24 * * *", "", "0 9 * *"])(
    "leaves %j to Advanced (no words for it)",
    (cron) => {
      expect(fromCron(cron)).toBeNull();
    },
  );
});

describe("describeJob", () => {
  it("always names the zone, as the reader's own when it is (#131)", () => {
    expect(describeJob("0 9 * * *", "Asia/Karachi", "Asia/Karachi")).toBe("Every day at 09:00 (your time, Asia/Karachi)");
    expect(describeJob("0 9 * * *", "Europe/London", "Asia/Karachi")).toBe("Every day at 09:00 (Europe/London time)");
  });

  it("reads a job saved with no zone in UTC, as the server does", () => {
    expect(describeJob("0 9 * * *", null, "Asia/Karachi")).toBe("Every day at 09:00 (UTC time)");
    expect(describeJob("0 9 * * *", undefined, "UTC")).toBe("Every day at 09:00 (your time, UTC)");
  });

  it("shows a cron it cannot put in words as it is", () => {
    expect(describeJob("*/15 * * * *", "UTC", "Asia/Karachi")).toBe("A custom schedule (*/15 * * * *) (UTC time)");
  });
});

describe("cronProblem", () => {
  it("accepts what the picker writes and a valid cron", () => {
    for (const [, cron] of TABLE) expect(cronProblem(cron)).toBeNull();
    expect(cronProblem("*/15 9-17 * * 1-5")).toBeNull();
  });

  it("names the field and the fix", () => {
    expect(cronProblem("0 9 * *")).toMatch(/Enter 5 fields/);
    expect(cronProblem("0 25 * * *")).toBe("The hour must be between 0 and 23");
    expect(cronProblem("0 9 * * mon")).toBe('Could not read "mon" in the weekday field');
  });
});

// The next run is read on the zone's clock, as the server reads the cron
// (qadr.next_run_after): 09:00 in London stays 09:00 there across both clock changes.
describe("nextRun around a clock change", () => {
  const daily: Schedule = { kind: "daily", time: "09:00" };

  it.each([
    // London's clocks go forward on 29 March 2026: 09:00 BST is 08:00 UTC.
    ["2026-03-28T10:00:00Z", "Europe/London", "2026-03-29T08:00:00.000Z"],
    // And back on 25 October 2026: 09:00 GMT is 09:00 UTC.
    ["2026-10-24T10:00:00Z", "Europe/London", "2026-10-25T09:00:00.000Z"],
    // The day before each change, still on the old clock.
    ["2026-03-27T10:00:00Z", "Europe/London", "2026-03-28T09:00:00.000Z"],
    ["2026-10-23T10:00:00Z", "Europe/London", "2026-10-24T08:00:00.000Z"],
    // New York changes on other days (8 March, 1 November 2026).
    ["2026-03-07T15:00:00Z", "America/New_York", "2026-03-08T13:00:00.000Z"],
    ["2026-10-31T15:00:00Z", "America/New_York", "2026-11-01T14:00:00.000Z"],
    // No clock change: Karachi is UTC+5 all year; UTC is UTC.
    ["2026-03-28T10:00:00Z", "Asia/Karachi", "2026-03-29T04:00:00.000Z"],
    ["2026-03-28T10:00:00Z", "UTC", "2026-03-29T09:00:00.000Z"],
  ])("from %s in %s: %s", (from, zone, expected) => {
    expect(nextRun(daily, zone, new Date(from)).toISOString()).toBe(expected);
  });

  it("is later today when today's time has not come", () => {
    expect(nextRun(daily, "UTC", new Date("2026-03-28T08:59:00Z")).toISOString()).toBe("2026-03-28T09:00:00.000Z");
  });

  it("finds the next Monday, across the change", () => {
    const monday: Schedule = { kind: "weekly", day: 1, time: "08:30" };
    // Saturday 28 March: the next Monday (30 March) is after the clocks went forward.
    expect(nextRun(monday, "Europe/London", new Date("2026-03-28T10:00:00Z")).toISOString())
      .toBe("2026-03-30T07:30:00.000Z");
    // On a Monday after its time: a week later.
    expect(nextRun(monday, "UTC", new Date("2026-03-30T09:00:00Z")).toISOString())
      .toBe("2026-04-06T08:30:00.000Z");
  });

  it("runs every hour at the hour of the zone's clock", () => {
    const hourly: Schedule = { kind: "hourly" };
    expect(nextRun(hourly, "UTC", new Date("2026-03-28T10:20:00Z")).toISOString()).toBe("2026-03-28T11:00:00.000Z");
    // Kolkata is UTC+5:30: its hour starts at half past in UTC.
    expect(nextRun(hourly, "Asia/Kolkata", new Date("2026-03-28T10:20:00Z")).toISOString()).toBe("2026-03-28T10:30:00.000Z");
  });
});

describe("run history", () => {
  it("puts a job's runs in words, with their chat and record", () => {
    const rows = jobRuns({ runs: [
      { at: "2026-12-08T09:00:00+00:00", outcome: "held", detail: "1 action(s) wait for your approval", chat_id: "schedule-ab", run_record: "r1", agent: "Coder", note: null },
      { at: "2026-12-07T09:00:00+00:00", outcome: "failed", detail: "No agent available", chat_id: null, run_record: null, agent: null, note: "The agent this was set to use is gone" },
      { outcome: "done" },
      null,
    ] });
    expect(rows).toHaveLength(2);
    expect(rows[0]).toMatchObject({ label: "Waiting for you", tone: "warning", chatId: "schedule-ab", runRecord: "r1", agent: "Coder" });
    expect(rows[1]).toMatchObject({ label: "Failed", tone: "destructive", chatId: null, note: "The agent this was set to use is gone" });
  });

  it("links a watcher's firing to the Muraqabah chat only when it left a notice", () => {
    const rows = watcherRuns({ session_id: "muraqabah-u1", runs: [
      { at: "2026-12-08T02:00:00+00:00", outcome: "notice", notice_id: "n1", notice_status: "held", note: null },
      { at: "2026-12-07T02:00:00+00:00", outcome: "quiet", notice_id: null, notice_status: null, note: null },
    ] });
    expect(rows[0]).toMatchObject({ label: "Sent a notice", chatId: "muraqabah-u1", detail: "Its notice: held for salah" });
    expect(rows[1]).toMatchObject({ label: "Nothing to say", tone: "muted", chatId: null, detail: null });
  });

  it("is empty for anything that is not a list of runs", () => {
    expect(jobRuns(null)).toEqual([]);
    expect(jobRuns({ runs: "no" })).toEqual([]);
    expect(watcherRuns(undefined)).toEqual([]);
  });

  it("says an unknown outcome in words instead of hiding it", () => {
    expect(jobRuns({ runs: [{ at: "2026-12-08T09:00:00Z", outcome: "stopped" }] })[0]).toMatchObject({ label: "stopped", tone: "muted" });
  });
});

describe("the least time between runs (review F1)", () => {
  it("offers every hour only while the server allows it", () => {
    expect(kindsOffered(null)).toEqual(["daily", "weekly", "hourly"]);
    expect(kindsOffered(60)).toEqual(["daily", "weekly", "hourly"]);
    expect(kindsOffered(15)).toEqual(["daily", "weekly", "hourly"]);
    expect(kindsOffered(61)).toEqual(["daily", "weekly"]);
    expect(kindsOffered(1440)).toEqual(["daily", "weekly"]);
  });

  it("says the minimum in the server's words", () => {
    expect(intervalWords(60)).toBe("once an hour");
    expect(intervalWords(1440)).toBe("once a day");
    expect(intervalWords(120)).toBe("once every 2 hours");
    expect(intervalWords(15)).toBe("once every 15 minutes");
    expect(intervalWords(1)).toBe("once a minute");
  });
});

describe("run history after the review", () => {
  it("says a skipped run in words", () => {
    const [row] = jobRuns({ runs: [{ at: "2026-12-08T09:00:00Z", outcome: "skipped", detail: "Not run: its run before had not finished." }] });
    expect(row).toMatchObject({ label: "Skipped", tone: "muted", detail: "Not run: its run before had not finished." });
  });

  it("links no chat that was erased, and says it was", () => {
    const [row] = jobRuns({ runs: [{ at: "2026-12-08T09:00:00Z", outcome: "done", chat_id: null, chat_erased: true }] });
    expect(row.chatId).toBeNull();
    expect(row.detail).toBe("Its chat was erased.");
  });
});
