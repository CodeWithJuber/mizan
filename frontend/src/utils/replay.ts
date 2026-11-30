/**
 * Replaying a run record (Katib): the moments worth jumping to, the pauses between
 * steps when it plays at 1x–8x, and each sub-agent's steps under its label. Pure
 * functions over the record's steps.
 */

export interface ReplayStep {
  seq: number;
  at: number; // seconds since the epoch
  kind: string;
  tool?: string;
  result?: unknown;
  /** A sub-agent's step: its id ("angle-2") and label (its objective). The lead's steps have none. */
  by?: string;
  by_label?: string;
}

/** One entry of a replay as shown: a step of the lead's, or one sub-agent's steps. */
export type ReplayEntry<S extends ReplayStep = ReplayStep> =
  | { kind: "step"; step: S }
  | { kind: "agent"; by: string; label: string; steps: S[] };

/** Each sub-agent's steps under one entry, placed where its first step was, its own steps
 * in recorded order; the lead's steps stay where they were. Sub-agents running at once
 * interleave in the record, and read apart here. A run with no ``by`` is one entry per step. */
export function grouped<S extends ReplayStep>(steps: S[]): ReplayEntry<S>[] {
  const entries: ReplayEntry<S>[] = [];
  const agents = new Map<string, Extract<ReplayEntry<S>, { kind: "agent" }>>();
  for (const step of steps) {
    const by = typeof step.by === "string" ? step.by : "";
    if (!by) {
      entries.push({ kind: "step", step });
      continue;
    }
    let agent = agents.get(by);
    if (!agent) {
      agent = { kind: "agent", by, label: by, steps: [] };
      agents.set(by, agent);
      entries.push(agent);
    }
    if (agent.label === by && typeof step.by_label === "string" && step.by_label.trim()) agent.label = step.by_label;
    agent.steps.push(step);
  }
  return entries;
}

export type HighlightKind = "error" | "denied" | "held" | "loop" | "wait";

export interface Highlight {
  seq: number;
  kind: HighlightKind;
  label: string;
}

// A gap this long between two steps is worth a look (a slow tool, a person waited on).
export const LONG_WAIT_SECONDS = 30;
// Playing, no pause between steps lasts longer than this, whatever the speed.
export const MAX_PAUSE_MS = 3000;

function record(result: unknown): Record<string, unknown> | null {
  return result && typeof result === "object" && !Array.isArray(result) ? (result as Record<string, unknown>) : null;
}

/** What a tool step's result says about how it ended. */
export function outcome(step: ReplayStep): "error" | "denied" | "held" | "ok" {
  const result = record(step.result);
  if (!result) return "ok";
  if (result.declined) return "denied";
  if (result.held_for_approval) return "held";
  if (result.error) return "error";
  if (typeof result.exit_code === "number" && result.exit_code !== 0) return "error";
  if (result.cut && typeof result.text === "string" && /"error"\s*:\s*"[^"]/.test(result.text)) return "error";
  return "ok";
}

function seconds(value: number) {
  const s = Math.round(value);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

/** The moments of a run worth a look, in order: failed, denied or held tool calls, the
 * same tool failing three times or more in a row (counted per sub-agent, so sub-agents
 * running at once never add up), and long waits between steps. */
export function highlights(steps: ReplayStep[]): Highlight[] {
  const found: Highlight[] = [];
  const streaks = new Map<string, { tool: string; count: number }>(); // by sub-agent; "" is the lead
  steps.forEach((step, index) => {
    const previous = steps[index - 1];
    if (previous && step.at - previous.at >= LONG_WAIT_SECONDS) {
      found.push({ seq: step.seq, kind: "wait", label: `Waited ${seconds(step.at - previous.at)}` });
    }
    if (step.kind !== "tool") return;
    const how = outcome(step);
    const tool = step.tool ?? "tool";
    const actor = typeof step.by === "string" ? step.by : "";
    if (how === "error") {
      found.push({ seq: step.seq, kind: "error", label: `${tool} failed` });
      const before = streaks.get(actor);
      const streak = before && before.tool === tool ? { tool, count: before.count + 1 } : { tool, count: 1 };
      streaks.set(actor, streak);
      if (streak.count === 3) found.push({ seq: step.seq, kind: "loop", label: `${tool} failed 3 times in a row` });
    } else {
      streaks.delete(actor);
      if (how === "denied") found.push({ seq: step.seq, kind: "denied", label: `${tool} denied` });
      if (how === "held") found.push({ seq: step.seq, kind: "held", label: `${tool} held for approval` });
    }
  });
  return found;
}

/** Milliseconds to wait before showing each step (the first at once), at ``speed``. */
export function pauses(steps: ReplayStep[], speed: number): number[] {
  const rate = speed > 0 ? speed : 1;
  return steps.map((step, index) => {
    if (index === 0) return 0;
    const gap = Math.max(0, step.at - steps[index - 1].at) * 1000;
    return Math.min(MAX_PAUSE_MS, gap / rate);
  });
}
