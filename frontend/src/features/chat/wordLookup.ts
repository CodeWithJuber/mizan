/**
 * Reads one word's entry from `POST /api/v1/root-analyze` (Sarf: the Quranic
 * Arabic Corpus) into what the chat's word popover shows.
 */
import type { AnalyzeWordResponse, Provenance } from "../../types/morphology";

const PROVENANCE: Record<string, Provenance> = {
  quran: "verified",
  inferred: "heuristic",
};

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/** The analysis of `word` in a root-analyze payload; root "" when Sarf found none. */
export function readRootAnalysis(payload: unknown, word: string): AnalyzeWordResponse {
  const body = (payload ?? {}) as { analysis?: unknown; source?: unknown };
  const entries = Array.isArray(body.analysis) ? body.analysis : [];
  const entry = (entries[0] ?? {}) as Record<string, unknown>;
  const provenance = PROVENANCE[text(entry.source)] ?? "unavailable";
  const pattern = text(entry.pattern);
  return {
    word: text(entry.surface) || word,
    root: provenance === "unavailable" ? "" : text(entry.root_letters),
    root_provenance: provenance,
    pattern,
    pattern_provenance: provenance,
    wazn: pattern || null,
    wazn_provenance: provenance,
    provenance,
    source: text(body.source),
    meaning: text(entry.meaning) || text(entry.gloss) || undefined,
    pos: text(entry.pos) || undefined,
  };
}

/**
 * Where a key moves focus among a paragraph's word buttons (a roving tab stop: one
 * Tab stop per paragraph, arrows between its words); null for any other key.
 * Left and right follow the reading direction, so in a right-to-left line Left is next.
 */
export function wordFocusTarget(key: string, index: number, count: number, rtl: boolean): number | null {
  if (count <= 0 || index < 0) return null;
  const forward = rtl ? "ArrowLeft" : "ArrowRight";
  const back = rtl ? "ArrowRight" : "ArrowLeft";
  if (key === forward || key === "ArrowDown") return Math.min(count - 1, index + 1);
  if (key === back || key === "ArrowUp") return Math.max(0, index - 1);
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}
