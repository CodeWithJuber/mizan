/**
 * The coding status bar's words (FR-003): how full the model's window was, what the chat
 * has cost, today's money left and whether the project's current files are verified.
 * Pure, so each state is tested on its own.
 */
import { fmtCost, fmtTokens } from "../../utils/responseMetrics";

export interface ContextFill {
  used: number;
  window?: number;
}

/** The last answer's `usage.context`: share of the window, and both sizes in words. */
export function contextLabel(context?: ContextFill | null): { text: string; share: number | null } {
  if (!context || !Number.isFinite(context.used) || context.used < 0) return { text: "Context –", share: null };
  const window = context.window;
  if (!window || !Number.isFinite(window) || window <= 0) {
    return { text: `Context ${fmtTokens(context.used)}`, share: null };
  }
  const share = Math.min(1, context.used / window);
  return { text: `Context ${Math.round(share * 100)}% · ${fmtTokens(context.used)} of ${fmtTokens(window)}`, share };
}

export interface CostParts {
  usd: number;
  estimated: boolean;
}

/** The chat's answers' reported costs summed (an estimate when any one was estimated). */
export function chatCost(usages: { cost_usd?: number; cost_estimated?: boolean }[]): CostParts | null {
  let usd = 0;
  let estimated = false;
  let any = false;
  for (const usage of usages) {
    if (typeof usage.cost_usd !== "number" || !Number.isFinite(usage.cost_usd) || usage.cost_usd < 0) continue;
    usd += usage.cost_usd;
    estimated ||= Boolean(usage.cost_estimated);
    any = true;
  }
  return any ? { usd: Math.round(usd * 1e6) / 1e6, estimated } : null;
}

export function costLabel(cost: CostParts | null): string {
  return cost ? `This chat ${fmtCost(cost.usd, cost.estimated)}` : "This chat –";
}

/** Today's money left from `GET /api/iqtisad` (null while it is not known). */
export function budgetLabel(summary?: { remaining_usd?: { day?: number | null } } | null): string | null {
  if (!summary) return null;
  const day = summary.remaining_usd?.day;
  if (typeof day !== "number" || !Number.isFinite(day)) return "No daily limit";
  return `Today ${fmtCost(Math.max(0, day))} left`;
}

export interface Verification {
  verdict: string;
  passed: boolean;
  stale: boolean;
  counts?: { total: number; pass: number; fail: number; skipped: number } | null;
}

export type Tone = "success" | "warning" | "destructive" | "muted";

/** The project's ForgeKit verification (`GET /api/workspaces/{id}/checkpoints`). Only a
 * passing check of the files as they are now reads "Verified". */
export function verifiedLabel(verification?: Verification | null): { text: string; tone: Tone } {
  if (!verification) return { text: "Not verified yet", tone: "muted" };
  if (verification.stale) return { text: "Changed since verified", tone: "warning" };
  if (verification.verdict === "PASS" && verification.passed) {
    const passed = verification.counts?.pass;
    return { text: passed ? `Verified · ${passed} passed` : "Verified", tone: "success" };
  }
  if (verification.verdict === "FAIL") return { text: "Verify failed", tone: "destructive" };
  if (verification.verdict === "NOT_CONFIGURED") return { text: "No tests to verify", tone: "muted" };
  return { text: "Verify incomplete", tone: "warning" };
}
