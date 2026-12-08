/**
 * How an AI suggestion would change the document, before the person accepts it:
 * a rewrite, a shorter passage or a passage with its sources linked replaces the
 * selection (a word diff of the two); a continuation or an explanation goes in a
 * new paragraph after it (all added). Nothing here touches the document: Accept
 * does, in the editor.
 */
import { diffWords, type DiffPart } from "../connectors/diff";
import type { WritingAction } from "./api";

/** The server's limits (backend/writing/assist.py): the passage, and the text on each side of it. */
export const MAX_SELECTION = 8_000;
export const MAX_SIDE = 2_000;

export const ACTIONS: { action: WritingAction; label: string; hint: string }[] = [
  { action: "rewrite", label: "Rewrite", hint: "Clearer, same meaning" },
  { action: "shorten", label: "Shorten", hint: "About half as long" },
  { action: "continue", label: "Continue", hint: "Write what comes next" },
  { action: "explain", label: "Explain", hint: "In plain words, below it" },
  { action: "cite", label: "Find sources", hint: "No model: MIZAN's sources" },
];

export interface Proposal {
  /** replace the selection, put the text after it, or nothing to apply */
  mode: "replace" | "after" | "none";
  /** What Accept puts in the document (Markdown). */
  text: string;
  /** What the diff shows. */
  parts: DiffPart[];
}

/** The last words of a passage, so a continuation is read where it joins. */
export function tail(text: string, size = 160): string {
  if (text.length <= size) return text;
  const cut = text.slice(-size);
  const space = cut.search(/\s/);
  return `…${space >= 0 && space < 40 ? cut.slice(space + 1) : cut}`;
}

export function proposal(action: WritingAction, selection: string, suggestion: string): Proposal {
  const text = suggestion.trim();
  if (!text) return { mode: "none", text: "", parts: [] };
  if (action === "continue") {
    return { mode: "after", text, parts: [{ kind: "same", text: tail(selection) }, { kind: "add", text: `\n\n${text}` }] };
  }
  if (action === "explain") return { mode: "after", text, parts: [{ kind: "add", text }] };
  if (text === selection.trim()) return { mode: "none", text: "", parts: [] };
  return { mode: "replace", text, parts: diffWords(selection, text) };
}

/** The text around a selection the server is sent: what comes just before and just after it. */
export function around(before: string, after: string): { before: string; after: string } {
  return { before: before.slice(-MAX_SIDE), after: after.slice(0, MAX_SIDE) };
}

/** Why the AI actions cannot run on a selection this long, or null when they can. */
export function lengthProblem(length: number): string | null {
  if (length <= 0) return "Select some text first";
  if (length > MAX_SELECTION) {
    return `Select at most ${MAX_SELECTION.toLocaleString("en")} characters (this is ${length.toLocaleString("en")})`;
  }
  return null;
}

/** Why the AI actions cannot run on this selection, or null when they can. */
export function selectionProblem(selection: string): string | null {
  return lengthProblem(selection.trim() ? selection.length : 0);
}
