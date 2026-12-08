import { describe, expect, it } from "vitest";
import {
  addDays, agenda, allDayOn, dueInstant, dueText, hijriLabel, hijriShort, layoutDay, localParts,
  prayerBlocks, rangeFor, weekStart, type CalEvent, type Day,
} from "./logic";

function event(id: string, start: string, end: string, extra: Partial<CalEvent> = {}): CalEvent {
  return {
    id, kind: "ics", source: "Family", source_id: "s1", uid: id, title: id, start, end,
    all_day: false, location: "", notes: "", ...extra,
  };
}

const LONDON = "Europe/London";

describe("dates", () => {
  it("adds days across months, years and a leap day", () => {
    expect(addDays("2026-12-30", 3)).toBe("2027-01-02");
    expect(addDays("2028-02-28", 1)).toBe("2028-02-29");
    expect(addDays("2027-03-01", -1)).toBe("2027-02-28");
  });

  it("starts a week on Monday", () => {
    expect(weekStart("2026-12-08")).toBe("2026-12-07"); // a Tuesday
    expect(weekStart("2026-12-07")).toBe("2026-12-07");
    expect(weekStart("2027-01-03")).toBe("2026-12-28"); // a Sunday, across the year
  });

  it("asks a week for the week view and two weeks for the agenda", () => {
    expect(rangeFor("week", "2026-12-08")).toEqual({ from: "2026-12-07", to: "2026-12-14" });
    expect(rangeFor("agenda", "2026-12-08")).toEqual({ from: "2026-12-08", to: "2026-12-22" });
  });
});

describe("time zones", () => {
  it("reads an instant's local date and minutes, daylight saving included", () => {
    expect(localParts("2027-03-27T09:00:00Z", LONDON)).toEqual({ date: "2027-03-27", minutes: 540 });
    expect(localParts("2027-03-29T09:00:00Z", LONDON)).toEqual({ date: "2027-03-29", minutes: 600 });
    expect(localParts("2026-12-08T20:00:00Z", "Asia/Karachi")).toEqual({ date: "2026-12-09", minutes: 60 });
  });

  it("falls back to UTC for a zone it does not know", () => {
    expect(localParts("2026-12-08T20:00:00Z", "Mars/Base")).toEqual({ date: "2026-12-08", minutes: 1200 });
  });

  it("turns a due date and time where the person is into one instant", () => {
    expect(dueInstant("2027-03-28", "10:00", LONDON)).toBe("2027-03-28T09:00:00Z"); // summer time
    expect(dueInstant("2027-03-27", "10:00", LONDON)).toBe("2027-03-27T10:00:00Z");
    expect(dueInstant("2026-12-20", "", LONDON)).toBe("2026-12-20"); // a date alone stays a date
    expect(dueInstant("", "10:00", LONDON)).toBeNull();
  });
});

describe("layoutDay", () => {
  it("places events by their local wall-clock minutes", () => {
    const [block] = layoutDay([event("a", "2026-12-08T04:00:00Z", "2026-12-08T05:30:00Z")], "2026-12-08", "Asia/Karachi");
    expect(block).toMatchObject({ start: 540, end: 630, column: 0, columns: 1 });
  });

  it("puts overlapping events side by side and a later free one back in one column", () => {
    const blocks = layoutDay(
      [
        event("a", "2026-12-08T09:00:00Z", "2026-12-08T10:00:00Z"),
        event("b", "2026-12-08T09:30:00Z", "2026-12-08T11:00:00Z"),
        event("c", "2026-12-08T10:00:00Z", "2026-12-08T10:30:00Z"),
        event("d", "2026-12-08T12:00:00Z", "2026-12-08T13:00:00Z"),
      ],
      "2026-12-08",
      "UTC",
    );
    const byId = Object.fromEntries(blocks.map((b) => [b.event.id, [b.column, b.columns]]));
    expect(byId).toEqual({ a: [0, 2], b: [1, 2], c: [0, 2], d: [0, 1] });
  });

  it("splits an event that crosses midnight between its days", () => {
    const night = [event("n", "2026-12-08T22:00:00Z", "2026-12-09T02:00:00Z")];
    expect(layoutDay(night, "2026-12-08", "UTC")[0]).toMatchObject({ start: 1320, end: 1440 });
    expect(layoutDay(night, "2026-12-09", "UTC")[0]).toMatchObject({ start: 0, end: 120 });
    // Ending exactly at midnight belongs to the day before only.
    const late = [event("l", "2026-12-08T23:00:00Z", "2026-12-09T00:00:00Z")];
    expect(layoutDay(late, "2026-12-09", "UTC")).toEqual([]);
  });

  it("keeps wall-clock times on the days the clocks change", () => {
    // 28 March 2027: London's clocks go from 01:00 to 02:00. 00:30–03:30 is two hours long.
    const spring = layoutDay([event("s", "2027-03-28T00:30:00Z", "2027-03-28T02:30:00Z")], "2027-03-28", LONDON);
    expect(spring[0]).toMatchObject({ start: 30, end: 210 });
    // 31 October 2027: 01:00–02:00 happens twice; the second 01:30 still reads 01:30.
    const autumn = layoutDay([event("f", "2027-10-31T01:30:00Z", "2027-10-31T02:30:00Z")], "2027-10-31", LONDON);
    expect(autumn[0]).toMatchObject({ start: 90, end: 150 });
  });

  it("gives a moment with no length a visible block and leaves all-day events out", () => {
    const blocks = layoutDay(
      [
        event("m", "2026-12-08T09:00:00Z", "2026-12-08T09:00:00Z"),
        event("d", "2026-12-08", "2026-12-09", { all_day: true }),
      ],
      "2026-12-08",
      "UTC",
    );
    expect(blocks.map((b) => [b.event.id, b.start, b.end])).toEqual([["m", 540, 555]]);
  });
});

