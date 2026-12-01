/**
 * A project's settings page (FR-005): the pure parts, so each case is tested alone.
 * Connectors switched off are kept as project deny rules on `mcp__<slug>__*`, the rule
 * engine the server already applies to every call (spec clarification, 1 Dec). The slug,
 * not the display name: tools are named from it (backend/connectors/naming.py).
 */
import type { ProjectRule } from "./projects";

/** The project's instructions file reaches the agent up to 8 KB (workspace/conventions.py). */
export const INSTRUCTIONS_LIMIT = 8 * 1024;

export function instructionsMeter(text: string): { bytes: number; limit: number; cut: boolean; share: number } {
  const bytes = new TextEncoder().encode(text).length;
  return { bytes, limit: INSTRUCTIONS_LIMIT, cut: bytes > INSTRUCTIONS_LIMIT, share: Math.min(1, bytes / INSTRUCTIONS_LIMIT) };
}

const CONNECTOR_TOOL = /^mcp__([A-Za-z0-9_-]+)__\*$/;

/** A rule that switches a whole connector off: deny on every one of its tools. */
function switchesOff(rule: ProjectRule): boolean {
  return rule.effect === "deny" && (rule.match ?? "*") === "*" && CONNECTOR_TOOL.test(rule.tool);
}

/** The connectors a project switched off, by slug. */
export function connectorsOff(rules: ProjectRule[]): string[] {
  return rules.filter(switchesOff).map((rule) => CONNECTOR_TOOL.exec(rule.tool)?.[1] ?? "").filter(Boolean);
}

/** The project's rules with exactly these connectors switched off; every other rule kept. */
export function withConnectorsOff(rules: ProjectRule[], off: string[]): ProjectRule[] {
  return [
    ...rules.filter((rule) => !switchesOff(rule)),
    ...off.map((slug) => ({ effect: "deny" as const, tool: `mcp__${slug}__*`, match: "*" })),
  ];
}

/**
 * The rules the Rules section edits: all but the connector switches, which the
 * Connectors section owns. Each section then saves only its own part, so saving one
 * never undoes what the other saved.
 */
export function ownRules(rules: ProjectRule[]): ProjectRule[] {
  return rules.filter((rule) => !switchesOff(rule));
}

/** The saved connector switches kept, the edited rules in place of the rest. */
export function withOwnRules(saved: ProjectRule[], own: ProjectRule[]): ProjectRule[] {
  return [...own, ...saved.filter(switchesOff)];
}

/** Protected paths typed one a line. */
export function pathLines(text: string): string[] {
  return [...new Set(text.split("\n").map((line) => line.trim()).filter(Boolean))];
}
