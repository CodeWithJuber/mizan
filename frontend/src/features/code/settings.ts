/**
 * A project's settings page (FR-005): the pure parts, so each case is tested alone.
 * Connectors switched off are kept as project deny rules on `mcp__<name>__*`, the rule
 * engine the server already applies to every call (spec clarification, 1 Dec).
 */
import type { ProjectRule } from "./projects";

/** The project's instructions file reaches the agent up to 8 KB (workspace/conventions.py). */
export const INSTRUCTIONS_LIMIT = 8 * 1024;

export function instructionsMeter(text: string): { bytes: number; limit: number; cut: boolean; share: number } {
  const bytes = new TextEncoder().encode(text).length;
  return { bytes, limit: INSTRUCTIONS_LIMIT, cut: bytes > INSTRUCTIONS_LIMIT, share: Math.min(1, bytes / INSTRUCTIONS_LIMIT) };
}

const CONNECTOR_TOOL = /^mcp__([A-Za-z0-9_-]+)__\*$/;

/** The connectors a project switched off: a deny rule on every one of their tools. */
export function connectorsOff(rules: ProjectRule[]): string[] {
  return rules
    .filter((rule) => rule.effect === "deny" && (rule.match ?? "*") === "*")
    .map((rule) => CONNECTOR_TOOL.exec(rule.tool)?.[1])
    .filter((name): name is string => Boolean(name));
}

/** The project's rules with exactly these connectors switched off; every other rule kept. */
export function withConnectorsOff(rules: ProjectRule[], off: string[]): ProjectRule[] {
  const kept = rules.filter(
    (rule) => !(rule.effect === "deny" && (rule.match ?? "*") === "*" && CONNECTOR_TOOL.test(rule.tool)),
  );
  return [...kept, ...off.map((name) => ({ effect: "deny" as const, tool: `mcp__${name}__*`, match: "*" }))];
}

/** Protected paths typed one a line. */
export function pathLines(text: string): string[] {
  return [...new Set(text.split("\n").map((line) => line.trim()).filter(Boolean))];
}