describe("all-day events", () => {
  const trip = event("t", "2026-12-24", "2026-12-27", { all_day: true });

  it("cover their dates with the end left out", () => {
    expect(allDayOn([trip], "2026-12-24").map((e) => e.id)).toEqual(["t"]);
    expect(allDayOn([trip], "2026-12-26").map((e) => e.id)).toEqual(["t"]);
    expect(allDayOn([trip], "2026-12-27")).toEqual([]);
    expect(allDayOn([trip], "2026-12-23")).toEqual([]);
  });

  it("are dates wherever the person is, never moved by a time zone", () => {
    const days = [day("2026-12-24"), day("2026-12-25")];
    const groups = agenda([trip], days, "Pacific/Kiritimati");
    expect(groups.map((g) => [g.date, g.allDay.map((e) => e.id)])).toEqual([
      ["2026-12-24", ["t"]],
      ["2026-12-25", ["t"]],
    ]);
  });
});

function day(date: string, extra: Partial<Day> = {}): Day {
  return { date, hijri: null, prayers: [], ...extra };
}

describe("agenda", () => {
  it("lists only the days that hold something, each event in time order", () => {
    const days = [day("2026-12-08"), day("2026-12-09"), day("2026-12-10")];
    const groups = agenda(
      [
        event("late", "2026-12-10T15:00:00Z", "2026-12-10T16:00:00Z"),
        event("early", "2026-12-10T08:00:00Z", "2026-12-10T09:00:00Z"),
      ],
      days,
      "UTC",
    );
    expect(groups.map((g) => [g.date, g.timed.map((b) => b.event.id)])).toEqual([["2026-12-10", ["early", "late"]]]);
  });
});

describe("Hijri labels", () => {
  const hijri = { day: 7, month: 6, year: 1448, month_name: "Jumada al-Akhirah", text: "7 Jumada al-Akhirah 1448 AH" };

  it("come from the server's Umm al-Qura date", () => {
    expect(hijriLabel(day("2026-12-18", { hijri }))).toBe("7 Jumada al-Akhirah 1448 AH");
    expect(hijriShort(day("2026-12-18", { hijri }))).toBe("7 Jumada al-Akhirah");
  });

  it("are empty for a day outside the calendar's range", () => {
    expect(hijriLabel(day("1800-01-01"))).toBe("");
    expect(hijriShort(day("1800-01-01"))).toBe("");
  });
});

describe("prayerBlocks", () => {
  it("places each prayer's quiet time on its day", () => {
    const friday = day("2026-12-11", {
      prayers: [
        { name: "fajr", start: "2026-12-11T00:36:00Z", end: "2026-12-11T01:01:00Z" },
        { name: "jumuah", start: "2026-12-11T06:51:00Z", end: "2026-12-11T08:21:00Z" },
      ],
    });
    expect(prayerBlocks(friday, "Asia/Karachi")).toEqual([
      { name: "fajr", label: "Fajr", start: 336, end: 361 },
      { name: "jumuah", label: "Jumu'ah", start: 711, end: 801 },
    ]);
  });
});

describe("dueText", () => {
  const base = { id: "1", title: "t", notes: "", tz: "UTC", done: false, remind: false, reminder_at: null, created: "", updated: "" };
  const now = new Date("2026-12-08T12:00:00Z");

  it("says a date, or a date and time where the person is, and whether it has passed", () => {
    expect(dueText({ ...base, due: "2026-12-20", due_kind: "date" }, "UTC", now)).toEqual({ text: "Due Sun 20 Dec", overdue: false });
    expect(dueText({ ...base, due: "2026-12-07", due_kind: "date" }, "UTC", now).overdue).toBe(true);
    expect(dueText({ ...base, due: "2026-12-08", due_kind: "date" }, "UTC", now).overdue).toBe(false);
    expect(dueText({ ...base, due: "2026-12-08T05:00:00Z", due_kind: "time" }, "Asia/Karachi", now)).toEqual({
      text: "Due Tue 8 Dec, 10:00", overdue: true,
    });
    expect(dueText({ ...base, due: null, due_kind: null }, "UTC", now)).toEqual({ text: "", overdue: false });
  });
});
