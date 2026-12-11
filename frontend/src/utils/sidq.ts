/**
 * Sidq, the Truth Gate: what MIZAN corrected, removed or marked before showing an
 * answer, and how many links the model wrote that MIZAN did not open (it never
 * opens one: the address could carry the person's data out).
 */

export interface SidqItem {
  kind: string;
  detail: string;
}

export interface SidqReport {
  mode: "strict" | "flag";
  /** The gate's one-line summary (channels without a notes view print it). */
  note?: string;
  corrected?: SidqItem[];
  removed?: SidqItem[];
  flagged?: SidqItem[];
  /** Links the model wrote that no tool result or the person's words hold. */
  links?: { unopened?: number };
}

const KIND_LABELS: Record<string, string> = {
  arithmetic: "Arithmetic",
  quote: "Quoted text",
  action: "Claimed action",
  citation: "Citation",
  link: "Link",
  hadith_source: "Hadith source",
  mushaf_script: "Mushaf script",
};

/** Marks that say where something is, not that it lacks support. */
const STATED = new Set(["hadith_source", "mushaf_script"]);

const items = (list: unknown): SidqItem[] => (Array.isArray(list) ? (list as SidqItem[]) : []);

/** How many links the model wrote that MIZAN did not open; 0 when none. */
export function unopenedLinks(report: SidqReport): number {
  const count = report.links?.unopened;
  return typeof count === "number" && Number.isInteger(count) && count > 0 ? count : 0;
}

/** A report worth showing: the gate changed or marked something, or left links unopened. */
export function isSidq(value: unknown): value is SidqReport {
  if (!value || typeof value !== "object") return false;
  const report = value as SidqReport;
  const changes = items(report.corrected).length + items(report.removed).length + items(report.flagged).length;
  return changes > 0 || unopenedLinks(report) > 0;
}

export function sidqHeadline(report: SidqReport): string {
  const [corrected, removed, flagged] = [items(report.corrected), items(report.removed), items(report.flagged)];
  const unopened = unopenedLinks(report);
  const parts = [
    corrected.length ? `${corrected.length} corrected` : "",
    removed.length ? `${removed.length} removed` : "",
    flagged.length ? `${flagged.length} marked` : "",
    unopened ? `${unopened} ${unopened === 1 ? "link" : "links"} not opened` : "",
  ].filter(Boolean);
  return `Truth Gate: ${parts.join(", ")}`;
}

/** The unopened links in a plain sentence; empty when there are none. */
export function sidqLinksNote(report: SidqReport): string {
  const unopened = unopenedLinks(report);
  if (!unopened) return "";
  return unopened === 1
    ? "1 link was written by the model. MIZAN did not open it."
    : `${unopened} links were written by the model. MIZAN did not open them.`;
}

/** Every change as one line: what it was and what MIZAN did. */
export function sidqLines(report: SidqReport): string[] {
  const line = (verb: string) => (item: SidqItem) => `${KIND_LABELS[item.kind] ?? item.kind} ${verb}: ${item.detail}`;
  return [
    ...items(report.corrected).map(line("corrected")),
    ...items(report.removed).map(line("removed")),
    ...items(report.flagged).map((item) =>
      STATED.has(item.kind) ? `${KIND_LABELS[item.kind]}: ${item.detail}` : line("not backed")(item),
    ),
  ];
}
